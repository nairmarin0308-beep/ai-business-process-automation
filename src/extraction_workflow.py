"""Convierte una extracción en un borrador que aún requiere revisión humana."""

from time import perf_counter

from pydantic import ValidationError

from src import purchases
from src.db import digest
from src.extraction_models import ExtractedDraft
from src.extractors import ExtractionError, extract
from src.llm import configured_provider
from src.models import Finding, InvoiceHeader, ProposalInput
from src.rules import today, validate


def validation_capture(report, confirmed, evidence):
    header = report.cabecera.model_dump(include=set(InvoiceHeader.model_fields))
    if header["observaciones"] is None:
        del header["observaciones"]
    lines = []
    for line in report.lineas:
        values = line.model_dump()
        if values["descripcion"] is None:
            del values["descripcion"]
        lines.append(values)
    return ProposalInput.model_validate({
        "version_esperada": 0,
        "recepcion_confirmada": confirmed,
        "evidencia": evidence,
        "cabecera": header,
        "lineas": lines,
    })


def review_findings(db, doc, report, as_of=None):
    findings = []
    as_of = as_of or today()
    # La factura operativa requiere campos completos. El borrador conserva los null originales.
    try:
        structured = validation_capture(report, False, "Documento de origen conservado; recepción por confirmar.")
        findings.extend(validate(db, doc, structured, as_of))
    except ValidationError as error:
        for field in error.errors():
            parts = list(field["loc"])
            if len(parts) > 1 and parts[0] == "lineas" and isinstance(parts[1], int):
                parts[1] += 1
            findings.append(Finding(
                codigo="campo_por_revisar", severidad="bloqueo",
                campo=".".join(map(str, parts)), detalle="Revise el dato ausente o incompatible con la API.",
            ))
    findings.append(Finding(
        codigo="revision_humana_requerida", severidad="bloqueo", campo="recepcion_confirmada",
        detalle="El operador responsable debe confirmar la recepción y crear una versión manual.",
    ))
    for issue in report.advertencias:
        findings.append(Finding(
            codigo=issue.codigo, severidad="advertencia", campo=issue.campo or "extraccion",
            detalle="Revise la evidencia y las advertencias de extracción.",
        ))
    return findings


def can_extract(db, actor, doc_id):
    doc = purchases.document(db, doc_id)
    if doc["operador_id"] != actor:
        raise purchases.Problem(403, "operador_no_responsable", "Solo el operador responsable puede extraer.")
    retry = doc["estado"] == "error" and doc["fase_error"] == "extraccion"
    if (doc["estado"] != "recibido" and not retry) or purchases.latest(db, doc_id):
        raise purchases.Problem(409, "extraccion_no_disponible", "El documento ya tiene una propuesta o no admite extracción.")
    return doc


def start_extraction(db, actor, key, request_id, doc_id, method, provider_factory=configured_provider):
    input_data = {"documento": doc_id, "metodo": method}
    operation = "extraccion_automatica"
    replay = purchases.replay_request(db, actor, operation, key, purchases.fingerprint(input_data))
    if replay:
        return replay

    doc = can_extract(db, actor, doc_id)
    source = db.execute("SELECT contenido FROM documentos WHERE id = ?", (doc_id,)).fetchone()["contenido"]
    started = perf_counter()
    provider = None
    report = None
    failure = None
    failure_status = 422
    try:
        if method == "modelo":
            provider = provider_factory()
            if provider is None:
                raise ExtractionError("modelo_deshabilitado")
        if digest(source) != doc["hash"]:
            raise ExtractionError("huella_documento_invalida")
        report = extract(doc["formato"], source, provider)
    except ExtractionError as error:
        failure = error.code
        if failure in ("modelo_deshabilitado", "proveedor_no_habilitado", "configuracion_modelo_invalida"):
            failure_status = 503

    def action():
        current = can_extract(db, actor, doc_id)
        if failure:
            metadata = {
                "metodo": method, "proveedor": provider.name if provider else None,
                "version_proveedor": provider.version if provider else None,
                "error": failure, "duracion_ms": round((perf_counter() - started) * 1000, 3),
            }
            if failure_status != 503:
                db.execute("""UPDATE documentos SET estado='error', fase_error='extraccion', ultimo_estado='recibido'
                              WHERE id=?""", (doc_id,))
            purchases.audit(db, doc_id, actor, request_id, "error_tecnico", outcome=purchases.encoded(metadata))
            error = purchases.Problem(failure_status, failure, "No se completó la extracción. La captura manual sigue disponible.")
            return purchases.Result(failure_status, error.payload())

        purchases.set_state(db, doc_id, "extraído")
        metadata = report.model_dump(mode="json", exclude={"cabecera", "lineas", "evidencia"})
        purchases.audit(db, doc_id, actor, request_id, "extraccion_automatica", outcome=purchases.encoded(metadata))
        content = ExtractedDraft(extraccion=report).model_dump(mode="json")
        findings = review_findings(db, current, report)
        return purchases.save_proposal(db, doc_id, actor, request_id, 1, content, findings)

    # La extracción y cualquier red suceden antes de tomar el bloqueo de escritura.
    return purchases.write_once(db, actor, operation, key, input_data, action)
