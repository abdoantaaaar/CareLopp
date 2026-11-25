import socket

import pytest

from app.cli.dev_server import _ensure_port_available


def test_dev_server_port_preflight_accepts_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    _ensure_port_available("127.0.0.1", port)


def test_dev_server_port_preflight_fails_cleanly_before_worker_start():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        with pytest.raises(SystemExit, match=f"Port {port} is already in use"):
            _ensure_port_available("127.0.0.1", port)


@pytest.mark.anyio
async def test_combined_dev_worker_processes_both_report_and_visit_queues(monkeypatch):
    from app.cli import dev_server
    from types import SimpleNamespace
    import asyncio
    calls = []
    monkeypatch.setattr(dev_server, "get_settings", lambda: SimpleNamespace(rag_enabled=True))
    async def patient_job(**kwargs):
        calls.append("patient_report")
        return True
    async def visit_job(**kwargs):
        calls.append("visit")
        raise asyncio.CancelledError
    monkeypatch.setattr(dev_server, "process_next_patient_report_job", patient_job)
    monkeypatch.setattr(dev_server, "process_next_job", visit_job)
    with pytest.raises(asyncio.CancelledError):
        await dev_server._worker_loop(2, False)
    assert calls == ["patient_report", "visit"]
