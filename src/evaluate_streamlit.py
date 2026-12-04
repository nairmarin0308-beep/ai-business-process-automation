"""Ejecuta el portal y n8n reales sobre una cartera temporal ficticia."""

import csv
from datetime import timedelta
from decimal import Decimal
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

from src.db import CATALOGS, ROOT, connection, create_user, initialize
from src.evaluate_mcp import rows
from src.evaluate_n8n import ENTRY, headers, port, provision, server, settings, wait_webhooks
from src.extraction_workflow import validation_capture
from src.extractors import extract
from src.rules import today

REPORT = ROOT / "reports/n8n_cartera_metrics.csv"
RAW = CATALOGS.parent


def seed_invoice(client, api, operator, approver, index, due):
    source = RAW / "xml" / f"doc-{index:03}.xml"
    expected = rows(RAW / "csv" / f"doc-{index:03}.csv")[0]
    xml = source.read_text(encoding="utf-8").replace(
        f"<vencimiento>{expected['vencimiento']}</vencimiento>",
        f"<vencimiento>{due.isoformat()}</vencimiento>",
    ).encode()

    def post(route, token, **kwargs):
        result = client.post(api + route, headers=headers(token), **kwargs)
        assert result.status_code == 201, (route, result.status_code, result.text[:600])
        return result.json()

    document = post("/documentos", operator, files={"archivo": (source.name, xml)})
    report = extract("xml", xml)
    proposal = validation_capture(report, True, "Recepción ficticia verificada para el ensayo de cartera.")
    review = post(f"/documentos/{document['id']}/propuestas", operator, json=proposal.model_dump(mode="json"))
    post(f"/propuestas/{review['id']}/decision", approver, json={"decision": "aprobar", "huella": review["huella"]})
    posted = post(f"/propuestas/{review['id']}/registro", approver)
    return {
        "id": posted["cuenta_id"], "factura_id": posted["factura_id"], "vencimiento": due.isoformat(),
        "importe_centavos": int(Decimal(expected["total_cop"]) * 100),
    }


def n8n_portfolio(client, endpoint, hook, overdue, next_due, future):
    started = perf_counter()
    result = client.get(endpoint + "/webhook/simulacion-indicadores", headers={"X-Simulacion-Key": hook})
    elapsed = round((perf_counter() - started) * 1000, 2)
    assert result.status_code == 200, result.text[:600]
    response = result.json()
    assert response["resultado"] == "consulta_disponible"
    assert [r["id"] for r in response["cuentas"]] == [overdue["id"], next_due["id"]]
    for actual, expected in zip(response["cuentas"], (overdue, next_due), strict=True):
        assert all(actual[key] == value for key, value in expected.items())
    assert future["id"] not in {r["id"] for r in response["cuentas"]}
    for name, expected in (("vencidas", overdue), ("proximas", next_due)):
        assert response["indicadores"][name] == {"cantidad": 1, "importe_centavos": expected["importe_centavos"]}
    print(f"Cartera n8n real: HTTP 200, {elapsed} ms, una vencida, una próxima y la futura queda fuera del corte.", flush=True)
    stats = response["indicadores"]
    return {
        "motor": "n8n_real", "http": result.status_code, "duracion_ms": elapsed,
        "fecha_corte": response["fecha_corte"], "hasta": response["hasta"], "cuentas_en_respuesta": len(response["cuentas"]),
        "vencidas": stats["vencidas"]["cantidad"], "vencidas_centavos": stats["vencidas"]["importe_centavos"],
        "proximas": stats["proximas"]["cantidad"], "proximas_centavos": stats["proximas"]["importe_centavos"],
        "futuras_excluidas": 1, "intentos_indicadores": response["intentos_indicadores"],
        "intentos_vencimientos": response["intentos_vencimientos"],
    }


def verify_database(path):
    with connection(path) as db:
        expected = {"documentos": 7, "propuestas": 7, "aprobaciones": 5, "facturas": 4, "cuentas_por_pagar": 4}
        for table, count in expected.items():
            got = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            assert got == count, (table, got, count)
        actual = dict(db.execute("SELECT id,estado FROM documentos WHERE id >= 4"))
        assert actual == {4: "registrado", 5: "rechazado", 6: "error", 7: "pendiente de revisión"}, actual
        assert db.execute("SELECT COUNT(*) FROM auditoria WHERE evento='duplicado_binario'").fetchone()[0] == 1
        approved_moves = db.execute("SELECT COUNT(*) FROM movimientos_inventario").fetchone()[0]
        total_lines = db.execute("SELECT COUNT(*) FROM detalles_factura").fetchone()[0]
        assert approved_moves == total_lines
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        print(f"SQLite temporal: 4 compras, 4 cuentas, {approved_moves} movimientos y estados esperados.", flush=True)


def run():
    if not ENTRY.is_file():
        raise SystemExit("Instala n8n local siguiendo docs/n8n_automation.md.")
    with TemporaryDirectory(dir=ROOT / ".venv", prefix="evaluacion-streamlit-") as temporary:
        folder = Path(temporary)
        db = folder / "escenario.sqlite3"
        initialize(db)
        operator = create_user(db, "Operación de compras", "operador")
        approver = create_user(db, "Revisión y aprobación", "aprobador")
        reader = create_user(db, "Consulta ejecutiva", "consulta")
        mcp_token = create_user(db, "MCP de consulta", "consulta", "mcp_consulta")
        intake = create_user(db, "n8n ingesta", "operador", "ingesta")
        report = create_user(db, "n8n indicadores", "consulta", "indicadores")
        hooks = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        api_port, ui_port, n8n_port, runner_port = port(), port(), port(), port()
        api_origin = f"http://127.0.0.1:{api_port}"
        api_url = api_origin + "/api/v1"
        n8n_url = f"http://127.0.0.1:{n8n_port}"
        ui_url = f"http://127.0.0.1:{ui_port}"
        api_command = [sys.executable, "-m", "uvicorn", "src.api:app", "--host", "127.0.0.1", "--port", str(api_port)]
        api_env = {**os.environ, "DATABASE_PATH": str(db), "LLM_PROVIDER": "disabled"}
        n8n_env = settings(folder, n8n_port, runner_port)
        provision(folder, n8n_env, api_origin, intake, report, *hooks)
        with httpx.Client(trust_env=False, timeout=12) as client:
            with server(api_command, api_env, folder / "fastapi.log", api_url + "/salud", client):
                date = today()
                overdue, soon, future = [
                    seed_invoice(client, api_url, operator, approver, index, date + timedelta(days=offset))
                    for index, offset in ((2, -2), (3, 3), (4, 20))
                ]
                with server(["node", str(ENTRY), "start"], n8n_env, folder / "n8n.log",
                            n8n_url + "/healthz/readiness", client):
                    wait_webhooks(client, n8n_url)
                    row = n8n_portfolio(client, n8n_url, hooks[1], overdue, soon, future)
                    ui_env = {**os.environ, "UI_API_BASE_URL": api_url, "MCP_API_TOKEN": mcp_token,
                              "UI_N8N_HEALTH_URL": n8n_url + "/healthz/readiness"}
                    command = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.address", "127.0.0.1",
                               "--server.port", str(ui_port), "--server.headless", "true"]
                    with server(command, ui_env, folder / "streamlit.log", ui_url + "/_stcore/health", client):
                        browser_env = {**os.environ, "STAGE8_UI_URL": ui_url, "STAGE8_OPERATOR": operator,
                                       "STAGE8_APPROVER": approver, "STAGE8_READER": reader}
                        (ROOT / "reports/screenshots").mkdir(exist_ok=True)
                        result = subprocess.run(["node", "tests/streamlit_browser.cjs"], cwd=ROOT,
                                                env=browser_env, timeout=175)
                        if result.returncode:
                            with (folder / "streamlit.log").open(encoding="utf-8", errors="replace") as log:
                                print(log.read()[-6000:], file=sys.stderr)
                            raise RuntimeError("No se completó la prueba del navegador.")
                assert client.post(api_url + "/propuestas/5/registro", headers=headers(reader)).status_code == 403
                verify_database(db)
    with REPORT.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)


if __name__ == "__main__":
    run()
