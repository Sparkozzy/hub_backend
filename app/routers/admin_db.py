import os
from typing import Optional, List, Any, Dict
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from app.multi_tenant import get_master_supabase_client, get_supabase_client_for_client_id

router = APIRouter(prefix="/api/admin/db", tags=["Admin Database Explorer"])

INTERNAL_API_SECRET = os.getenv("INTERNAL_API_SECRET", "mindflow-hub-internal-2026")
SUPER_ADMIN_EMAILS = {
    e.strip().lower()
    for e in os.getenv("SUPER_ADMIN_EMAILS", "ryanferrari@iatize-ia.com,dev@mindflow.ia").split(",")
    if e.strip()
}

ALLOWED_TABLES: List[str] = [
    "workflow_executions",
    "workflow_step_executions",
    "model_executions",
    "n8n_chat_histories",
    "Retell_calls_Mindflow",
    "Leads_Mindflow",
    "agendamentos",
    "Blacklist_Mindflow",
    "Blacklist_Email",
    "Buffer",
]


async def verify_super_admin(
    x_user_email: Optional[str] = Header(None, alias="X-User-Email"),
    x_internal_secret: Optional[str] = Header(None, alias="X-Internal-Secret"),
    x_is_super_admin: Optional[str] = Header(None, alias="X-Is-Super-Admin"),
) -> str:
    """Valida que a requisição veio autenticada como Super Admin."""
    if not x_internal_secret or x_internal_secret != INTERNAL_API_SECRET:
        raise HTTPException(status_code=403, detail="Acesso negado: segredo interno inválido.")
    email = (x_user_email or "").strip().lower()
    is_admin_header = (x_is_super_admin or "").strip().lower() == "true"
    if not is_admin_header and (not email or email not in SUPER_ADMIN_EMAILS):
        raise HTTPException(status_code=403, detail="Acesso restrito a Super Admin.")
    return email or "admin"


@router.get("/clients")
async def list_clients(_admin: str = Depends(verify_super_admin)):
    """Lista todos os clientes configurados em client_configurations."""
    master = get_master_supabase_client()
    try:
        res = (
            master.table("client_configurations")
            .select("client_id, client_name, supabase_url")
            .order("client_id")
            .execute()
        )
        return {"clients": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao listar clientes: {str(e)}")


@router.get("/tables")
async def list_tables(
    client_id: str = Query(..., description="ID do cliente (tenant)"),
    _admin: str = Depends(verify_super_admin),
):
    """Lista as tabelas disponíveis para inspeção do cliente."""
    return {"client_id": client_id, "tables": ALLOWED_TABLES}


@router.get("/tables/{table_name}")
async def query_table(
    table_name: str,
    client_id: str = Query(..., description="ID do cliente (tenant)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    order_by: Optional[str] = Query(None),
    desc: bool = Query(True),
    search: Optional[str] = Query(None),
    _admin: str = Depends(verify_super_admin),
):
    """Retorna linhas paginadas, contagem total e colunas diretamente do banco do cliente."""
    if table_name not in ALLOWED_TABLES:
        raise HTTPException(status_code=400, detail=f"Tabela '{table_name}' não permitida.")

    client, resolved_cid = get_supabase_client_for_client_id(client_id)

    def _execute_query(order_col: Optional[str], fetch_limit: int, fetch_offset: int):
        q = client.table(table_name).select("*", count="exact")
        if order_col:
            q = q.order(order_col, desc=desc)
        q = q.range(fetch_offset, fetch_offset + fetch_limit - 1)
        return q.execute()

    try:
        search_term = (search or "").strip().lower()
        if search_term:
            # Busca em um lote maior e filtra em memória para funcionar em qualquer schema
            try:
                res = _execute_query(order_by, 500, 0)
            except Exception:
                res = _execute_query(None, 500, 0)
            all_rows: List[Dict[str, Any]] = res.data or []
            filtered = [
                row
                for row in all_rows
                if any(search_term in str(v).lower() for v in row.values() if v is not None)
            ]
            total = len(filtered)
            rows = filtered[offset : offset + limit]
        else:
            try:
                res = _execute_query(order_by, limit, offset)
            except Exception:
                # Fallback caso order_by não exista na tabela
                res = _execute_query(None, limit, offset)
            rows = res.data or []
            total = res.count if res.count is not None else len(rows)

        columns = list(rows[0].keys()) if rows else []
        return {
            "client_id": resolved_cid,
            "table": table_name,
            "columns": columns,
            "rows": rows,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao consultar tabela '{table_name}': {str(e)}")
