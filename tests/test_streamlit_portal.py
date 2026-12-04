"""Regresiones de autorización, sesión y widgets del portal."""

import pytest
from streamlit.testing.v1 import AppTest

from src.db import ROOT, create_user
from src.ui_api import APIError, action_key, local_url
from test_purchase_api import authorize, env, propose, record


def test_local_destination_and_repeat_safe_action_key():
    assert local_url("http://127.0.0.1:8000/api/v1/", "/api/v1") == "http://127.0.0.1:8000/api/v1"
    for url in ("https://127.0.0.1:8000/api/v1", "http://example.test:8000/api/v1",
                "http://127.0.0.1:8000/api/v1?q=x", "http://user@127.0.0.1:8000/api/v1"):
        with pytest.raises(APIError):
            local_url(url, "/api/v1")
    assert action_key("/escritura", {"v": 1, "x": "a"}) == action_key("/escritura", {"x": "a", "v": 1})
    assert action_key("/escritura", {"v": 1}) != action_key("/escritura", {"v": 2})


def test_login_app_uses_api_and_does_not_grant_role(monkeypatch):
    from src.ui_api import API

    def denied(self, path, **kwargs):
        assert path == "/sesion"
        raise APIError(401, "Credencial no válida.")

    monkeypatch.setattr(API, "get", denied)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=8).run()
    assert not app.exception
    assert app.title[0].value == "Acceso al portal"
    app.text_input[0].set_value("ficticio-no-valido")
    app.button[0].click().run()
    assert not app.exception
    assert app.error[0].value == "Credencial no válida."
    assert app.title[0].value == "Acceso al portal"


def test_portal_session_and_movement_reads_use_backend_roles(env):
    path, request = env
    assert request("GET", "/sesion").status_code == 401
    assert request("GET", "/sesion", "operador").json()["rol"] == "operador"
    assert request("GET", "/sesion", "consulta").json()["rol"] == "consulta"
    token = create_user(path, "lector técnico UI", "consulta", "mcp_consulta")
    assert request("GET", "/sesion", token).status_code == 403
    assert request("GET", "/inventario/movimientos", token).status_code == 403
    assert request("GET", "/inventario/movimientos", "consulta").json() == []
    _, proposal = propose(request)
    assert authorize(request, proposal).status_code == 201
    assert record(request, proposal).status_code == 201
    rows = request("GET", "/inventario/movimientos?sku=FER-001", "consulta").json()
    assert len(rows) == 1 and rows[0]["cantidad"] == 15 and rows[0]["tipo"] == "entrada"
