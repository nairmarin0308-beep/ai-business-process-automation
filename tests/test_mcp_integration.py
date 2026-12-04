"""Pruebas del protocolo MCP local y del alcance de consulta."""

import asyncio
import os
import subprocess
import sys

import pytest

from mcp_server.api_client import Settings
from src.db import ROOT, connection, create_user, initialize
from src.evaluate_mcp import measure


@pytest.mark.parametrize("address", [
    "https://127.0.0.1:8000/api/v1",
    "http://localhost:8000/api/v1",
    "http://192.0.2.1:8000/api/v1",
    "http://usuario@127.0.0.1:8000/api/v1",
    "http://127.0.0.1:8000/api/v1?url=external",
    "http://127.0.0.1:8000/otra-ruta",
])
def test_api_destination_rejects_nonlocal_or_arbitrary_targets(monkeypatch, address):
    monkeypatch.setenv("MCP_API_TOKEN", "token_ficticio_para_prueba")
    monkeypatch.setenv("MCP_API_BASE_URL", address)
    with pytest.raises(ValueError, match="loopback"):
        Settings.from_environment()


def test_technical_scope_migration_preserves_n8n_users(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    initialize(path)
    with connection(path) as db:
        db.execute("DROP TABLE usuarios_tecnicos")
        db.execute("""CREATE TABLE usuarios_tecnicos (
                        usuario_id INTEGER PRIMARY KEY REFERENCES usuarios(id),
                        alcance TEXT NOT NULL CHECK (alcance IN ('ingesta', 'indicadores'))
                      ) STRICT""")
    create_user(path, "lector n8n", "consulta", "indicadores")
    initialize(path)
    initialize(path)
    create_user(path, "lector mcp", "consulta", "mcp_consulta")
    with connection(path) as db:
        assert [r["alcance"] for r in db.execute("SELECT alcance FROM usuarios_tecnicos ORDER BY usuario_id")] == [
            "indicadores", "mcp_consulta"
        ]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_real_protocol_and_temporary_fastapi(tmp_path):
    measured = asyncio.run(measure(tmp_path / "test.sqlite3", tmp_path))
    assert len(measured) == 22
    assert all(row["resultado"] == "correcto" for row in measured)


def test_stdio_exits_cleanly_on_disconnect():
    result = subprocess.run(
        [sys.executable, "-m", "mcp_server.server"], cwd=ROOT, input=b"",
        env={**os.environ, "MCP_API_TOKEN": "token_ficticio_para_prueba",
             "MCP_API_BASE_URL": "http://127.0.0.1:8000/api/v1"},
        capture_output=True, timeout=8,
    )
    assert result.returncode == 0, result.stderr
    assert not result.stdout
