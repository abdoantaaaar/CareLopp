"""Fail-closed disposable PostgreSQL guards; never imports the app or .env."""
from __future__ import annotations

import ipaddress
import os
import re
import socket
from contextlib import contextmanager
from sqlalchemy.engine import make_url


class IsolationError(RuntimeError):
    pass


def validate_target(value: str, *, allow_neon: bool = False):
    try:
        url = make_url(value)
    except Exception:
        raise IsolationError("Invalid acceptance database URL") from None
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise IsolationError("Acceptance requires PostgreSQL with psycopg; SQLite is forbidden")
    if not url.host or not url.database or not url.username:
        raise IsolationError("Explicit database host, database and user are required")
    host = url.host.rstrip(".").lower()
    if not allow_neon and (host == "neon.tech" or host.endswith(".neon.tech")):
        raise IsolationError("Neon endpoints are forbidden by this acceptance harness")
    if any(key.lower() in {"host", "hostaddr", "port", "user", "password", "dbname", "service", "passfile", "options"} for key in url.query):
        raise IsolationError("Connection-routing and search-path overrides are forbidden")
    return url.set(drivername="postgresql+psycopg")


def clear_libpq_environment():
    # A host/port/service in ambient libpq settings must not reroute the verified
    # URL. This affects only the dedicated runner process, never configuration files.
    for key in tuple(os.environ):
        if key.upper().startswith("PG"):
            os.environ.pop(key, None)


def validate_manifest(manifest: dict, database: str):
    token = manifest.get("run_token", "")
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token):
        raise IsolationError("A separately provisioned random 64-hex marker is required")
    if manifest.get("database") != database or manifest.get("purpose") != "careloop-disposable-acceptance":
        raise IsolationError("Disposable manifest identity does not match")
    return token


def verify_empty_identity(connection, *, database: str, token: str):
    """Only SELECTs until exact marker, owner and empty catalog all match."""
    identity = connection.execute(
        "SELECT current_database(), current_user, pg_get_userbyid(datdba) "
        "FROM pg_database WHERE datname = current_database()"
    ).fetchone()
    if not identity or identity[0] != database or identity[1] != identity[2]:
        raise IsolationError("Connection must own the explicitly provisioned database")
    relations = connection.execute(
        "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_' "
        "AND c.relkind IN ('r','p','v','m','f','S') ORDER BY 1,2"
    ).fetchall()
    if relations != [("public", "careloop_disposable_marker")]:
        raise IsolationError("Database is not empty apart from its marker; no writes allowed")
    if connection.execute("SELECT run_token FROM public.careloop_disposable_marker").fetchall() != [(token,)]:
        raise IsolationError("Database marker does not match the separately supplied nonce")
    functions = connection.execute(
        "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname <> 'information_schema' AND n.nspname !~ '^pg_' "
        "AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid='pg_proc'::regclass "
        "AND d.objid=p.oid AND d.deptype='e')"
    ).fetchone()[0]
    if functions:
        raise IsolationError("Unexpected user-defined functions in disposable database")
    return {"database_identity_matched": True, "owner_matched": True,
            "marker_matched": True, "application_relations_before": 0}


def migration_error(error: BaseException) -> dict:
    """Never serialize URLs, bound parameters, DETAIL, CONTEXT or SQL payloads."""
    original = getattr(error, "orig", error)
    diagnostic = getattr(original, "diag", None)
    result = {"error_type": type(error).__name__, "cause_type": type(original).__name__}
    if getattr(original, "sqlstate", None):
        result["sqlstate"] = original.sqlstate
    if diagnostic and getattr(diagnostic, "message_primary", None):
        result["message_primary"] = diagnostic.message_primary[:500]
    return result


@contextmanager
def database_network_only(url):
    """Deny external SDK sockets; allow the DB and local asyncio socket pairs."""
    port = url.port or 5432
    hosts = {url.host.lower()}
    hosts.update(str(item[4][0]).lower() for item in socket.getaddrinfo(url.host, port, type=socket.SOCK_STREAM))
    original = socket.socket.connect

    def guarded(sock, address):
        try:
            local = ipaddress.ip_address(str(address[0])).is_loopback
        except ValueError:
            local = str(address[0]).lower() == "localhost"
        if sock.family not in (socket.AF_INET, socket.AF_INET6) or not (local or (str(address[0]).lower() in hosts and address[1] == port)):
            raise IsolationError("Non-database network access is blocked during acceptance")
        return original(sock, address)

    socket.socket.connect = guarded
    try:
        yield
    finally:
        socket.socket.connect = original
