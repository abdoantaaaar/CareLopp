from __future__ import annotations

import argparse

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import RagIndexingJob, Visit, VisitStatus
from app.services.rag_access_policy import authorized_development_data_enabled
from app.services.rag_indexing_service import enqueue_visit_indexing


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Enqueue missing derived RAG jobs for already-approved visits."
    )
    parser.add_argument(
        "--confirm-authorized-development-data",
        action="store_true",
        help="Confirm that the repository owner authorized existing development records for provider processing.",
    )
    args = parser.parse_args()
    settings = get_settings()
    if not settings.rag_enabled:
        raise SystemExit("RAG_ENABLED is false; no jobs were created.")
    if authorized_development_data_enabled(settings) and not args.confirm_authorized_development_data:
        raise SystemExit("Explicit authorized-development-data confirmation is required.")

    with SessionLocal() as db:
        visits = (
            db.query(Visit)
            .filter(Visit.status == VisitStatus.APPROVED)
            .order_by(Visit.created_at)
            .all()
        )
        before = db.query(RagIndexingJob).count()
        eligible = 0
        for visit in visits:
            if enqueue_visit_indexing(db, visit, settings) is not None:
                eligible += 1
        db.commit()
        after = db.query(RagIndexingJob).count()

    print(f"APPROVED_VISITS_SCANNED={len(visits)}")
    print(f"ELIGIBLE_VISITS={eligible}")
    print(f"NEW_JOBS_CREATED={after - before}")
    print("CLINICAL_RECORDS_MODIFIED=False")


if __name__ == "__main__":
    main()
