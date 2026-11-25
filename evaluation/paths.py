from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parent
BACKEND = REPOSITORY / "backend"
STAGES = ("whisper", "patient_llm", "doctor_agent", "rag", "tts")


def backend_path():
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))


def within(path: Path, parent: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(parent.resolve()):
        raise ValueError("Artifact path must remain in its evaluation workspace")
    return resolved
