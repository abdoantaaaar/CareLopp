import ast
from pathlib import Path


def migration_ids(path: Path) -> tuple[str, str | None]:
    assignments: dict[str, str | None] = {}
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
            assignments[target.id] = ast.literal_eval(node.value)
    return str(assignments["revision"]), assignments.get("down_revision")


def test_revision_identifiers_fit_existing_alembic_version_column():
    backend_root = Path(__file__).resolve().parents[1]
    revisions = dict(
        migration_ids(path)
        for path in (backend_root / "alembic" / "versions").glob("*.py")
        if path.name != "__init__.py"
    )

    assert revisions
    assert all(len(revision) <= 32 for revision in revisions)
    referenced = {down_revision for down_revision in revisions.values() if down_revision}
    assert set(revisions) - referenced == {"0010_patient_followup_rag"}
