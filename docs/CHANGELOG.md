# Changelog - hub_backend

## [2026-12-14] - Correção ETL para Clientes Sem Chamadas de Voz & Suporte a `monitoring_mode`
- **O que mudou:**
  - `app/etl.py`: Quando `len(raw_calls) == 0` no modo Full Sync (`is_incremental == False`), o pipeline agora inicializa o schema SQLite do cliente via `init_db_for_client(client_id)` e finaliza `workflow_executions` com status `"FINISHED"` (`"SUCCESS (Cliente sem chamadas registradas)"`) em vez de lançar `ValueError`.
  - `app/main.py`: `run_daily_multi_tenant_etl()` agora consulta `monitoring_mode` em `client_configurations` e ignora clientes com `monitoring_mode == 'disabled'`.
  - `tests/test_etl_empty_calls.py`: Adicionado teste unitário validando ETL com `0` chamadas em Full Sync e Incremental.
- **Motivo:** Evitar falsos `FAILED` no ETL diário para clientes que operam apenas com WhatsApp (ex.: `8 - Kravi Gestores`) e respeitar sandboxes desativados (`monitoring_mode = 'disabled'`).
- **Usuário:** Ryan Ferrari (via Antigravity).

## [2026-12-14] - Padroniza��o de Health Checks (/health/live, /health/ready) e Heartbeat ARQ
- **O que mudou:**
  - Adicionados endpoints padronizados `GET /health/live` e `GET /health/ready` na API FastAPI.
  - Nos servi�os com Worker ARQ, adicionado `cron_job` a cada 30s gravando `worker:heartbeat:<service>` no Redis (TTL 90s).
- **Motivo:** Permitir monitoramento profundo de APIs, Redis e Workers ARQ pelo `mindflow_sentinel`.
- **Usu�rio:** Ryan Ferrari (via Antigravity).

## [2026-12-14] - Observabilidade Sentinela e Healthcheck Real
- **O que mudou:** Adicionado global exception handler (_notify_sentinel) e checagem real do Supabase no /health/ready (retornando 503 em falha).
- **Motivo:** Garantir observabilidade real de dependências e notificação imediata ao Sentinela em erros 500.
- **Usuário:** Ryan (via Antigravity)

