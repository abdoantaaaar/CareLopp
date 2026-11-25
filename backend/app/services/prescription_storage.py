from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings


ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png"}


@dataclass(frozen=True)
class PreparedImage:
    data: bytes
    filename: str
    mime_type: str
    storage_key: str


def _valid_signature(data: bytes, mime_type: str) -> bool:
    if mime_type == "image/jpeg":
        return len(data) > 4 and data.startswith(b"\xff\xd8\xff")
    if mime_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    return False


def prepare_prescription_image(upload: UploadFile, side: str) -> PreparedImage:
    settings = get_settings()
    mime_type = (upload.content_type or "").split(";", 1)[0].lower()
    if mime_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=415, detail="Only JPEG and PNG prescription images are supported")
    data = upload.file.read(settings.max_upload_bytes + 1)
    if not data:
        raise HTTPException(status_code=400, detail=f"The {side} prescription image is empty")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Prescription image is too large")
    if not _valid_signature(data, mime_type):
        raise HTTPException(status_code=415, detail="Prescription image content does not match its file type")
    original = Path(upload.filename or f"prescription-{side}{ALLOWED_IMAGE_TYPES[mime_type]}").name
    storage_key = f"prescriptions/{uuid4()}{ALLOWED_IMAGE_TYPES[mime_type]}"
    return PreparedImage(data=data, filename=original, mime_type=mime_type, storage_key=storage_key)


def persist_prepared_image(image: PreparedImage) -> Path:
    root = get_settings().ensure_upload_dir()
    target = root / image.storage_key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(image.data)
    return target


def remove_persisted_images(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # The database transaction still rolls back. Operations should
            # monitor and reconcile an orphaned file if the filesystem fails.
            pass


def prescription_image_path(storage_key: str) -> Path:
    root = get_settings().ensure_upload_dir().resolve()
    target = (root / storage_key).resolve()
    if root not in target.parents:
        raise HTTPException(status_code=404, detail="Prescription image unavailable")
    return target
