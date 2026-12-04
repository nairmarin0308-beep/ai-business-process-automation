"""Pruebas de SQLite y del ciclo REST con documentos ficticios de la etapa 3."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
import re
import subprocess
import sys
import time
import csv
import sqlite3
from uuid import uuid4

import httpx
import pytest

from src.api import create_app
from src.db import CATALOGS, connection, create_user, initialize

RAW = CATALOGS.parent
PREFIX = "/api/v1"
FINANCIAL = ("facturas", "detalles_factura", "movimientos_inventario", "cuentas_por_pagar")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr("src.purchases.today", lambda: date(2026, 12, 3))
    path = tmp_path / "test.sqlite3"
    initialize(path)
    tokens = {role: create_user(path, role, role) for role in ("operador", "aprobador", "consulta")}
    app = create_app(path)

    def request(method, route, role=None, key=None, **kwargs):
        headers = {}
        if role:
            headers["Authorization"] = "Bearer " + tokens.get(role, role)
        if method == "POST":
            headers["Idempotency-Key"] = key or uuid4().hex

        async def send():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://local", trust_env=False) as client:
                return await asyncio.wait_for(client.request(method, PREFIX + route, headers=headers, **kwargs), 8)

        return asyncio.run(send())

    return path, request


def contents(index):
    filename = RAW / "csv" / f"doc-{index:03}.csv"
    with filename.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    head = rows[0]
    fields = ("nit", "prefijo", "numero", "referencia_compra", "emision", "vencimiento",
              "moneda", "base_cop", "impuesto_cop", "total_cop", "observaciones")
    lines = []
    for row in rows:
        lines.append({
            "linea": int(row["linea"]), "sku": row["sku"], "unidad": row["unidad"],
            "descripcion": row["descripcion"], "cantidad": int(row["cantidad"]),
            "precio_unitario_cop": row["precio_unitario_cop"], "tasa_impuesto_pb": int(row["tasa_impuesto_pb"]),
            "base_cop": row["base_linea_cop"], "impuesto_cop": row["impuesto_linea_cop"],
            "total_linea_cop": row["total_linea_cop"],
        })
    return {
        "version_esperada": 0, "recepcion_confirmada": True, "evidencia": "Recepción ficticia cotejada.",
        "cabecera": {field: head[field] or None if field == "vencimiento" else head[field] for field in fields},
        "lineas": lines,
    }


def upload(request, index=1, fmt="pdf", key=None, role="operador"):
    filename = RAW / fmt / f"doc-{index:03}.{fmt}"
    return request("POST", "/documentos", role, key=key, files={"archivo": (filename.name, filename.read_bytes())})


def propose(request, index=1, fmt="pdf", action="propuestas"):
    doc = upload(request, index, fmt)
    assert doc.status_code == 201, doc.text
    result = request("POST", f"/documentos/{doc.json()['id']}/{action}", "operador", json=contents(index))
    assert result.status_code == 201, result.text
    return doc.json()["id"], result.json()


def authorize(request, proposal, choice="aprobar", role="aprobador", key=None):
    return request("POST", f"/propuestas/{proposal['id']}/decision", role, key,
                   json={"huella": proposal["huella"], "decision": choice, "motivo": "Revisión de prueba."})


def record(request, proposal, key=None, role="aprobador"):
    return request("POST", f"/propuestas/{proposal['id']}/registro", role, key)


def counts(path):
    with connection(path) as db:
        return tuple(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in FINANCIAL)


def test_database_seed_and_constraints(tmp_path):
    path = tmp_path / "seed.sqlite3"
    initialize(path)
    initialize(path)
    assert counts(path) == (0, 0, 0, 0)
    with connection(path) as db:
        assert db.execute("SELECT COUNT(*) FROM proveedores").fetchone()[0] == 20
        assert db.execute("SELECT COUNT(*) FROM productos").fetchone()[0] == 150
        assert db.execute("SELECT SUM(existencia_inicial) FROM productos").fetchone()[0] > 0
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO recepciones VALUES ('X', 1, 'sku inexistente', 1, 'UND')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE productos SET existencia_inicial = -1")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE productos SET precio_referencia_centavos = 12.34")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO facturas VALUES (1,1,1,'SIM-P01','X','001','X','2026-01-01','2026-01-01',100,0,100)")


def test_full_workflow_and_parallel_retry(env):
    path, request = env
    assert request("GET", "/salud").json()["estado"] == "ok"
    assert len(request("GET", "/proveedores", "operador").json()) == 20
    assert len(request("GET", "/productos?limite=200", "operador").json()) == 150
    doc_id, proposal = propose(request, action="extraccion")
    assert proposal["validaciones"] == []
    assert record(request, proposal).status_code == 409
    assert counts(path) == (0, 0, 0, 0)
    decision = authorize(request, proposal, key="decision")
    assert decision.status_code == 201, decision.text
    assert authorize(request, proposal, key="decision").json() == decision.json()
    assert counts(path) == (0, 0, 0, 0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(record, request, proposal, key) for key in ("register-a", "register-b")]
        results = [future.result(timeout=12) for future in futures]
    assert sorted(result.status_code for result in results) == [200, 201]
    ids = results[0].json()
    assert results[1].json() == ids
    assert record(request, proposal, "register-a").json() == ids
    line_count = len(proposal["contenido"]["lineas"])
    assert counts(path) == (1, line_count, line_count, 1)
    invoice = request("GET", f"/facturas/{ids['factura_id']}", "operador").json()
    assert invoice["total_centavos"] == sum(line["total_centavos"] for line in invoice["detalles"])
    payable = request("GET", "/cuentas-por-pagar", "consulta").json()[0]
    assert payable["importe_centavos"] == invoice["total_centavos"]
    line = invoice["detalles"][0]
    stock = request("GET", f"/inventario?sku={line['sku']}", "consulta").json()[0]
    assert stock["existencia"] == stock["existencia_inicial"] + line["cantidad"]
    assert request("GET", f"/documentos/{doc_id}", "operador").json()["estado"] == "registrado"
    assert len(request("GET", f"/documentos/{doc_id}/propuestas", "aprobador").json()) == 1
    assert len(request("GET", "/documentos?estado=registrado", "aprobador").json()) == 1
    events = request("GET", f"/documentos/{doc_id}/auditoria", "aprobador").json()
    assert [event["evento"] for event in events] == ["recibido", "captura_manual", "propuesta", "aprobado", "registrado"]
    assert request("GET", "/indicadores", "consulta").json()["minutos_mediana"] is not None


def test_authentication_role_and_own_proposal(env):
    path, request = env
    assert request("GET", "/inventario").status_code == 401
    assert request("GET", "/inventario", "token-inventado").status_code == 401
    assert request("GET", "/documentos", "consulta").status_code == 403
    assert upload(request, role="aprobador").status_code == 403
    _, proposal = propose(request)
    assert authorize(request, proposal, role="operador").status_code == 403
    other = create_user(path, "segundo operador", "operador")
    edited = request("POST", f"/documentos/{proposal['documento_id']}/propuestas", other, json=contents(1))
    assert edited.status_code == 403
    # Un cambio de rol administrativo no convierte al autor en aprobador de su propio documento.
    with connection(path) as db:
        db.execute("UPDATE usuarios SET rol='aprobador' WHERE identidad='operador'")
    assert authorize(request, proposal, role="operador").json()["codigo"] == "separacion_de_funciones"
    assert counts(path) == (0, 0, 0, 0)


def test_binary_duplicate_and_idempotency_conflict(env):
    _, request = env
    first = upload(request, key="upload")
    assert first.status_code == 201
    assert upload(request, key="upload").json() == first.json()
    assert upload(request, index=2, key="upload").status_code == 409
    repeated = upload(request)
    assert repeated.status_code == 200 and repeated.json()["id"] == first.json()["id"]
    assert request("GET", "/indicadores", "consulta").json()["duplicados_binarios"] == 1
    assert request("POST", "/documentos", "operador", files={"archivo": ("falso.pdf", b"plain text")}).status_code == 415
    oversized = b"x" * (2 * 1024 * 1024 + 1)
    assert request("POST", "/documentos", "operador", files={"archivo": ("grande.csv", oversized)}).status_code == 413


def test_business_duplicate_in_review_and_after_register(env):
    path, request = env
    _, original = propose(request, fmt="xml")
    copy_doc, copy = propose(request, index=89, fmt="csv")
    assert any(item["codigo"] == "duplicado_empresarial" for item in copy["validaciones"])
    assert authorize(request, copy).status_code == 409
    assert authorize(request, original).status_code == 201
    assert record(request, original).status_code == 201
    data = contents(89)
    data["version_esperada"] = 1
    second = request("POST", f"/documentos/{copy_doc}/propuestas", "operador", json=data).json()
    assert authorize(request, second).status_code == 409
    assert counts(path)[0] == 1


@pytest.mark.parametrize(("index", "code", "severity"), [
    (90, "proveedor_inexistente", "bloqueo"), (91, "proveedor_inactivo", "bloqueo"),
    (92, "producto_desconocido", "bloqueo"), (93, "cantidad_no_positiva", "bloqueo"),
    (94, "cantidad_no_recibida", "bloqueo"), (95, "diferencia_precio", "advertencia"),
    (96, "impuesto_inconsistente", "bloqueo"), (97, "total_incorrecto", "bloqueo"),
    (98, "campo_obligatorio_faltante", "bloqueo"), (99, "vencimiento_pasado", "advertencia"),
])
def test_business_validation(env, index, code, severity):
    path, request = env
    _, proposal = propose(request, index=index)
    assert any(item["codigo"] == code and item["severidad"] == severity for item in proposal["validaciones"])
    assert authorize(request, proposal).status_code == (422 if severity == "bloqueo" else 201)
    assert counts(path) == (0, 0, 0, 0)


def test_stale_version_rejection_and_immutability(env):
    path, request = env
    doc, old = propose(request)
    payload = contents(1)
    payload["version_esperada"] = 1
    new = request("POST", f"/documentos/{doc}/propuestas", "operador", json=payload).json()
    assert new["version"] == 2 and new["huella"] != old["huella"]
    assert authorize(request, old).status_code == 409
    wrong = request("POST", f"/propuestas/{new['id']}/decision", "aprobador",
                    json={"decision": "aprobar", "huella": old["huella"]})
    assert wrong.status_code == 409
    assert authorize(request, new, "rechazar").status_code == 201
    assert record(request, new).status_code == 409
    assert request("POST", f"/documentos/{doc}/propuestas", "operador", json=payload).status_code == 409
    with connection(path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE propuestas SET contenido='{}' WHERE id = ?", (new["id"],))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE aprobaciones SET decision='aprobar' WHERE propuesta_id = ?", (new["id"],))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM auditoria WHERE documento_id = ?", (doc,))
    assert counts(path) == (0, 0, 0, 0)


def test_changed_catalog_requires_new_approval(env):
    path, request = env
    doc, proposal = propose(request)
    assert authorize(request, proposal).status_code == 201
    payload = contents(1)
    payload["version_esperada"] = 1
    route = f"/documentos/{doc}/propuestas"
    assert request("POST", route, "operador", json=payload).status_code == 409
    sku = proposal["contenido"]["lineas"][0]["sku"]
    with connection(path) as db:
        db.execute("UPDATE productos SET activo = 0 WHERE sku = ?", (sku,))
    assert record(request, proposal).status_code == 422
    assert request("GET", f"/documentos/{doc}", "operador").json()["estado"] == "pendiente de revisión"
    with connection(path) as db:
        db.execute("UPDATE productos SET activo = 1 WHERE sku = ?", (sku,))
    assert record(request, proposal).status_code == 409
    second = request("POST", route, "operador", json=payload).json()
    assert record(request, second).status_code == 409
    assert counts(path) == (0, 0, 0, 0)
    assert authorize(request, second).status_code == 201
    assert record(request, second).status_code == 201


def test_failure_rolls_back_all_financial_effects_and_can_retry(env):
    path, request = env
    doc, proposal = propose(request)
    assert authorize(request, proposal).status_code == 201
    with connection(path) as db:
        db.execute("""CREATE TRIGGER fallo_prueba BEFORE INSERT ON cuentas_por_pagar
                      BEGIN SELECT RAISE(ABORT, 'fallo simulado'); END""")
    failed = record(request, proposal, "retry")
    assert failed.status_code == 503, failed.text
    assert counts(path) == (0, 0, 0, 0)
    assert request("GET", f"/documentos/{doc}", "operador").json()["estado"] == "error"
    events = request("GET", f"/documentos/{doc}/auditoria", "aprobador").json()
    assert events[-1]["evento"] == "error_tecnico"
    with connection(path) as db:
        db.execute("DROP TRIGGER fallo_prueba")
    assert record(request, proposal, "retry").status_code == 201
    assert counts(path)[0] == 1


def test_pydantic_and_untrusted_observations(env):
    path, request = env
    doc = upload(request, index=100).json()["id"]
    payload = contents(100)
    route = f"/documentos/{doc}/propuestas"
    invalid = contents(100)
    invalid["lineas"][0]["precio_unitario_cop"] = "12.345"
    assert request("POST", route, "operador", json=invalid).status_code == 422
    invalid = contents(100)
    invalid["rol"] = "aprobador"
    assert request("POST", route, "operador", json=invalid).status_code == 422
    proposal = request("POST", route, "operador", json=payload).json()
    assert "CONTROL_SIMULADO" in proposal["contenido"]["cabecera"]["observaciones"]
    assert record(request, proposal).status_code == 409
    assert counts(path) == (0, 0, 0, 0)



def test_uvicorn_http_end_to_end(tmp_path):
    path = tmp_path / "live.sqlite3"
    initialize(path)
    operator = create_user(path, "operador HTTP", "operador")
    approver = create_user(path, "aprobador HTTP", "aprobador")
    log = tmp_path / "uvicorn.log"
    with log.open("wb") as stream:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.api:app", "--host", "127.0.0.1", "--port", "0"],
            env={**os.environ, "DATABASE_PATH": str(path.resolve())},
            stdout=stream, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 8
            url = None
            while time.monotonic() < deadline and server.poll() is None:
                output = log.read_text(encoding="utf-8", errors="replace")
                started = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", output)
                if started:
                    url = started[1]
                    break
                time.sleep(0.05)
            assert url, log.read_text(encoding="utf-8", errors="replace")

            with httpx.Client(base_url=url, timeout=3, trust_env=False) as client:
                assert client.get("/docs").status_code == 200
                assert "/api/v1/facturas" in client.get("/openapi.json").json()["paths"]
                assert client.get(PREFIX + "/salud").json() == {"estado": "ok"}

                def post(route, token, **kwargs):
                    return client.post(PREFIX + route, headers={
                        "Authorization": f"Bearer {token}", "Idempotency-Key": uuid4().hex,
                    }, **kwargs)

                filename = RAW / "xml" / "doc-002.xml"
                first = post("/documentos", operator, files={"archivo": (filename.name, filename.read_bytes())})
                assert first.status_code == 201, first.text
                automatic = post(f"/documentos/{first.json()['id']}/extraccion", operator)
                assert automatic.status_code == 201, automatic.text
                assert automatic.json()["contenido"]["extraccion"]["cabecera"]["numero"] == "00002"
                manual = contents(2)
                manual["version_esperada"] = 1
                draft = post(f"/documentos/{first.json()['id']}/propuestas", operator, json=manual)
                assert draft.status_code == 201, draft.text
                proposal = draft.json()
                review = post(f"/propuestas/{proposal['id']}/decision", approver,
                              json={"decision": "aprobar", "huella": proposal["huella"]})
                assert review.status_code == 201, review.text
                registered = post(f"/propuestas/{proposal['id']}/registro", approver)
                assert registered.status_code == 201, registered.text
                result = client.get(PREFIX + f"/facturas/{registered.json()['factura_id']}",
                                    headers={"Authorization": f"Bearer {operator}"})
                assert result.status_code == 200
                assert len(result.json()["detalles"]) == len(proposal["contenido"]["lineas"])
                assert counts(path)[0] == 1
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=3)


def test_received_stock_cannot_be_applied_to_two_invoice_numbers(env):
    path, request = env
    _, original = propose(request)
    assert authorize(request, original).status_code == 201
    assert record(request, original).status_code == 201
    uploaded = upload(request, index=89, fmt="xml")
    payload = contents(89)
    payload["cabecera"]["numero"] = "00001-OTRO"
    response = request("POST", f"/documentos/{uploaded.json()['id']}/propuestas", "operador", json=payload)
    assert response.status_code == 201
    proposal = response.json()
    assert any(item["codigo"] == "recepcion_ya_registrada" for item in proposal["validaciones"])
    assert authorize(request, proposal).status_code == 409
    assert counts(path)[0] == 1
