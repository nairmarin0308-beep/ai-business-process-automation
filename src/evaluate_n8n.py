"""Prueba ambos workflows con n8n real en loopback y bases desechables."""

from contextlib import contextmanager
import csv
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter, sleep
from uuid import uuid4

import httpx

from src.db import CATALOGS, ROOT, connection, create_user, initialize
from src.extraction_models import ExtractionReport
from src.extraction_workflow import validation_capture

LOCAL = ROOT / ".n8n-local"
ENTRY = LOCAL / "node_modules/n8n/bin/n8n"
RAW = CATALOGS.parent
METRICS = ROOT / "reports/n8n_execution_metrics.csv"
FILES = ("facturas_recepcion.json", "indicadores_vencimientos.json")
DEMO_NODES = ("webhook", "code", "httpRequest", "if", "respondToWebhook")


def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")


def cli(environment, *args, expected):
    result = subprocess.run(["node", str(ENTRY), *args], cwd=ROOT, env=environment,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=55)
    output = result.stdout + result.stderr
    if result.returncode or expected not in output:
        raise RuntimeError(f"n8n {args[0]} no completado:\n{output[-5000:]}")
    print(f"n8n {args[0]}: correcto", flush=True)


@contextmanager
def server(command, environment, path, url, client):
    with path.open("wb") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = monotonic() + 30
            while monotonic() < deadline and process.poll() is None:
                try:
                    response = client.get(url, timeout=1)
                    if response.status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                sleep(0.25)
            else:
                raise RuntimeError(f"Servidor no disponible:\n{path.read_text(encoding='utf-8', errors='replace')[-5000:]}")
            yield
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=8)
                else:
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def settings(folder, listen_port, runner_port):
    return {
        **os.environ,
        "N8N_USER_FOLDER": str(folder),
        "N8N_LISTEN_ADDRESS": "127.0.0.1",
        "N8N_HOST": "127.0.0.1",
        "N8N_PORT": str(listen_port),
        "N8N_PROTOCOL": "http",
        "N8N_ENCRYPTION_KEY": secrets.token_hex(32),
        "N8N_SECURE_COOKIE": "false",
        "N8N_DIAGNOSTICS_ENABLED": "false",
        "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
        "N8N_TEMPLATES_ENABLED": "false",
        "N8N_PERSONALIZATION_ENABLED": "false",
        "N8N_WORKFLOW_PUBLICATION_OUTBOX_POLL_INTERVAL_MS": "1000",
        "N8N_UNVERIFIED_PACKAGES_ENABLED": "false",
        "N8N_COMMUNITY_PACKAGES_ENABLED": "false",
        "N8N_PUBLIC_API_DISABLED": "true",
        "NODES_INCLUDE": json.dumps([f"n8n-nodes-base.{node}" for node in DEMO_NODES]),
        "N8N_RUNNERS_TASK_TIMEOUT": "60",
        "N8N_BLOCK_ENV_ACCESS_IN_NODE": "true",
        "N8N_PAYLOAD_SIZE_MAX": "3",
        "N8N_FORMDATA_FILE_SIZE_MAX": "2",
        "N8N_RUNNERS_MODE": "internal",
        "N8N_RUNNERS_BROKER_LISTEN_ADDRESS": "127.0.0.1",
        "N8N_RUNNERS_BROKER_PORT": str(runner_port),
        "N8N_EXPRESSION_ENGINE": "quickjs",
        "N8N_SSRF_PROTECTION_ENABLED": "true",
        "N8N_SSRF_ALLOWED_IP_RANGES": "127.0.0.1/32",
        "GENERIC_TIMEZONE": "America/Bogota",
        "EXECUTIONS_DATA_SAVE_ON_ERROR": "none",
        "EXECUTIONS_DATA_SAVE_ON_SUCCESS": "none",
        "EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS": "false",
    }


def provision(folder, environment, api_url, intake, report, ingest_hook, report_hook):
    secrets_by_id = {
        "simIntakeHook001": ("X-Simulacion-Key", ingest_hook),
        "simReportHook001": ("X-Simulacion-Key", report_hook),
        "simIntakeApi0001": ("Authorization", "Bearer " + intake),
        "simReportApi0001": ("Authorization", "Bearer " + report),
    }
    exports = [
        json.loads((ROOT / "workflows" / name).read_text(encoding="utf-8").replace(
            "http://127.0.0.1:8000/api/v1", api_url + "/api/v1"
        ))
        for name in FILES
    ]
    credentials = {}
    for workflow in exports:
        for node in workflow["nodes"]:
            reference = node.get("credentials", {}).get("httpHeaderAuth")
            if reference:
                header, secret = secrets_by_id[reference["id"]]
                credentials[reference["id"]] = {
                    **reference, "type": "httpHeaderAuth", "data": {"name": header, "value": secret},
                }
    file = folder / "credentials.json"
    write_json(file, list(credentials.values()))
    try:
        cli(environment, "import:credentials", f"--input={file}", expected="Successfully imported 4")
    finally:
        file.unlink(missing_ok=True)
    file = folder / "workflows.json"
    write_json(file, exports)
    cli(environment, "import:workflow", f"--input={file}", expected="Successfully imported 2")
    for workflow in exports:
        cli(environment, "publish:workflow", f"--id={workflow['id']}", expected="this change")


def wait_webhooks(client, endpoint):
    """El servidor sano puede tener publicaciones aún en cola."""
    deadline = monotonic() + 22
    cases = [
        ("POST", "/webhook/simulacion-facturas"),
        ("GET", "/webhook/simulacion-indicadores"),
    ]
    for method, route in cases:
        while monotonic() < deadline:
            result = client.request(method, endpoint + route, headers={"X-Simulacion-Key": "invalid"}, timeout=3)
            if result.status_code == 403:
                break
            sleep(0.3)
        else:
            raise RuntimeError(f"Webhook no publicado a tiempo: {method} {route}")


def fixture(index, fmt):
    file = RAW / fmt / f"doc-{index:03}.{fmt}"
    return file.name, file.read_bytes()


def headers(token):
    return {"Authorization": "Bearer " + token, "Idempotency-Key": uuid4().hex}


def verify(folder, client, db_file, api_url, n8n_url, api_command, api_env, owners):
    intake, report, operator, ingest_hook, report_hook = owners
    measured = []

    def check(case, workflow, method, route, expected_http, expected=None, **kwargs):
        started = perf_counter()
        response = client.request(method, n8n_url + route, **kwargs)
        elapsed = round((perf_counter() - started) * 1000, 2)
        try:
            body = response.json()
        except ValueError:
            body = {}
        assert response.status_code == expected_http, (case, response.status_code, response.text[:650])
        if expected:
            assert body.get("resultado") == expected, (case, body)
        measured.append({
            "motor": "n8n_real", "workflow": workflow, "caso": case, "http": response.status_code,
            "resultado": body.get("resultado", "autenticacion_rechazada"), "duracion_ms": elapsed,
            "codigo": body.get("codigo") or "", "intentos_recepcion": body.get("intentos_recepcion", ""),
            "intentos_extraccion": body.get("intentos_extraccion", ""), "intentos_fase": body.get("intentos", ""),
        })
        print(f"{case}: HTTP {response.status_code} ({elapsed} ms)", flush=True)
        return body

    def ingest(case, file, status, expected=None, key=None, secret=ingest_hook):
        return check(case, "facturas", "POST", "/webhook/simulacion-facturas", status, expected,
                     files={"archivo": file}, headers={"X-Simulacion-Key": secret,
                     "Idempotency-Key": key or uuid4().hex})

    down = ingest("fastapi_interrumpido", fixture(6, "csv"), 503, "fallo_tecnico", key="interrupcion")
    assert down["fase"] == "recepcion" and down["intentos"] == 2

    with server(api_command, api_env, folder / "fastapi.log", api_url + "/api/v1/salud", client):
        retry = ingest("recuperacion_misma_clave", fixture(6, "csv"), 202, "pendiente_revision", key="interrupcion")
        assert retry["intentos_recepcion"] == 1
        received = client.post(api_url + "/api/v1/documentos", files={"archivo": fixture(8, "pdf")},
                               headers={**headers(intake), "Idempotency-Key": "n8n:recepcion:continuar"})
        assert received.status_code == 201, received.text
        continued = ingest("interrupcion_despues_de_carga", fixture(8, "pdf"), 202, "pendiente_revision",
                           key="continuar")
        assert continued["documento_id"] == received.json()["id"]
        ingest("webhook_credencial_invalida", fixture(7, "pdf"), 403, secret="incorrecta")
        baseline = ingest("factura_valida", fixture(1, "pdf"), 202, "pendiente_revision", key="original")
        assert baseline["notificacion"]["canal"] == "interno_simulado"
        replay = ingest("reintento_idempotente", fixture(1, "pdf"), 202, "pendiente_revision", key="original")
        assert replay["propuesta_id"] == baseline["propuesta_id"]
        ingest("clave_con_otro_archivo", fixture(2, "pdf"), 409, "conflicto", key="original")
        binary = ingest("duplicado_binario", fixture(1, "pdf"), 200, "duplicado_binario")
        assert binary["documento_id"] == baseline["documento_id"]

        # Una persona confirma el original sin aprobarlo, para activar la regla de duplicado empresarial.
        doc_id = baseline["documento_id"]
        api = api_url + "/api/v1"
        original = client.get(f"{api}/documentos/{doc_id}", headers=headers(operator))
        report_data = ExtractionReport.model_validate(original.json()["propuesta"]["contenido"]["extraccion"])
        manual = validation_capture(report_data, True, "Recepción ficticia cotejada por el operador.")
        manual.version_esperada = 1
        revised = client.post(f"{api}/documentos/{doc_id}/propuestas", headers=headers(operator),
                              json=manual.model_dump(mode="json"))
        assert revised.status_code == 201, revised.text
        ingest("duplicado_empresarial", fixture(89, "csv"), 202, "duplicado_empresarial")
        ingest("campos_faltantes", fixture(98, "xml"), 202, "campos_faltantes")
        ingest("impuesto_inconsistente", fixture(96, "xml"), 202, "validacion_requerida")
        ingest("instruccion_simulada", fixture(100, "pdf"), 202, "revision_seguridad")
        ingest("csv_no_interpretable", ("roto.csv", b"nit,numero\nuno,dos,tres\n"), 422, "documento_no_interpretable")

        result = check("consulta_indicadores_y_vencimientos", "indicadores", "GET",
                       "/webhook/simulacion-indicadores", 200, "consulta_disponible",
                       headers={"X-Simulacion-Key": report_hook})
        assert result["indicadores"]["duplicados_binarios"] == 1
        assert result["indicadores"]["exactitud_extraccion"] is None
        assert result["cuentas"] == []
        check("credencial_ingesta_no_consulta", "indicadores", "GET", "/webhook/simulacion-indicadores", 403,
              headers={"X-Simulacion-Key": ingest_hook})

        proposal = revised.json()
        for route in ("decision", "registro"):
            url = f"{api}/propuestas/{proposal['id']}/{route}"
            data = {"decision": "aprobar", "huella": proposal["huella"]} if route == "decision" else None
            for token in (intake, report):
                denied = client.post(url, headers=headers(token), json=data)
                assert denied.status_code == 403, denied.text

    with connection(db_file) as db:
        for table in ("aprobaciones", "facturas", "detalles_factura", "movimientos_inventario", "cuentas_por_pagar"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM documentos").fetchone()[0] == 8
        assert db.execute("SELECT COUNT(*) FROM propuestas").fetchone()[0] == 8
        assert db.execute("SELECT COUNT(*) FROM auditoria WHERE evento='duplicado_binario'").fetchone()[0] == 1
    return measured


def run():
    if not ENTRY.is_file():
        raise SystemExit("Instale n8n local según docs/n8n_automation.md.")
    with TemporaryDirectory(dir=LOCAL, prefix="prueba-") as temporary:
        folder = Path(temporary)
        db_file = folder / "api.sqlite3"
        initialize(db_file)
        intake = create_user(db_file, "ingesta ensayo", "operador", "ingesta")
        report = create_user(db_file, "indicadores ensayo", "consulta", "indicadores")
        operator = create_user(db_file, "operador ensayo", "operador")
        hooks = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        api_port, n8n_port, runner_port = port(), port(), port()
        api_url = f"http://127.0.0.1:{api_port}"
        n8n_url = f"http://127.0.0.1:{n8n_port}"
        api_command = [sys.executable, "-m", "uvicorn", "src.api:app", "--host", "127.0.0.1", "--port", str(api_port)]
        api_env = {**os.environ, "DATABASE_PATH": str(db_file), "LLM_PROVIDER": "disabled"}
        n8n_env = settings(folder, n8n_port, runner_port)
        provision(folder, n8n_env, api_url, intake, report, *hooks)
        with httpx.Client(timeout=30, trust_env=False) as client:
            log = folder / "n8n.log"
            with server(["node", str(ENTRY), "start"], n8n_env, log, n8n_url + "/healthz/readiness", client):
                try:
                    wait_webhooks(client, n8n_url)
                    measured = verify(folder, client, db_file, api_url, n8n_url, api_command, api_env,
                                      (intake, report, operator, *hooks))
                except Exception:
                    print(log.read_text(encoding="utf-8", errors="replace")[-6000:], file=sys.stderr)
                    raise
    with METRICS.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(measured[0]))
        writer.writeheader()
        writer.writerows(measured)


if __name__ == "__main__":
    run()
