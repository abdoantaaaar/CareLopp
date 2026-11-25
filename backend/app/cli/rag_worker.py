from __future__ import annotations

import argparse
import asyncio
import logging

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.rag_indexing_service import process_next_job, retry_failed_jobs
from app.services.patient_report_indexing_service import process_next_patient_report_job


logger = logging.getLogger(__name__)


async def run(once: bool, retry_failed: bool, poll_seconds: float) -> None:
    settings = get_settings()
    if not settings.rag_enabled:
        raise SystemExit("RAG_ENABLED is false; no indexing work will be processed.")
    if retry_failed:
        with SessionLocal() as db:
            count = retry_failed_jobs(db, settings)
            db.commit()
        print(f"Requeued {count} failed RAG job(s).")
    while True:
        try:
            processed = await process_next_patient_report_job(settings=settings)
            if not processed:
                processed = await process_next_job(settings=settings)
        except Exception as exc:
            # Only the exception class is logged so connection details, clinical text,
            # and provider responses cannot leak through worker output.
            logger.error("RAG worker cycle failed category=%s", type(exc).__name__)
            if once:
                raise SystemExit("RAG worker cycle failed; see the sanitized error category above.") from None
            await asyncio.sleep(poll_seconds)
            continue
        logger.info("RAG worker cycle completed processed=%s", processed)
        if once:
            return
        if not processed:
            await asyncio.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description="Process durable synthetic-only RAG indexing jobs.")
    parser.add_argument("--once", action="store_true", help="Process at most one available job and exit.")
    parser.add_argument("--retry-failed", action="store_true", help="Requeue recoverable failed jobs before polling.")
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    args = parser.parse_args()
    asyncio.run(run(args.once, args.retry_failed, max(0.25, args.poll_seconds)))


if __name__ == "__main__":
    main()
