"""Contratos de las credenciales de servicio y de los exports n8n."""

import json

from src.db import ROOT, create_user
from test_purchase_api import authorize, contents, counts, env, record, upload


def test_n8n_service_permissions_and_human_handoff(env):
    path, request = env
    intake = create_user(path, "n8n ingesta", "operador", "ingesta")
    reports = create_user(path, "n8n informes", "consulta", "indicadores")
    assert request("GET", "/indicadores", reports).status_code == 200
    assert request("GET", "/cuentas-por-pagar", reports).status_code == 200
    assert request("GET", "/inventario", reports).status_code == 403
    assert upload(request, role=reports).status_code == 403
    assert request("GET", "/indicadores", intake).status_code == 403
    assert request("GET", "/documentos", intake).status_code == 403
    assert request("GET", "/productos", intake).status_code == 403

    uploaded = upload(request, role=intake)
    assert uploaded.status_code == 201, uploaded.text
    doc = uploaded.json()["id"]
    extract = f"/documentos/{doc}/extraccion"
    revise = f"/documentos/{doc}/propuestas"
    assert request("POST", extract, intake, json={"metodo": "modelo"}).status_code == 403
    assert request("POST", extract, intake, json=contents(1)).status_code == 403
    extracted = request("POST", extract, intake, json={"metodo": "tradicional"})
    assert extracted.status_code == 201, extracted.text
    draft = extracted.json()
    assert authorize(request, draft, role=intake).status_code == 403
    assert record(request, draft, role=intake).status_code == 403

    capture = contents(1)
    capture["version_esperada"] = 1
    assert request("POST", revise, intake, json=capture).status_code == 403
    assert counts(path) == (0, 0, 0, 0)
    reviewed = request("POST", revise, "operador", json=capture)
    assert reviewed.status_code == 201, reviewed.text
    confirmation = reviewed.json()
    assert request("GET", f"/documentos/{doc}", "operador").json()["operador_id"] == confirmation["autor_id"]
    assert any(e["evento"] == "asignado_operador" for e in request(
        "GET", f"/documentos/{doc}/auditoria", "aprobador"
    ).json())
    assert record(request, confirmation).status_code == 409
    assert authorize(request, confirmation).status_code == 201
    assert record(request, confirmation).status_code == 201


def test_exports_are_inactive_and_reference_only_local_api():
    for filename in ("facturas_recepcion.json", "indicadores_vencimientos.json"):
        workflow = json.loads((ROOT / "workflows" / filename).read_text(encoding="utf-8"))
        assert workflow["active"] is False
        assert workflow["settings"]["saveDataSuccessExecution"] == "none"
        names = {node["name"] for node in workflow["nodes"]}
        assert len(names) == len(workflow["nodes"])
        for source, branches in workflow["connections"].items():
            assert source in names
            assert all(edge["node"] in names for group in branches["main"] for edge in group)
        webhook = next(node for node in workflow["nodes"] if node["type"].endswith(".webhook"))
        assert webhook["parameters"]["authentication"] == "headerAuth"
        for node in workflow["nodes"]:
            assert "data" not in node.get("credentials", {}).get("httpHeaderAuth", {})
            if node["type"].endswith(".httpRequest"):
                route = node["parameters"]["url"]
                assert "/decision" not in route and "/registro" not in route
