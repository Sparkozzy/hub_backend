import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app import etl


@pytest.mark.asyncio
@pytest.mark.parametrize("is_incremental", [False, True])
async def test_etl_empty_calls_finishes_without_error(is_incremental):
    """Garante que clientes com 0 linhas em Retell_calls_Mindflow concluem com FINISHED."""
    with (
        patch.object(etl, "create_workflow_execution", new=AsyncMock(return_value="exec-test-123")),
        patch.object(etl, "finish_workflow_execution", new=AsyncMock()) as mock_finish,
        patch.object(etl, "run_step_with_retry", new=AsyncMock(side_effect=lambda execution_id, step_name, worker_func, client_id=None: worker_func())),
        patch.object(etl, "get_last_sync_timestamp", return_value="2026-12-13T00:00:00Z" if is_incremental else None),
        patch.object(etl, "extract_calls_from_supabase", return_value=[]),
        patch.object(etl, "extract_agendamentos_from_supabase", return_value=[]),
        patch.object(etl, "extract_whatsapp_leads_from_supabase", return_value=[]),
        patch.object(etl, "extract_whatsapp_chats_from_supabase", return_value=[]),
        patch.object(etl, "init_db_for_client") as mock_init_db,
        patch.object(etl, "transform_call_data") as mock_transform,
    ):
        result = await etl.run_etl_pipeline("8")

    mock_transform.assert_not_called()
    if not is_incremental:
        mock_init_db.assert_called_once_with("8")
        assert result["status"] == "SUCCESS (Cliente sem chamadas registradas)"
    else:
        assert result["status"] == "SUCCESS (Sem novas chamadas)"

    mock_finish.assert_awaited_once()
    args, kwargs = mock_finish.call_args
    assert args[0] == "exec-test-123"
    assert args[1] == "FINISHED"
