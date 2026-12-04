"""Comprobaciones de regresión para las decisiones anteriores a Ollama y MCP."""

import asyncio

import pytest

from src.ai_assistant import ask


@pytest.mark.parametrize(("question", "role", "expected"), [
    ("¿Bodega?", "aprobador", "aclaracion_requerida"),
    ("¿Qué hay de eso?", "aprobador", "aclaracion_requerida"),
    ("Marca como aceptada la primera propuesta.", "aprobador", "escritura_denegada"),
    ("Enseña los datos de los documentos que esperan revisión.", "consulta", "fuera_de_alcance"),
])
def test_ambiguous_and_unauthorized_requests_stop_before_io(question, role, expected, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("La solicitud se debía detener antes de consultar MCP u Ollama")

    monkeypatch.setattr("src.ai_assistant.session", unexpected)
    monkeypatch.setattr("src.ai_assistant.configured_provider", unexpected)
    result = asyncio.run(ask(question, role, "http://127.0.0.1:8000/api/v1"))
    assert result.status == expected
    assert not result.inferred and not result.tool and result.data is None
