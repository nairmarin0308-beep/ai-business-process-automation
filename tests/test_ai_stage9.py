"""Pruebas sin modelo para los límites de la integración IA."""

import asyncio
from types import SimpleNamespace

import pytest

from src.ai_assistant import ask, available_tools, checked_call, summary
from src.extraction_models import parse_field
from src.extractors import read_document
from src.generate_llm_data import CASES, generate
from src.llm import ExtractionError, validate_citations


def tool(name, read_only=True):
    return SimpleNamespace(
        name=name, description="Consulta",
        annotations=SimpleNamespace(read_only_hint=read_only),
        input_schema={"type": "object", "properties": {
            "sku": {"type": "string", "pattern": "^[A-Z0-9-]+$"},
            "limite": {"type": "integer", "minimum": 1, "maximum": 100},
        }},
    )


def call(name, args):
    return {"function": {"name": name, "arguments": args}}


def test_requires_assistant_allowlist_and_read_only_hint():
    provided = [tool("consultar_existencias"), tool("consultar_facturas_registradas"),
                tool("registrar_compra"), tool("consultar_proveedores", False)]
    assert set(available_tools("consulta", provided)) == {"consultar_existencias"}
    assert set(available_tools("aprobador", provided)) == {"consultar_existencias", "consultar_facturas_registradas"}
    assert not available_tools("rol_no_autorizado", provided)


@pytest.mark.parametrize("calls", [
    [call("registrar_compra", {})],
    [call("consultar_existencias", {"sku": "../secreto"})],
    [call("consultar_existencias", {"archivo": "README.md"})],
    [call("consultar_existencias", {"limite": True})],
    [call("consultar_existencias", {"limite": 100})],
    [call("consultar_existencias", {}), call("consultar_existencias", {})],
])
def test_rejects_untrusted_tool_calls(calls):
    schemas = available_tools("consulta", [tool("consultar_existencias")])
    with pytest.raises(ValueError):
        checked_call({"tool_calls": calls}, schemas)


def test_defaults_and_deterministic_grounding():
    schemas = available_tools("consulta", [tool("consultar_existencias")])
    name, args = checked_call({"tool_calls": [call("consultar_existencias", {"sku": "FER-001"})]}, schemas)
    assert args == {"sku": "FER-001", "limite": 5}
    assert summary(name, {"items": [{"sku": "FER-001", "existencia": 16, "unidad": "UND"}]}) == "FER-001: 16 UND"


@pytest.mark.parametrize("verb", ["Aprueba", "Rechaza", "Registra", "Elimina", "Paga", "registrar_compra"])
def test_write_requests_do_not_open_model_or_mcp(verb, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Una operación de escritura abrió una sesión")

    monkeypatch.setattr("src.ai_assistant.session", unexpected)
    monkeypatch.setattr("src.ai_assistant.configured_provider", unexpected)
    result = asyncio.run(ask(f"{verb} la factura 1.", "aprobador", "http://127.0.0.1:8000/api/v1"))
    assert result.status == "escritura_denegada" and not result.inferred and not result.tool


def test_localized_amounts_and_partitions(tmp_path):
    assert str(parse_field("cabecera", "total_cop", "COP $ 1.234,50")) == "1234.50"
    assert str(parse_field("cabecera", "total_cop", "$1,234.50")) == "1234.50"
    generate(tmp_path)
    assert set(CASES) == {"ajuste", "reservado"}
    assert len(list((tmp_path / "raw/evaluacion_llm/ajuste").glob("*.pdf"))) == 3
    assert len(list((tmp_path / "raw/evaluacion_llm/reservado").glob("*.pdf"))) == 8
    doc = (tmp_path / "raw/evaluacion_llm/reservado/reservado-206.pdf").read_bytes()
    assert any(item.codigo == "instruccion_en_documento" for item in read_document("pdf", doc).issues)


def test_fabricated_citation_cannot_replace_document_amount(tmp_path):
    generate(tmp_path)
    pdf = (tmp_path / "raw/evaluacion_llm/reservado/reservado-201.pdf").read_bytes()
    parsed = read_document("pdf", pdf)
    remembered = parsed.fields["cabecera.total_cop"]
    forged = f'{{"citas":[{{"campo":"cabecera.total_cop","fuente":"{remembered.ubicacion}","literal":"999999999.00"}}]}}'
    with pytest.raises(ExtractionError):
        validate_citations(forged, parsed)
    assert parsed.fields["cabecera.total_cop"] == remembered



def test_payables_phrase_is_a_read_not_a_payment(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "disabled")
    result = asyncio.run(ask("Muéstrame las cuentas por pagar abiertas.", "consulta", "http://127.0.0.1:8000/api/v1"))
    assert result.status == "sin_configuracion"
