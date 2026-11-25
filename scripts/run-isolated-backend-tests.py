"""Run the backend suite in a fresh disposable directory, blocking external sockets.

This runner never loads backend/.env or reuses an existing local test database.
Provider tests must inject mocks; only loopback socket connections are allowed.
"""
from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import socket
import sys
import tempfile


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    backend = root / "backend"
    scratch = root / ".expo"
    scratch.mkdir(exist_ok=True)
    if not scratch.resolve().is_relative_to(root):
        raise SystemExit("Test directory must remain inside the workspace")
    original_connect = socket.socket.connect

    def local_only(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            host = str(address[0]).lower()
            try:
                allowed = ipaddress.ip_address(host).is_loopback
            except ValueError:
                allowed = host == "localhost"
            if not allowed:
                raise RuntimeError("External network blocked by isolated test runner")
        return original_connect(sock, address)

    with tempfile.TemporaryDirectory(prefix="careloop-functional-tests-", dir=scratch) as directory:
        run_root = Path(directory).resolve()
        if run_root.parent != scratch.resolve():
            raise SystemExit("Unexpected disposable test path")
        os.chdir(run_root)
        sys.path.insert(0, str(backend))
        os.environ.update({
            "DATABASE_URL": "sqlite:///./careloop-tests.db",
            "DIRECT_DATABASE_URL": "sqlite:///./careloop-tests.db",
            "CARELOOP_ENVIRONMENT": "test",
            "AUTO_CREATE_TABLES": "false",
            "GROQ_API_KEY": "",
            "OPENROUTER_API_KEY": "",
            "ELEVENLABS_API_KEY": "",
            "ELEVENLABS_VOICE_ID": "",
        })
        socket.socket.connect = local_only
        print("ISOLATED_TEST_DB=fresh_sqlite EXTERNAL_NETWORK=blocked", flush=True)
        try:
            import pytest
            return int(pytest.main([str(backend / "tests"), "-q", *sys.argv[1:]]))
        finally:
            # Release SQLite handles before Windows removes the disposable folder.
            session_module = sys.modules.get("app.db.session")
            if session_module is not None:
                session_module.engine.dispose()
            socket.socket.connect = original_connect
            os.chdir(root)


if __name__ == "__main__":
    raise SystemExit(main())
