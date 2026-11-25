import pytest

from app.cli import rag_worker
from app.core.config import Settings


@pytest.mark.anyio
async def test_once_worker_database_failure_is_sanitized(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture):
    monkeypatch.setattr(rag_worker, "get_settings", lambda: Settings(rag_enabled=True))

    async def fail_cycle(**_kwargs):
        raise RuntimeError("database URL and sensitive details must not be logged")

    monkeypatch.setattr(rag_worker, "process_next_job", fail_cycle)
    with pytest.raises(SystemExit, match="sanitized error category"):
        await rag_worker.run(once=True, retry_failed=False, poll_seconds=0.25)

    assert "category=RuntimeError" in caplog.text
    assert "database URL and sensitive details" not in caplog.text
