"""Read-only verification for the RAG schema. No clinical rows are queried."""

from sqlalchemy import inspect, text

from app.db.session import engine


def main() -> None:
    with engine.connect() as connection:
        inspector = inspect(connection)
        table_names = set(inspector.get_table_names())
        expected_tables = {
            "visits",
            "medical_summaries",
            "clinical_notes",
            "care_plans",
            "medication_instructions",
            "follow_up_tasks",
            "visit_embeddings",
            "rag_indexing_jobs",
            "patient_report_embeddings",
            "patient_report_indexing_jobs",
        }
        missing_tables = sorted(expected_tables - table_names)
        has_vector = bool(connection.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'" )).scalar())
        dimension_typmod = connection.execute(
            text(
                "SELECT atttypmod FROM pg_attribute "
                "WHERE attrelid = 'visit_embeddings'::regclass AND attname = 'embedding'"
            )
        ).scalar() if "visit_embeddings" in table_names else None
        report_dimension_typmod = connection.execute(
            text(
                "SELECT atttypmod FROM pg_attribute "
                "WHERE attrelid = 'patient_report_embeddings'::regclass AND attname = 'embedding'"
            )
        ).scalar() if "patient_report_embeddings" in table_names else None

        expected_foreign_keys = {
            "medical_summaries": ("visit_id", "visits", "id"),
            "clinical_notes": ("visit_id", "visits", "id"),
            "care_plans": ("visit_id", "visits", "id"),
            "visit_embeddings": ("visit_id", "visits", "id"),
            "rag_indexing_jobs": ("visit_id", "visits", "id"),
            "patient_report_embeddings": ("report_id", "patient_reported_visit_reports", "id"),
            "patient_report_indexing_jobs": ("report_id", "patient_reported_visit_reports", "id"),
        }
        foreign_key_results: dict[str, bool] = {}
        for table, expected in expected_foreign_keys.items():
            if table not in table_names:
                foreign_key_results[table] = False
                continue
            local_column, referred_table, referred_column = expected
            foreign_key_results[table] = any(
                local_column in (item.get("constrained_columns") or [])
                and item.get("referred_table") == referred_table
                and referred_column in (item.get("referred_columns") or [])
                for item in inspector.get_foreign_keys(table)
            )

        def column_names(table: str) -> set[str]:
            if table not in table_names:
                return set()
            return set(
                connection.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = current_schema() AND table_name = :table_name"
                    ),
                    {"table_name": table},
                ).scalars()
            )

        # information_schema avoids asking SQLAlchemy to interpret pgvector's
        # custom type, which keeps this metadata-only check warning-free.
        embedding_columns = column_names("visit_embeddings")
        job_columns = column_names("rag_indexing_jobs")
        report_embedding_columns = column_names("patient_report_embeddings")
        report_job_columns = column_names("patient_report_indexing_jobs")

    print(f"EXPECTED_TABLES={not missing_tables}")
    print(f"MISSING_TABLES={','.join(missing_tables) if missing_tables else 'none'}")
    print(f"VECTOR_EXTENSION={has_vector}")
    print(f"VECTOR_TYPMOD={dimension_typmod}")
    print(f"VECTOR_DIMENSIONS_OK={dimension_typmod == 2048}")
    print(f"REPORT_VECTOR_TYPMOD={report_dimension_typmod}")
    print(f"REPORT_VECTOR_DIMENSIONS_OK={report_dimension_typmod == 2048}")
    for table, valid in sorted(foreign_key_results.items()):
        print(f"FK_{table.upper()}_VISIT={valid}")
    print(
        "EMBEDDING_METADATA_COLUMNS="
        + str(
            {
                "visit_id",
                "patient_id",
                "content",
                "content_sha256",
                "embedding_model",
                "embedding",
                "source_version",
                "is_active",
            }.issubset(embedding_columns)
        )
    )
    print(
        "JOB_RETRY_COLUMNS="
        + str({"status", "attempts", "error_message", "available_at", "locked_at"}.issubset(job_columns))
    )
    print(
        "REPORT_EMBEDDING_METADATA_COLUMNS="
        + str(
            {
                "report_id",
                "visit_id",
                "patient_id",
                "content",
                "content_sha256",
                "embedding_model",
                "embedding",
                "source_version",
                "is_active",
            }.issubset(report_embedding_columns)
        )
    )
    print(
        "REPORT_JOB_RETRY_COLUMNS="
        + str({"status", "attempts", "error_message", "available_at", "locked_at"}.issubset(report_job_columns))
    )


if __name__ == "__main__":
    main()
