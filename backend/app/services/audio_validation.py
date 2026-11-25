from __future__ import annotations


class AudioValidationError(ValueError):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


SUPPORTED_AUDIO_TYPES = {
    "mp3": {"audio/mpeg", "audio/mp3", "audio/x-mpeg"},
    "wav": {"audio/wav", "audio/x-wav", "audio/wave"},
    "m4a": {"audio/mp4", "audio/x-m4a", "video/mp4"},
    "webm": {"audio/webm", "video/webm"},
    "ogg": {"audio/ogg", "application/ogg"},
    "flac": {"audio/flac", "audio/x-flac"},
}


def _audio_extension(filename: str | None, content_type: str | None) -> str | None:
    suffix = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if suffix in SUPPORTED_AUDIO_TYPES:
        return suffix
    normalized = (content_type or "").split(";", 1)[0].lower()
    return next((extension for extension, types in SUPPORTED_AUDIO_TYPES.items() if normalized in types), None)


def _has_audio_signature(data: bytes, extension: str) -> bool:
    if extension == "wav":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    if extension == "ogg":
        return data.startswith(b"OggS")
    if extension == "flac":
        return data.startswith(b"fLaC")
    if extension == "webm":
        return data.startswith(b"\x1a\x45\xdf\xa3")
    if extension == "m4a":
        return len(data) >= 12 and data[4:8] == b"ftyp"
    if extension == "mp3":
        return data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)
    return False


def validate_audio(data: bytes, filename: str | None, content_type: str | None) -> tuple[str, str]:
    extension = _audio_extension(filename, content_type)
    if not extension:
        raise AudioValidationError("Unsupported audio format", 415)
    if not data:
        raise AudioValidationError("Audio file is empty", 400)
    if not _has_audio_signature(data, extension):
        raise AudioValidationError("Audio content does not match its declared format", 415)
    normalized_type = (content_type or "").split(";", 1)[0].lower() or next(iter(SUPPORTED_AUDIO_TYPES[extension]))
    if normalized_type not in SUPPORTED_AUDIO_TYPES[extension]:
        normalized_type = {
            "mp3": "audio/mpeg",
            "wav": "audio/wav",
            "m4a": "audio/mp4",
            "webm": "audio/webm",
            "ogg": "audio/ogg",
            "flac": "audio/flac",
        }[extension]
    return extension, normalized_type
