# Changelog - hub_backend

## [2026-12-14] - Correção ETL para Clientes Sem Chamadas de Voz & Suporte a `monitoring_mode`
- **O que mudou:**
  - `app/etl.py`: Quando `len(raw_calls) == 0` no modo Full Sync (`is_incremental == False`), o pipeline agora inicializa o schema SQLite do cliente via `init_db_for_client(client_id)` e finaliza `workflow_executions` com status `"FINISHED"` (`"SUCCESS (Cliente sem chamadas registradas)"`) em vez de lançar `ValueError`.
  - `app/main.py`: `run_daily_multi_tenant_etl()` agora consulta `monitoring_mode` em `client_configurations` e ignora clientes com `monitoring_mode == 'disabled'`.
  - `tests/test_etl_empty_calls.py`: Adicionado teste unitário validando ETL com `0` chamadas em Full Sync e Incremental.
- **Motivo:** Evitar falsos `FAILED` no ETL diário para clientes que operam apenas com WhatsApp (ex.: `8 - Kravi Gestores`) e respeitar sandboxes desativados (`monitoring_mode = 'disabled'`).
- **Usuário:** Ryan Ferrari (via Antigravity).
