"""Evalúa sesiones MCP reales contra Uvicorn y SQLite temporal."""

import asyncio
import csv
from datetime import datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from mcp_server.client import session
from src.db import CATALOGS, ROOT, connection, create_user, initialize
from src.evaluate_n8n import port, server

RAW = CATALOGS.parent
METRICS = ROOT / "reports/mcp_execution_metrics.csv"
FINANCIAL = ("aprobaciones", "facturas", "detalles_factura", "movimientos_inventario", "cuentas_por_pagar")
TOOL_NAMES = {
    "consultar_proveedores", "consultar_productos", "consultar_existencias", "identificar_existencias_bajas",
    "consultar_facturas_registradas", "consultar_documentos_pendientes", "consultar_cuentas_por_pagar",
    "identificar_vencimientos_proximos", "consultar_indicadores_operativos",
}


def rows(file):
    with file.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def headers(token):
    return {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid4().hex}


def seed(client, url, operator, approver, due):
    def post(route, token, expected, **kwargs):
        response = client.post(url + route, headers=headers(token), **kwargs)
        assert response.status_code == expected, (route, response.text[:500])
        return response.json()

    fields = ("nit", "prefijo", "numero", "referencia_compra", "emision", "moneda",
              "base_cop", "impuesto_cop", "total_cop")
    source = rows(RAW / "csv/doc-001.csv")
    line_fields = ("sku", "descripcion", "unidad", "precio_unitario_cop", "total_linea_cop")
    items = [
        {**{field: line[field] for field in line_fields},
         **{field: int(line[field]) for field in ("linea", "cantidad", "tasa_impuesto_pb")},
         "base_cop": line["base_linea_cop"], "impuesto_cop": line["impuesto_linea_cop"]}
        for line in source
    ]
    header = {**{field: source[0][field] for field in fields}, "vencimiento": due.isoformat()}
    xml = (RAW / "xml/doc-001.xml").read_text(encoding="utf-8")
    xml = xml.replace(f"<vencimiento>{source[0]['vencimiento']}</vencimiento>",
                      f"<vencimiento>{due.isoformat()}</vencimiento>")
    doc = post("/documentos", operator, 201, files={"archivo": ("ensayo-aprobado.xml", xml.encode())})
    proposed = post(f"/documentos/{doc['id']}/propuestas", operator, 201, json={
        "version_esperada": 0, "recepcion_confirmada": True, "evidencia": "Recepción ficticia cotejada.",
        "cabecera": header, "lineas": items,
    })
    post(f"/propuestas/{proposed['id']}/registro", approver, 409)
    post(f"/propuestas/{proposed['id']}/decision", approver, 201,
         json={"decision": "aprobar", "huella": proposed["huella"]})
    approved = post(f"/propuestas/{proposed['id']}/registro", approver, 201)
    pending = post("/documentos", operator, 201, files={
        "archivo": ("pendiente.xml", (RAW / "xml/doc-098.xml").read_bytes()),
    })
    post(f"/documentos/{pending['id']}/extraccion", operator, 201)
    post("/documentos", operator, 201, files={
        "archivo": ("recibido.csv", (RAW / "csv/doc-003.csv").read_bytes()),
    })
    return {**approved, "pendiente": pending["id"], "propuesta": proposed["id"], "lineas": items,
            "total_centavos": int(Decimal(source[0]["total_cop"]) * 100), "vencimiento": due.isoformat()}


def snapshot(path):
    with connection(path) as db:
        return {table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY id")] for table in FINANCIAL}


def assertions(known):
    suppliers = rows(CATALOGS / "proveedores.csv")
    products = rows(CATALOGS / "productos.csv")
    initial = {line["sku"]: int(line["existencia_inicial"]) for line in products}
    additions = {line["sku"]: line["cantidad"] for line in known["lineas"]}
    sku = known["lineas"][0]["sku"]
    low = sorted(code for code, stored in initial.items() if stored + additions.get(code, 0) <= 10)

    def first(data):
        return data["items"][0]

    return [
        ("proveedores", "consultar_proveedores", {"limite": 2}, lambda r: (
            [x["id"] for x in r["items"]] == [x["proveedor_id"] for x in suppliers[:2]]
            and first(r)["nit"] == suppliers[0]["nit"] and r["siguiente_offset"] == 2
        )),
        ("productos_pagina_2", "consultar_productos", {"limite": 2, "offset": 2}, lambda r: (
            [x["sku"] for x in r["items"]] == [x["sku"] for x in products[2:4]]
            and first(r)["precio_referencia_centavos"] == int(Decimal(products[2]["precio_referencia_cop"]) * 100)
            and r["siguiente_offset"] == 4
        )),
        ("existencias_con_entrada", "consultar_existencias", {"sku": sku}, lambda r: (
            len(r["items"]) == 1 and first(r)["sku"] == sku and first(r)["entradas"] == additions[sku]
            and first(r)["existencia"] == initial[sku] + additions[sku] and r["siguiente_offset"] is None
        )),
        ("existencias_bajas", "identificar_existencias_bajas", {"umbral": 10, "limite": 4}, lambda r: (
            [x["sku"] for x in r["items"]] == low[:4] and all(x["existencia"] <= 10 for x in r["items"])
            and r["siguiente_offset"] == 4
        )),
        ("facturas_registradas", "consultar_facturas_registradas", {}, lambda r: (
            len(r["pagina"]["items"]) == 1 and first(r["pagina"])["id"] == known["factura_id"]
            and first(r["pagina"])["total_centavos"] == known["total_centavos"]
        )),
        ("factura_detalle", "consultar_facturas_registradas", {"factura_id": known["factura_id"]}, lambda r: (
            [x["sku"] for x in r["detalle"]["detalles"]] == [x["sku"] for x in known["lineas"]]
            and r["detalle"]["total_centavos"] == known["total_centavos"]
            and r["detalle"]["vencimiento"] == known["vencimiento"]
        )),
        ("documentos_pendientes", "consultar_documentos_pendientes", {}, lambda r: (
            len(r["items"]) == 1 and first(r)["id"] == known["pendiente"]
            and first(r)["estado"] == "pendiente de revisión" and "nombre" not in first(r)
        )),
        ("cuentas_por_pagar", "consultar_cuentas_por_pagar", {}, lambda r: (
            len(r["items"]) == 1 and first(r)["id"] == known["cuenta_id"]
            and first(r)["importe_centavos"] == known["total_centavos"] and first(r)["estado"] == "abierto"
        )),
        ("vencimientos_proximos", "identificar_vencimientos_proximos", {"dias": 7}, lambda r: (
            len(r["items"]) == 1 and first(r)["vencimiento"] == known["vencimiento"]
        )),
        ("indicadores_operativos", "consultar_indicadores_operativos", {}, lambda r: (
            r["proximas"] == {"cantidad": 1, "importe_centavos": known["total_centavos"]}
            and r["pendientes"]["pendiente de revisión"] == 1 and r["pendientes"]["recibido"] == 1
            and r["exactitud_extraccion"] is None and r["minutos_mediana"] is not None
        )),
    ]


async def measure(path, folder):
    initialize(path)
    operator = create_user(path, "operador de ensayo", "operador")
    approver = create_user(path, "aprobador de ensayo", "aprobador")
    consultation = create_user(path, "MCP de ensayo", "consulta", "mcp_consulta")
    wrong_token = uuid4().hex
    server_port = port()
    url = f"http://127.0.0.1:{server_port}/api/v1"
    command = [sys.executable, "-m", "uvicorn", "src.api:app", "--host", "127.0.0.1", "--port", str(server_port)]
    env = {**os.environ, "DATABASE_PATH": str(path), "LLM_PROVIDER": "disabled"}
    observations = []

    def save(case, method, start, ok):
        duration = round((perf_counter() - start) * 1000, 2)
        observations.append({"transporte": "stdio_real", "caso": case, "operacion": method,
                             "resultado": "correcto" if ok else "incorrecto", "duracion_ms": duration})
        print(f"{case}: {duration} ms", flush=True)
        assert ok, case

    async def check(active, case, name, args, expected=None, error=None):
        start = perf_counter()
        result = await active.call_tool(name, args)
        if error:
            content = " ".join(item.text for item in result.content if item.type == "text")
            passed = result.is_error and error in content
        else:
            passed = not result.is_error and result.structured_content is not None and expected(result.structured_content)
        save(case, name, start, passed)

    with httpx.Client(timeout=4, trust_env=False) as http:
        with server(command, env, folder / "fastapi.log", url + "/salud", http):
            due = datetime.now(ZoneInfo("America/Bogota")).date() + timedelta(days=3)
            known = seed(http, url, operator, approver, due)
            before = snapshot(path)
            assert len(before["facturas"]) == 1 and len(before["aprobaciones"]) == 1
            start = perf_counter()
            async with session(consultation, url) as (client, init):
                print(f"Protocolo negociado: {init.protocol_version}", flush=True)
                save("inicializacion", "initialize", start, init.server_info.name == "ferreteria-simulada")
                start = perf_counter()
                listed = (await client.list_tools()).tools
                save("descubrimiento", "tools/list", start, {tool.name for tool in listed} == TOOL_NAMES
                     and all(tool.input_schema and tool.output_schema and tool.annotations.read_only_hint
                             for tool in listed))
                start = perf_counter()
                resources = (await client.list_resources()).resources
                save("recursos_disponibles", "resources/list", start,
                     {str(r.uri) for r in resources} == {"ferreteria://docs/reglas", "ferreteria://docs/indicadores"})
                for name, token in (("reglas", "Reglas empresariales"), ("indicadores", "minutos_mediana")):
                    start = perf_counter()
                    resource = await client.read_resource(f"ferreteria://docs/{name}")
                    save(f"recurso_{name}", "resources/read", start, token in resource.contents[0].text)
                for case, name, args, expected in assertions(known):
                    await check(client, case, name, args, expected)
                await check(client, "limite_invalido", "consultar_productos", {"limite": 101}, error="limite")
                await check(client, "filtro_fechas_invalido", "consultar_cuentas_por_pagar",
                            {"desde": "2026-12-02", "hasta": "2026-12-01"}, error="filtros_invalidos")
                await check(client, "sku_con_ruta", "consultar_existencias", {"sku": "../archivo"}, error="sku")
                await check(client, "factura_inexistente", "consultar_facturas_registradas",
                            {"factura_id": 99999}, error="recurso_no_encontrado")
                await check(client, "herramienta_escritura_ausente", "aprobar_compra", {}, error="aprobar_compra")
            async with session(wrong_token, url) as (client, _):
                await check(client, "credencial_incorrecta", "consultar_productos", {}, error="credencial_invalida")

            # Además de ocultar las funciones MCP, REST exige el alcance correcto.
            for route in ("/documentos?estado=registrado", f"/documentos/{known['pendiente']}"):
                assert http.get(url + route, headers=headers(consultation)).status_code == 403
            for action in ("decision", "registro"):
                assert http.post(url + f"/propuestas/{known['propuesta']}/{action}", headers=headers(consultation),
                                 json={"decision": "aprobar", "huella": "0" * 64}).status_code == 403
            assert http.post(url + "/documentos", headers=headers(consultation),
                             files={"archivo": ("ejemplo.csv", b"uno,dos\n1,2\n")}).status_code == 403
            assert snapshot(path) == before

        async with session(consultation, url) as (client, _):
            await check(client, "fastapi_desconectada", "consultar_productos", {}, error="api_no_disponible")
    return observations


def main():
    with TemporaryDirectory(dir=ROOT / ".venv", prefix="evaluacion-mcp-") as temporary:
        folder = Path(temporary)
        observations = asyncio.run(measure(folder / "mcp.sqlite3", folder))
    with METRICS.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(observations[0]))
        writer.writeheader()
        writer.writerows(observations)


if __name__ == "__main__":
    main()
