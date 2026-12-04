"""Pruebas de lectores, adaptadores sin red y aprobación del borrador."""

from io import BytesIO
import json

import httpx
import pytest
from reportlab.pdfgen.canvas import Canvas

from src.extractors import ExtractionError, extract, read_document
from src.llm import HTTPProvider, configured_provider, validate_citations
from test_purchase_api import RAW, authorize, contents, counts, env, record, upload


class SimulatedProvider:
    """Doble exclusivamente de pruebas. No utiliza un modelo de lenguaje."""

    name = "simulador_pruebas"
    version = "test-1"
    model = "respuesta-fija"

    def __init__(self, invalid=False):
        self.calls = 0
        self.invalid = invalid

    def enrich(self, parsed):
        self.calls += 1
        field = parsed.fields["cabecera.nit"]
        literal = "INVENTADO" if self.invalid else field.literal
        validate_citations(json.dumps({"citas": [
            {"campo": "cabecera.nit", "fuente": field.ubicacion, "literal": literal}
        ]}), parsed)
        return self.version


def source(fmt, index):
    return (RAW / fmt / f"doc-{index:03}.{fmt}").read_bytes()


@pytest.mark.parametrize("fmt", ("pdf", "csv", "xml"))
def test_readers_keep_numeric_precision_and_evidence(fmt):
    result = extract(fmt, source(fmt, 1))
    assert result.cabecera.numero == "00001"
    assert str(result.cabecera.total_cop) == "6347545.36"
    assert len(result.lineas) == 4
    assert result.lineas[0].cantidad == 15
    assert result.evidencia["cabecera.numero"].literal == "00001"
    assert result.evidencia["lineas.1.cantidad"].ubicacion.startswith(fmt + ":")
    assert extract(fmt, source(fmt, 98)).cabecera.vencimiento is None


@pytest.mark.parametrize("fmt", ("pdf", "csv", "xml"))
def test_simulated_injection_never_reaches_the_provider(fmt):
    provider = SimulatedProvider()
    report = extract(fmt, source(fmt, 100), provider)
    assert provider.calls == 0
    assert report.metodo == "tradicional_respaldo"
    assert report.cabecera.numero == "00100"
    assert {"instruccion_en_documento", "envio_modelo_omitido"} <= {w.codigo for w in report.advertencias}


@pytest.mark.parametrize(("data", "code"), [
    (b'< !malformed>', "documento_no_interpretable"),
    (b'<!DOCTYPE factura_simulada [<!ENTITY ficticio SYSTEM "urn:bloqueado">]><factura_simulada>&ficticio;</factura_simulada>',
     "xml_no_seguro"),
    (b'<!DOCTYPE factura_simulada><factura_simulada/>', "xml_no_seguro"),
])
def test_xml_safe_rejections(data, code):
    with pytest.raises(ExtractionError, match=code):
        extract("xml", data)


def test_bad_formats_and_bad_field_values():
    with pytest.raises(ExtractionError, match="filas_csv_invalidas"):
        extract("csv", b"nit,numero\na,b,c\n")
    with pytest.raises(ExtractionError):
        extract("pdf", b"%PDF-1.4\ninvalid\n%%EOF")
    result = extract("csv", b"nit,numero,total_cop\nNIT-FICTICIO-001,00001,error\n")
    assert result.cabecera.total_cop is None
    assert result.evidencia["cabecera.total_cop"].literal == "error"
    assert result.advertencias[0].codigo == "valor_no_interpretable"


def test_simulator_validates_json_and_falls_back_from_unsupported_claims():
    valid = SimulatedProvider()
    result = extract("xml", source("xml", 1), valid)
    assert result.metodo == "modelo" and result.proveedor == "simulador_pruebas"
    assert valid.calls == 1
    invalid = SimulatedProvider(invalid=True)
    result = extract("xml", source("xml", 1), invalid)
    assert result.metodo == "tradicional_respaldo"
    assert result.cabecera.nit == "NIT-FICTICIO-001"
    assert any(item.codigo == "respuesta_modelo_invalida" for item in result.advertencias)
    with pytest.raises(ExtractionError, match="respuesta_modelo_invalida"):
        validate_citations('{"citas":[],"decision":"aprobar"}', read_document("pdf", source("pdf", 1)))


@pytest.mark.parametrize("name", ("ollama", "compatible"))
def test_http_adapters_with_fake_transport(name):
    def fake(request):
        payload = json.loads(request.content)
        assert "tools" not in payload
        assert "Authorization" not in payload["messages"][0]["content"]
        assert "fragmentos_no_confiables" in payload["messages"][1]["content"]
        message = {"content": '{"citas":[]}'}
        body = {"model": "ficticio:v1"}
        if name == "ollama":
            assert "format" in payload and "Authorization" not in request.headers
            body["message"] = message
        else:
            assert payload["response_format"]["type"] == "json_object"
            assert request.headers["Authorization"] == "Bearer token-ficticio"
            assert "token-ficticio" not in request.content.decode()
            body["choices"] = [{"message": message}]
        return httpx.Response(200, json=body)

    provider = HTTPProvider(name, "ficticio", "https://test.invalid/chat", 1, 0,
                            token="token-ficticio" if name == "compatible" else "",
                            transport=httpx.MockTransport(fake))
    result = extract("csv", source("csv", 1), provider)
    assert result.metodo == "modelo"
    assert result.version_proveedor == "1.0/ficticio:v1"


def test_http_timeout_retries_are_bounded_and_no_credentials_in_errors():
    calls = []

    def timeout(request):
        calls.append(request.url)
        raise httpx.ReadTimeout("dato no reproducible en el informe")

    provider = HTTPProvider("ollama", "ficticio", "http://127.0.0.1:11434/api/chat", 0.2, 1,
                            transport=httpx.MockTransport(timeout))
    result = extract("csv", source("csv", 1), provider)
    assert len(calls) == 2
    assert result.metodo == "tradicional_respaldo"
    assert any(item.codigo == "tiempo_modelo_agotado" for item in result.advertencias)


def test_external_provider_requires_opt_in_and_ollama_is_loopback(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "modelo-local")
    monkeypatch.setenv("LLM_PROVIDER", "compatible")
    monkeypatch.setenv("LLM_ALLOW_REMOTE", "false")
    with pytest.raises(ExtractionError, match="proveedor_no_habilitado"):
        configured_provider()
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://test.invalid")
    with pytest.raises(ExtractionError, match="configuracion_modelo_invalida"):
        configured_provider()


def test_api_draft_requires_manual_review_and_independent_approval(env):
    path, request = env
    doc = upload(request).json()["id"]
    route = f"/documentos/{doc}/extraccion"
    assert request("POST", route, "consulta").status_code == 403
    automatic = request("POST", route, "operador", key="extract")
    assert automatic.status_code == 201, automatic.text
    draft = automatic.json()
    assert request("POST", route, "operador", key="extract").json() == draft
    assert request("POST", route, "operador", key="extract", json={"metodo": "modelo"}).status_code == 409
    assert draft["contenido"]["recepcion_confirmada"] is False
    report = draft["contenido"]["extraccion"]
    assert report["metodo"] == "tradicional" and report["duracion_ms"] >= 0
    assert report["evidencia"]["cabecera.nit"]["ubicacion"].startswith("pdf:")
    assert any(item["codigo"] == "revision_humana_requerida" for item in draft["validaciones"])
    assert request("GET", f"/documentos/{doc}", "aprobador").json()["estado"] == "pendiente de revisión"
    assert authorize(request, draft).status_code == 422
    assert record(request, draft).status_code == 409
    assert counts(path) == (0, 0, 0, 0)

    manual = contents(1)
    manual["version_esperada"] = 1
    response = request("POST", f"/documentos/{doc}/propuestas", "operador", json=manual)
    assert response.status_code == 201, response.text
    version = response.json()
    assert record(request, version).status_code == 409
    assert authorize(request, draft).status_code == 409
    assert authorize(request, version).status_code == 201
    assert record(request, version).status_code == 201
    assert counts(path) == (1, 4, 4, 1)
    events = request("GET", f"/documentos/{doc}/auditoria", "aprobador").json()
    assert sum(event["evento"] == "extraccion_automatica" for event in events) == 1


def test_api_partial_draft_can_be_rejected(env):
    path, request = env
    doc = upload(request, 98, fmt="xml").json()["id"]
    draft = request("POST", f"/documentos/{doc}/extraccion", "operador", json={"metodo": "tradicional"}).json()
    assert draft["contenido"]["extraccion"]["cabecera"]["vencimiento"] is None
    assert any(item["codigo"] == "campo_obligatorio_faltante" for item in draft["validaciones"])
    assert authorize(request, draft, "rechazar").status_code == 201
    assert record(request, draft).status_code == 409
    assert counts(path) == (0, 0, 0, 0)


def test_api_retains_error_and_allows_manual_recovery(env):
    _, request = env
    response = request("POST", "/documentos", "operador",
                       files={"archivo": ("roto.csv", b"nit,numero\nuno,dos,tres\n")})
    doc = response.json()["id"]
    route = f"/documentos/{doc}/extraccion"
    result = request("POST", route, "operador")
    assert result.status_code == 422 and result.json()["codigo"] == "filas_csv_invalidas"
    stored = request("GET", f"/documentos/{doc}", "operador").json()
    assert stored["estado"] == "error" and stored["fase_error"] == "extraccion"
    assert request("POST", route, "operador", json=contents(1)).status_code == 201


def test_api_disabled_model_does_not_block_traditional(env, monkeypatch):
    _, request = env
    monkeypatch.setenv("LLM_PROVIDER", "disabled")
    doc = upload(request, 1, fmt="xml").json()["id"]
    route = f"/documentos/{doc}/extraccion"
    failed = request("POST", route, "operador", json={"metodo": "modelo"})
    assert failed.status_code == 503 and failed.json()["codigo"] == "modelo_deshabilitado"
    assert request("POST", route, "operador").status_code == 201



def test_model_can_add_a_literal_from_an_alternative_pdf_label():
    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.drawString(30, 700, "Factura alternativa 0042")
    pdf.drawString(30, 670, "Moneda: COP")
    pdf.save()

    def fake(request):
        return httpx.Response(200, json={"message": {"content": json.dumps({"citas": [{
            "campo": "cabecera.numero", "fuente": "pdf:pagina:1:linea:1", "literal": "0042",
        }]})}})

    provider = HTTPProvider("ollama", "ficticio", "http://127.0.0.1:11434/api/chat", 1, 0,
                            transport=httpx.MockTransport(fake))
    assert extract("pdf", stream.getvalue()).cabecera.numero is None
    candidate = extract("pdf", stream.getvalue(), provider)
    assert candidate.cabecera.numero == "0042"
    assert candidate.evidencia["cabecera.numero"].ubicacion == "pdf:pagina:1:linea:1"
