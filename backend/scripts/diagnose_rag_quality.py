"""Read-only, credential-safe RAG diagnostics for the existing approved visit."""

from __future__ import annotations

import argparse

from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import DoctorPatientLink, User, Visit, VisitStatus


QUESTIONS = (
    "المريض كان كشف من إمتى؟",
    "كان إيه سبب الكشف بتاعه؟",
    "إيه الأعراض اللي كانت عنده؟",
    "أنا كتبتله دوا إيه؟",
    "طلبت منه يعمل إيه آخر مرة؟",
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run credential-safe grounded-answer diagnostics without printing medical content."
    )
    parser.add_argument(
        "--include-search",
        action="store_true",
        help="Also call the retrieval-only endpoint. This doubles embedding requests and may hit free-provider limits.",
    )
    parser.add_argument(
        "--question-number",
        type=int,
        choices=range(1, len(QUESTIONS) + 1),
        help="Run one numbered diagnostic question instead of the full conversation.",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        visit = (
            db.query(Visit)
            .filter(Visit.status == VisitStatus.APPROVED)
            .order_by(Visit.created_at.desc())
            .first()
        )
        if not visit:
            raise SystemExit("No approved visit is available for diagnostics")
        doctor = db.get(User, visit.doctor_id)
        link = (
            db.query(DoctorPatientLink)
            .filter_by(
                doctor_id=visit.doctor_id,
                patient_id=visit.patient_id,
                is_active=True,
            )
            .first()
        )
        if not doctor or not link:
            raise SystemExit("The approved visit does not have an active linked doctor")
        doctor_token = create_access_token(doctor.id, doctor.role.value)
        patient_id = visit.patient_id

    headers = {"Authorization": f"Bearer {doctor_token}"}
    history: list[dict[str, str]] = []
    selected_questions = (
        [(args.question_number, QUESTIONS[args.question_number - 1])]
        if args.question_number
        else list(enumerate(QUESTIONS, start=1))
    )
    with TestClient(app) as client:
        for index, question in selected_questions:
            search = None
            if args.include_search:
                search = client.post(
                    f"/api/v1/doctor/patients/{patient_id}/assistant/search",
                    headers=headers,
                    json={"question": question, "top_k": 4},
                )
            answer = client.post(
                f"/api/v1/doctor/patients/{patient_id}/assistant/answer",
                headers=headers,
                json={"question": question, "history": history[-8:]},
            )
            search_body = search.json() if search is not None and search.status_code == 200 else {}
            answer_body = answer.json() if answer.status_code == 200 else {}
            results = search_body.get("results", [])
            top_similarity = float(results[0]["similarity"]) if results else None
            if search is None:
                print(f"Q{index} search=skipped ", end="")
            elif top_similarity is not None:
                print(
                    f"Q{index} search={search.status_code} results={len(results)} "
                    f"top_similarity={top_similarity:.6f} ",
                    end="",
                )
            else:
                print(
                    f"Q{index} search={search.status_code} results=0 top_similarity=none ",
                    end="",
                )
            print(
                f"answer={answer.status_code} abstained={answer_body.get('abstained')} "
                f"sources={len(answer_body.get('source_visit_ids', []))} "
                f"generated={answer_body.get('generated_by_model')}"
            )
            history.append({"role": "user", "content": question})
            if answer.status_code == 200 and answer_body.get("answer"):
                history.append({"role": "assistant", "content": answer_body["answer"]})


if __name__ == "__main__":
    main()
