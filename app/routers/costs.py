import os
import time
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from app.multi_tenant import get_master_supabase_client
from app.routers.admin_db import verify_super_admin

router = APIRouter(prefix="/api/costs/openai", tags=["OpenAI Costs Analytics"])


@router.get("/summary")
async def get_openai_costs_summary(
    days: int = Query(30, ge=1, le=365),
    client_id: Optional[str] = Query(None),
    service_name: Optional[str] = Query(None),
    x_client_id: Optional[str] = Header(None),
):
    """
    Retorna resumo consolidado de custos diretos da OpenAI nos últimos N dias
    (agregado no PostgreSQL Master via RPC get_openai_cost_report).
    Exclui custos da Retell AI (Retell_calls_Mindflow).
    """
    effective_client = client_id or x_client_id
    master = get_master_supabase_client()
    try:
        res = master.rpc(
            "get_openai_cost_report",
            {
                "p_days": days,
                "p_client_id": effective_client,
                "p_service_name": service_name,
            },
        ).execute()
        return res.data or {}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao consultar custos OpenAI: {str(e)}")


@router.get("/daily")
async def get_openai_costs_daily(
    days: int = Query(30, ge=1, le=365),
    client_id: Optional[str] = Query(None),
    service_name: Optional[str] = Query(None),
    x_client_id: Optional[str] = Header(None),
):
    """
    Retorna série diária (em BRT) de custos OpenAI por cliente, serviço, operação e modelo
    a partir da view v_openai_cost_daily no Supabase Master.
    """
    effective_client = client_id or x_client_id
    since_date = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    master = get_master_supabase_client()
    try:
        q = (
            master.table("v_openai_cost_daily")
            .select("*")
            .gte("usage_date_brt", since_date)
            .order("usage_date_brt", desc=True)
            .limit(1000)
        )
        if effective_client and effective_client != "all":
            q = q.eq("client_id", str(effective_client))
        if service_name:
            q = q.eq("service_name", service_name)
        res = q.execute()
        return {
            "days": days,
            "timezone": "America/Sao_Paulo",
            "excludes_retell_voice_billing": True,
            "rows": res.data or [],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao consultar série diária OpenAI: {str(e)}")


@router.get("/reconciliation")
async def get_openai_costs_reconciliation(
    days: int = Query(30, ge=1, le=90),
    _admin: str = Depends(verify_super_admin),
):
    """
    Reconcilia o total rastreado em openai_usage_ledger contra a fatura real
    da OpenAI (/v1/organization/costs via OPENAI_ADMIN_KEY) na mesma janela.
    """
    admin_key = os.getenv("OPENAI_ADMIN_KEY")
    if not admin_key:
        raise HTTPException(status_code=503, detail="OPENAI_ADMIN_KEY não configurada no hub_backend.")

    master = get_master_supabase_client()
    report_res = master.rpc("get_openai_cost_report", {"p_days": days}).execute()
    report = report_res.data or {}
    tracked_usd = float((report.get("totals") or {}).get("cost_usd") or 0.0)

    now_ts = int(time.time())
    start_ts = now_ts - days * 86400
    billed_by_project: Dict[str, float] = {}
    page: Optional[str] = None

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            while True:
                params: List[tuple] = [
                    ("start_time", str(start_ts)),
                    ("bucket_width", "1d"),
                    ("limit", "31"),
                    ("group_by", "project_id"),
                ]
                if page:
                    params.append(("page", page))
                resp = await client.get(
                    "https://api.openai.com/v1/organization/costs",
                    params=params,
                    headers={"Authorization": f"Bearer {admin_key}"},
                )
                resp.raise_for_status()
                data = resp.json()
                for bucket in data.get("data", []):
                    for item in bucket.get("results", []):
                        pid = item.get("project_id") or "unknown"
                        amt = float((item.get("amount") or {}).get("value") or 0.0)
                        billed_by_project[pid] = billed_by_project.get(pid, 0.0) + amt
                if not data.get("has_more") or not data.get("next_page"):
                    break
                page = data["next_page"]
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Falha ao consultar OpenAI Admin API: {str(e)}")

    billed_total = round(sum(billed_by_project.values()), 6)
    coverage_pct = round((tracked_usd / billed_total) * 100.0, 2) if billed_total > 0 else 0.0
    return {
        "days": days,
        "billed_openai_usd": billed_total,
        "tracked_db_usd": round(tracked_usd, 6),
        "untracked_delta_usd": round(billed_total - tracked_usd, 6),
        "coverage_pct": coverage_pct,
        "billed_by_project": {k: round(v, 6) for k, v in sorted(billed_by_project.items(), key=lambda x: -x[1])},
        "tracked_by_service": report.get("by_service") or [],
    }
