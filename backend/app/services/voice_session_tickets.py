from __future__ import annotations

from threading import Lock
from time import monotonic

from app.core.config import get_settings


class VoiceTicketReplayError(RuntimeError):
    pass


class VoiceTicketRegistry:
    """Single-use replay protection for short-lived voice tickets.

    Development currently runs one FastAPI process. A distributed deployment
    must replace this process-local registry with shared short-TTL storage.
    """

    def __init__(self):
        self._consumed: dict[str, float] = {}
        self._lock = Lock()

    def consume(self, jti: str) -> None:
        now = monotonic()
        ttl = get_settings().voice_ticket_expire_seconds
        with self._lock:
            self._consumed = {key: used_at for key, used_at in self._consumed.items() if used_at > now - ttl}
            if jti in self._consumed:
                raise VoiceTicketReplayError("Voice ticket was already used")
            self._consumed[jti] = now

    def clear_for_tests(self) -> None:
        with self._lock:
            self._consumed.clear()


voice_ticket_registry = VoiceTicketRegistry()
