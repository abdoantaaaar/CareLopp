"""No .env loading, SQL engines, sockets or subprocesses during offline work."""
from contextlib import ExitStack, contextmanager
import os
import socket
import tempfile
import subprocess
import sqlite3
from unittest.mock import patch

from evaluation.paths import ROOT, REPOSITORY, backend_path, within


class EvaluationBlocked(RuntimeError):
    pass


def forbidden(*_args, **_kwargs):
    raise EvaluationBlocked("Database/provider access is prohibited in offline preparation")


@contextmanager
def isolated_runtime(*, network=False, allow_audio_tools=False):
    import sqlalchemy
    import psycopg
    import httpx
    backend_path()
    parent = within(ROOT / ".tmp", REPOSITORY)
    parent.mkdir(exist_ok=True)
    cwd = os.getcwd()
    with ExitStack() as stack:
        temporary = stack.enter_context(tempfile.TemporaryDirectory(prefix="evaluation-", dir=parent))
        os.chdir(temporary)
        stack.callback(os.chdir, cwd)  # Restore cwd before Windows removes the directory.
        env = {"DATABASE_URL": "sqlite:///:memory:", "DIRECT_DATABASE_URL": "sqlite:///:memory:",
               "AUTO_CREATE_TABLES": "false", "CARELOOP_ENVIRONMENT": "evaluation"}
        if not network:
            env.update({"GROQ_API_KEY": "", "OPENROUTER_API_KEY": "", "ELEVENLABS_API_KEY": "", "ELEVENLABS_VOICE_ID": ""})
        stack.enter_context(patch.dict(os.environ, env))
        stack.enter_context(patch.object(sqlalchemy, "create_engine", forbidden))
        stack.enter_context(patch.object(sqlalchemy.engine.Engine, "connect", forbidden))
        stack.enter_context(patch.object(sqlalchemy.engine.Engine, "raw_connection", forbidden))
        stack.enter_context(patch.object(sqlite3, "connect", forbidden))
        stack.enter_context(patch.object(psycopg, "connect", forbidden))
        stack.enter_context(patch.object(psycopg.Connection, "connect", forbidden))
        stack.enter_context(patch.object(psycopg.AsyncConnection, "connect", forbidden))
        if not network:
            stack.enter_context(patch.object(socket.socket, "connect", forbidden))
            stack.enter_context(patch.object(socket.socket, "connect_ex", forbidden))
            stack.enter_context(patch.object(socket, "create_connection", forbidden))
            stack.enter_context(patch.object(httpx.Client, "send", forbidden))
            stack.enter_context(patch.object(httpx.AsyncClient, "send", forbidden))
            if allow_audio_tools:
                from pathlib import Path
                from evaluation.audio import audio_tools
                allowed={p for p in audio_tools().values() if p}
                original_popen=subprocess.Popen
                def audio_only_popen(args,*positional,**kwargs):
                    if kwargs.get("shell") or not isinstance(args,(list,tuple)) or not args or str(Path(args[0]).resolve()) not in allowed:
                        return forbidden()
                    if list(args[1:])!=["-version"] and not any(list(args[i:i+2])==["-protocol_whitelist","file,pipe"] for i in range(len(args)-1)):
                        return forbidden()
                    return original_popen(args,*positional,**kwargs)
                stack.enter_context(patch.object(subprocess,"Popen",audio_only_popen))
            else:
                stack.enter_context(patch.object(subprocess, "Popen", forbidden))
        yield
