from collections.abc import Generator
import socket

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()


def _ipv4_connect_args(database_url: str) -> dict[str, str]:
    """Prefer IPv4 for Neon on development machines without IPv6 routing.

    Neon publishes both A and AAAA records. Some Windows/Wi-Fi networks
    resolve the AAAA record first but cannot route IPv6, causing psycopg to
    fail before it tries the reachable IPv4 addresses. ``hostaddr`` pins the
    socket address while the URL host remains unchanged for TLS/SNI.
    """
    parsed = make_url(database_url)
    if not parsed.drivername.startswith("postgresql") or not parsed.host:
        return {}
    try:
        addresses = socket.getaddrinfo(
            parsed.host,
            parsed.port or 5432,
            family=socket.AF_INET,
            type=socket.SOCK_STREAM,
        )
    except OSError:
        return {}
    for address in addresses:
        hostaddr = address[4][0]
        if hostaddr:
            return {"hostaddr": hostaddr}
    return {}


engine = create_engine(
    settings.normalized_database_url,
    connect_args=_ipv4_connect_args(settings.normalized_database_url),
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
