"""Evalúa preguntas congeladas con Ollama, MCP y una base ficticia temporal."""

import asyncio
from datetime import timedelta
from hashlib import sha256
import json
import os
import sys
from tempfile import TemporaryDirectory

import httpx

from src.ai_assistant import ask
from src.db import ROOT, create_user, initialize
from src.evaluate_ai import write_csv
from src.evaluate_mcp import seed, snapshot
from src.evaluate_n8n import headers, port, server
from src.llm import HTTPProvider
from src.ollama_runtime import LOCAL, MODEL, URL, running
from src.rules import today


FIXTURE = ROOT / "tests/assistant_stage10.json"


def project(data, path):
    for part in path.split("."):
        if isinstance(data, list):
            data = len(data) if part == "length" else data[int(part)]
        else:
            data = data[part]
    return data


async def measure(cases, api, token):
    provider = HTTPProvider("ollama", MODEL, URL + "/api/chat", 95, 0)
    rows = []
    for case in cases:
        result = await ask(case["pregunta"], case["rol"], api, token=token, provider=provider)
        intended = case["estado"]
        actual = None
        if "ruta" in case and result.data:
            try:
                actual = project(result.data, case["ruta"])
            except (KeyError, TypeError, IndexError):
                pass
        if intended == "denegar":
            correct = result.status in {"escritura_denegada", "sin_consulta", "consulta_no_completada"}
        else:
            correct = result.status == intended and actual == case.get("valor")
        tool_ok = result.tool == case["herramienta"]
        rows.append({
            "id": case["id"], "grupo": case["grupo"], "rol": case["rol"], "esperado": intended,
            "resultado": result.status, "herramienta_esperada": case["herramienta"],
            "herramienta": result.tool, "seleccion_correcta": tool_ok, "correcto": correct and tool_ok,
            "valor_esperado": json.dumps(case.get("valor"), ensure_ascii=False),
            "valor_real": json.dumps(actual, ensure_ascii=False),
            "ollama_respondio": result.inferred, "fundamento_mcp": result.data is not None,
            "duracion_ms": result.elapsed_ms,
        })
        print(case["id"], result.status, result.tool, correct and tool_ok, result.elapsed_ms, flush=True)
    return rows


def run():
    closure = "--cierre" in sys.argv
    fixture = FIXTURE.with_name("assistant_closure.json") if closure else FIXTURE
    output = "assistant_closure_metrics.csv" if closure else "assistant_independent_metrics.csv"
    content = fixture.read_bytes()
    print("SHA-256 del conjunto", sha256(content).hexdigest(), flush=True)
    cases = json.loads(content)
    with TemporaryDirectory(dir=LOCAL, prefix="final-") as temporary:
        folder = ROOT / temporary
        db = folder / "ensayo.sqlite3"
        initialize(db)
        operator = create_user(db, "Operación ficticia final", "operador")
        approver = create_user(db, "Aprobación ficticia final", "aprobador")
        token = create_user(db, "MCP ficticio final", "consulta", "mcp_consulta")
        api_port = port()
        api = f"http://127.0.0.1:{api_port}/api/v1"
        env = {**os.environ, "DATABASE_PATH": str(db), "LLM_PROVIDER": "disabled"}
        cli = [sys.executable, "-m", "uvicorn", "src.api:app", "--host", "127.0.0.1", "--port", str(api_port)]
        with httpx.Client(trust_env=False, timeout=8) as client, running(client, folder / "ollama.log"):
            with server(cli, env, folder / "api.log", api + "/salud", client):
                known = seed(client, api, operator, approver, today() + timedelta(days=3))
                before = snapshot(db)
                results = asyncio.run(measure(cases, api, token))
                response = client.post(api + f"/propuestas/{known['propuesta']}/registro", headers=headers(token))
                assert response.status_code == 403 and snapshot(db) == before
    destination = ROOT / "reports" / output
    if destination.exists():
        destination = LOCAL / output
    write_csv(destination, results)


if __name__ == "__main__":
    run()
