"""Run the CareLoop API and durable RAG worker together for local development.

Production should still supervise the API and worker as separate services. This
launcher combines them only to give Windows/Conda development a single backend
command and a shared Ctrl+C lifecycle.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import socket

import uvicorn
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal, engine
from app.services.rag_indexing_service import process_next_job, retry_failed_jobs
from app.services.patient_report_indexing_service import process_next_patient_report_job


def _ensure_port_available(host: str, port: int) -> None:
    """Fail before starting the worker when another backend owns the port."""

    probe_host = "127.0.0.1" if host == "localhost" else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((probe_host, port))
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10048 or exc.errno in {48, 98, 10048}:
                raise SystemExit(
                    f"Port {port} is already in use. CareLoop may already be running. "
                    f"Open http://127.0.0.1:{port}/health or stop the existing process before retrying."
                ) from None
            raise


async def _database_check() -> None:
    def check() -> None:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    await asyncio.to_thread(check)


async def _worker_loop(poll_seconds: float, retry_failed: bool) -> None:
    settings = get_settings()
    if not settings.rag_enabled:
        print("[worker] RAG_ENABLED=false; indexing worker is disabled.", flush=True)
        return

    if retry_failed:
        with SessionLocal() as db:
            count = retry_failed_jobs(db, settings)
            db.commit()
        print(f"[worker] requeued_failed_jobs={count}", flush=True)

    print(f"[worker] started poll_seconds={poll_seconds:g}", flush=True)
    while True:
        try:
            # Drain both queues each cycle so visit indexing cannot starve
            # confirmed patient reports (or vice versa).
            patient_processed = await process_next_patient_report_job(settings=settings)
            visit_processed = await process_next_job(settings=settings)
            processed = patient_processed or visit_processed
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[worker] cycle_failed category={type(exc).__name__}", flush=True)
            await asyncio.sleep(poll_seconds)
            continue
        if processed:
            print("[worker] indexing_job_processed=true", flush=True)
        else:
            await asyncio.sleep(poll_seconds)


async def serve(host: str, port: int, poll_seconds: float, retry_failed: bool) -> None:
    settings = get_settings()
    print("[startup] checking Neon/database connection...", flush=True)
    await _database_check()
    print("[startup] database_connected=true", flush=True)
    print(f"[startup] environment={settings.careloop_environment}", flush=True)
    print(f"[startup] rag_enabled={str(settings.rag_enabled).lower()}", flush=True)
    print(f"[startup] rag_answer_enabled={str(settings.rag_answer_enabled).lower()}", flush=True)
    print(f"[startup] api=http://{host}:{port}", flush=True)
    print(f"[startup] docs=http://127.0.0.1:{port}/docs", flush=True)

    server = uvicorn.Server(
        uvicorn.Config("app.main:app", host=host, port=port, log_level="info")
    )
    api_task = asyncio.create_task(server.serve(), name="careloop-api")
    tasks = {api_task}
    if settings.rag_enabled:
        tasks.add(
            asyncio.create_task(
                _worker_loop(poll_seconds, retry_failed),
                name="careloop-rag-worker",
            )
        )
    else:
        print("[worker] RAG_ENABLED=false; API will run without the indexing worker.", flush=True)
    done, pending = await asyncio.wait(
        tasks,
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    for task in done:
        if error := task.exception():
            raise error


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run FastAPI and the RAG worker together for development."
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--no-retry-failed", action="store_true")
    args = parser.parse_args()

    active_env = os.environ.get("CONDA_DEFAULT_ENV")
    if active_env and active_env != "careloop-ai":
        raise SystemExit(
            f"Activate the careloop-ai Conda environment first; current environment is {active_env!r}."
        )
    _ensure_port_available(args.host, args.port)
    try:
        asyncio.run(
            serve(
                host=args.host,
                port=args.port,
                poll_seconds=max(0.25, args.poll_seconds),
                retry_failed=not args.no_retry_failed,
            )
        )
    except KeyboardInterrupt:
        print("\n[shutdown] API and RAG worker stopped.", flush=True)


if __name__ == "__main__":
    main()
