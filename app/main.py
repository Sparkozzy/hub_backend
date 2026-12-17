import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.config import TIMEZONE_STR, PORT
from app.utils import BR_TZ
from app.etl import run_etl_pipeline
from app.multi_tenant import get_master_supabase_client
from app.routers import (
    metrics,
    funnel,
    calls,
    fatigue,
    hours,
    disconnections,
    agents,
    agendamentos,
    whatsapp,
    admin_db,
    costs,
)

scheduler = AsyncIOScheduler()

async def run_daily_multi_tenant_etl():
    """Roda o ETL para o cliente master e todos os clientes cadastrados em client_configurations."""
    print("[Lifespan Scheduler] Iniciando ETL diário automático às 3:00 AM (BRT)...")
    try:
        await run_etl_pipeline("2")
    except Exception as e:
        print(f"[Lifespan Scheduler Error] Falha no ETL do cliente master: {e}")
        
    try:
        master = get_master_supabase_client()
        res = master.table("client_configurations").select("client_id, monitoring_mode").execute()
        if res.data:
            for row in res.data:
                cid = str(row["client_id"])
                if row.get("monitoring_mode") == "disabled":
                    continue
                if cid != "2":
                    try:
                        await run_etl_pipeline(cid)
                    except Exception as ex:
                        print(f"[Lifespan Scheduler Error] Falha no ETL do cliente {cid}: {ex}")
    except Exception as e:
        print(f"[Lifespan Scheduler Error] Falha ao listar clientes para ETL: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.add_job(
        run_daily_multi_tenant_etl,
        'cron',
        hour=3,
        minute=0,
        timezone=BR_TZ,
        id='daily_multi_tenant_etl',
        replace_existing=True
    )
    scheduler.start()
    print(f"[Lifespan] Servidor FastAPI iniciado na porta {PORT}. Agendador diário ativo (3:00 AM BRT).")
    asyncio.create_task(run_daily_multi_tenant_etl())
    
    yield
    scheduler.shutdown()
    print("[Lifespan] Agendador finalizado.")

app = FastAPI(
    title="MindFlow Call Analytics API (Multi-Tenant)",
    description="API REST Backend em Python para o Hub de Plataformas com suporte a Multi-Tenancy e fuso BRT.",
    version="2.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registrar Routers
app.include_router(metrics.router)
app.include_router(funnel.router)
app.include_router(calls.router)
app.include_router(fatigue.router)
app.include_router(hours.router)
app.include_router(disconnections.router)
app.include_router(agents.router)
app.include_router(agendamentos.router)
app.include_router(whatsapp.router)
app.include_router(admin_db.router)
app.include_router(costs.router)

@app.post("/api/etl/run")
async def trigger_etl():
    """Dispara a execução imediata da pipeline de ETL para todos os clientes."""
    asyncio.create_task(run_daily_multi_tenant_etl())
    return {"status": "started", "message": "Pipeline de ETL multi-tenant iniciada em background."}

@app.get("/")
@app.get("/health")
@app.get("/health/live")
@app.get("/api/health")
async def root():
    return {
        "status": "online",
        "service": "MindFlow Call Analytics API (Multi-Tenant)",
        "version": "2.1.0"
    }

@app.get("/health/ready")
async def health_ready():
    import os
    import httpx
    from fastapi.responses import JSONResponse
    try:
        supabase_url = os.getenv("MASTER_SUPABASE_URL") or os.getenv("SUPABASE_URL")
        supabase_key = os.getenv("MASTER_SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
        if supabase_url and supabase_key:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.get(
                    f"{supabase_url.rstrip('/')}/rest/v1/",
                    headers={"apikey": supabase_key, "Authorization": f"Bearer {supabase_key}"},
                )
                if resp.status_code >= 500:
                    return JSONResponse(status_code=503, content={"status": "not_ready", "service": "hub_backend", "reason": f"supabase_status_{resp.status_code}"})
        return {"status": "ready", "service": "hub_backend"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "not_ready", "service": "hub_backend", "error": str(e)})


async def _notify_sentinel(request, exc: Exception) -> None:
    try:
        import os
        import httpx
        from datetime import datetime, timezone
        sentinel_url = os.getenv("SENTINEL_URL", "https://sentinel-sentinel-api.bkpxmb.easypanel.host").rstrip("/")
        api_key = os.getenv("SENTINEL_API_KEY", os.getenv("WEBHOOK_API_KEY", ""))
        client_id = request.path_params.get("client_id") or request.query_params.get("client_id")
        payload = {
            "service": "hub_backend",
            "endpoint": str(request.url.path),
            "client_id": str(client_id) if client_id else None,
            "error_type": type(exc).__name__,
            "error_message": str(exc)[:500],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        headers = {"x-api-key": api_key} if api_key else {}
        async with httpx.AsyncClient(timeout=2.5) as client:
            await client.post(f"{sentinel_url}/api/v1/alerts", json=payload, headers=headers)
    except Exception:
        pass


@app.exception_handler(Exception)
async def global_exception_handler(request, exc: Exception):
    from fastapi.responses import JSONResponse
    await _notify_sentinel(request, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=PORT, reload=True)
