"""Recepción, revisión, decisión y registro. Cada escritura usa una transacción."""

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import PurePosixPath
import re
import sqlite3

from src.db import digest, transaction
from src.models import Finding, ProposalInput
from src.rules import canonical, cents, has_blocks, invoice_key, today, validate

MAX_FILE = 2 * 1024 * 1024
DOCUMENT_FIELDS = "id, operador_id, nombre, formato, hash, recibido_en, estado, fase_error, ultimo_estado"


class Problem(Exception):
    def __init__(self, status, code, detail, fields=None):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.fields = fields or []

    def payload(self):
        return {"codigo": self.code, "detalle": self.detail, "campos": self.fields}


@dataclass
class Result:
    status: int
    body: dict


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def fingerprint(value):
    return digest(encoded(value).encode())


def replay_request(db, actor, operation, key, signature):
    saved = db.execute(
        """SELECT * FROM solicitudes_idempotentes
           WHERE usuario_id = ? AND operacion = ? AND clave = ?""",
        (actor, operation, key),
    ).fetchone()
    if not saved:
        return None
    if saved["huella"] != signature:
        raise Problem(409, "clave_reutilizada", "La clave ya corresponde a otra solicitud.")
    return Result(saved["estado_http"], json.loads(saved["respuesta"]))


def write_once(db, actor, operation, key, body, action):
    signature = fingerprint(body)
    with transaction(db):
        saved = replay_request(db, actor, operation, key, signature)
        if saved:
            return saved
        result = action()
        db.execute("INSERT INTO solicitudes_idempotentes VALUES (?, ?, ?, ?, ?, ?)",
                   (actor, operation, key, signature, result.status, encoded(result.body)))
        return result


def audit(db, doc, actor, request_id, event, proposal=None, outcome=None):
    db.execute(
        """INSERT INTO auditoria(documento_id, usuario_id, propuesta_id, evento, fecha, solicitud_id, resultado)
           VALUES (?, ?, ?, ?, ?, ?, ?)""", (doc, actor, proposal, event, utc_now(), request_id, outcome)
    )


def document(db, doc_id):
    row = db.execute(f"SELECT {DOCUMENT_FIELDS} FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        raise Problem(404, "documento_no_encontrado", "El documento no existe.")
    return dict(row)


def proposal_dict(row):
    return {**dict(row), "contenido": json.loads(row["contenido"]), "validaciones": json.loads(row["validaciones"])}


def latest(db, doc_id):
    return db.execute(
        "SELECT * FROM propuestas WHERE documento_id = ? ORDER BY version DESC LIMIT 1", (doc_id,)
    ).fetchone()


def decision_for(db, proposal_id):
    return db.execute("SELECT * FROM aprobaciones WHERE propuesta_id = ?", (proposal_id,)).fetchone()


def current(db, proposal_id):
    row = db.execute("SELECT * FROM propuestas WHERE id = ?", (proposal_id,)).fetchone()
    if row is None:
        raise Problem(404, "propuesta_no_encontrada", "La propuesta no existe.")
    doc = document(db, row["documento_id"])
    if latest(db, doc["id"])["id"] != proposal_id:
        raise Problem(409, "version_obsoleta", "La propuesta ya tiene una versión posterior.")
    return row, doc


def set_state(db, doc_id, state):
    db.execute("UPDATE documentos SET estado = ?, fase_error = NULL, ultimo_estado = NULL WHERE id = ?",
               (state, doc_id))


def validate_file(filename, data):
    name = PurePosixPath((filename or "").replace("\\", "/")).name
    suffix = PurePosixPath(name).suffix.lower().removeprefix(".")
    if not name or len(name) > 200 or any(ord(char) < 32 for char in name):
        raise Problem(422, "nombre_invalido", "Indique un nombre de archivo válido.")
    if not data:
        raise Problem(422, "archivo_vacio", "El documento está vacío.")
    if len(data) > MAX_FILE:
        raise Problem(413, "archivo_excedido", "El archivo supera 2 MiB.")
    if suffix == "pdf" and re.match(rb"%PDF-[0-9]\.[0-9]", data) and b"%%EOF" in data[-1024:]:
        return name, suffix
    if suffix in ("csv", "xml"):
        try:
            text = data.decode("utf-8-sig")
            if suffix == "csv" and "\x00" not in text and not text.lstrip().startswith(("<", "%PDF")):
                if len(next(csv.reader(text.splitlines()[:1], strict=True), [])) >= 2:
                    return name, suffix
            if suffix == "xml" and "<!DOCTYPE" not in text.upper() and "<!ENTITY" not in text.upper():
                if re.match(r"\s*(?:<\?xml[^?]*\?>\s*)?<factura_simulada(?:\s|>)", text) and text.rstrip().endswith("</factura_simulada>"):
                    return name, suffix
        except (UnicodeDecodeError, csv.Error):
            pass
    raise Problem(415, "formato_no_admitido", "Se admite PDF, CSV UTF-8 y XML simplificado sin DTD.")


def receive(db, actor, key, request_id, filename, data):
    name, fmt = validate_file(filename, data)
    file_hash = digest(data)

    def action():
        existing = db.execute("SELECT id FROM documentos WHERE hash = ?", (file_hash,)).fetchone()
        if existing:
            audit(db, existing["id"], actor, request_id, "duplicado_binario")
            return Result(200, document(db, existing["id"]))
        doc_id = db.execute(
            """INSERT INTO documentos(operador_id, nombre, formato, hash, contenido, recibido_en, estado)
               VALUES (?, ?, ?, ?, ?, ?, 'recibido')""", (actor, name, fmt, file_hash, data, utc_now())
        ).lastrowid
        audit(db, doc_id, actor, request_id, "recibido")
        return Result(201, document(db, doc_id))

    return write_once(db, actor, "recepcion", key, {"hash": file_hash, "nombre": name}, action)


def propose(db, actor, key, request_id, doc_id, data, capture=False):
    body = data.model_dump(mode="json")

    def action():
        doc = document(db, doc_id)
        assign = doc["operador_id"] != actor and not capture and db.execute(
            "SELECT 1 FROM usuarios_tecnicos WHERE usuario_id = ? AND alcance = 'ingesta'", (doc["operador_id"],)
        ).fetchone()
        if doc["operador_id"] != actor and not assign:
            raise Problem(403, "operador_no_responsable", "Solo el operador responsable puede editar.")
        previous = latest(db, doc_id)
        version = previous["version"] if previous else 0
        allowed = ("recibido", "extraído") if capture else ("recibido", "extraído", "pendiente de revisión")
        recovering = doc["estado"] == "error" and doc["fase_error"] == "extraccion"
        if (doc["estado"] not in allowed and not recovering) or data.version_esperada != version:
            raise Problem(409, "version_o_estado_invalido", "Revise el estado y la versión vigente.")

        if assign:
            db.execute("UPDATE documentos SET operador_id = ? WHERE id = ?", (actor, doc_id))
            audit(db, doc_id, actor, request_id, "asignado_operador")

        normalized = data.model_copy(deep=True)
        header = normalized.cabecera
        header.nit, header.prefijo, header.numero = invoice_key(header)
        for line in normalized.lineas:
            line.sku, line.unidad = canonical(line.sku), canonical(line.unidad)
        findings = validate(db, doc, normalized, today())
        content = normalized.model_dump(mode="json")
        if doc["estado"] in ("recibido", "error"):
            set_state(db, doc_id, "extraído")
            audit(db, doc_id, actor, request_id, "captura_manual")
        return save_proposal(db, doc_id, actor, request_id, version + 1, content, findings)

    operation = "extraccion_manual" if capture else "propuesta"
    return write_once(db, actor, operation, key, {"documento": doc_id, "datos": body}, action)


def save_proposal(db, doc_id, actor, request_id, version, content, findings):
    messages = [item.model_dump() for item in findings]
    proposal_id = db.execute(
        """INSERT INTO propuestas(documento_id, autor_id, version, huella, contenido, validaciones, creada_en)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (doc_id, actor, version, fingerprint(content), encoded(content), encoded(messages), utc_now()),
    ).lastrowid
    set_state(db, doc_id, "pendiente de revisión")
    audit(db, doc_id, actor, request_id, "propuesta", proposal_id)
    audit_findings(db, doc_id, actor, request_id, proposal_id, findings)
    row = db.execute("SELECT * FROM propuestas WHERE id = ?", (proposal_id,)).fetchone()
    return Result(201, proposal_dict(row))


def audit_findings(db, doc_id, actor, request_id, proposal_id, findings):
    for code in sorted({item.codigo for item in findings if item.severidad == "bloqueo"}):
        audit(db, doc_id, actor, request_id, "bloqueo", proposal_id, code)


def verified_content(proposal):
    content = json.loads(proposal["contenido"])
    if fingerprint(content) != proposal["huella"]:
        raise Problem(409, "huella_invalida", "La huella de la propuesta ya no coincide.")
    return content


def require_independent(doc, proposal, actor):
    if actor in (doc["operador_id"], proposal["autor_id"]):
        raise Problem(403, "separacion_de_funciones", "La operación requiere una persona distinta del operador.")


def decide(db, actor, key, request_id, proposal_id, payload):
    def action():
        proposal, doc = current(db, proposal_id)
        require_independent(doc, proposal, actor)
        if doc["estado"] != "pendiente de revisión" or decision_for(db, proposal_id):
            raise Problem(409, "decision_no_disponible", "La propuesta no admite una decisión.")
        if payload.huella != proposal["huella"]:
            raise Problem(409, "huella_invalida", "La huella revisada no corresponde al contenido vigente.")
        raw_content = verified_content(proposal)
        if payload.decision == "aprobar":
            reviewed_findings = [Finding.model_validate(item) for item in json.loads(proposal["validaciones"])]
            if has_blocks(reviewed_findings):
                return validation_result(reviewed_findings)
            content = ProposalInput.model_validate(raw_content)
            findings = validate(db, doc, content, today())
            if has_blocks(findings):
                audit_findings(db, doc["id"], actor, request_id, proposal_id, findings)
                return validation_result(findings)
        db.execute(
            "INSERT INTO aprobaciones(propuesta_id, aprobador_id, decision, huella, motivo, fecha) VALUES (?, ?, ?, ?, ?, ?)",
            (proposal_id, actor, payload.decision, payload.huella, payload.motivo, utc_now()),
        )
        new_state = "aprobado" if payload.decision == "aprobar" else "rechazado"
        set_state(db, doc["id"], new_state)
        audit(db, doc["id"], actor, request_id, new_state, proposal_id)
        return Result(201, dict(decision_for(db, proposal_id)))

    return write_once(db, actor, "decision", key, {"propuesta": proposal_id, **payload.model_dump()}, action)


def validation_result(findings):
    conflicts = {"duplicado_empresarial", "recepcion_ya_registrada"}
    status = 409 if any(item.codigo in conflicts for item in findings) else 422
    return Result(status, Problem(status, "validacion_bloqueada", "La propuesta tiene bloqueos.",
                                  [item.model_dump() for item in findings]).payload())


def register(db, actor, key, request_id, proposal_id):
    def action():
        proposal, doc = current(db, proposal_id)
        require_independent(doc, proposal, actor)
        decision = decision_for(db, proposal_id)
        if not decision or decision["decision"] != "aprobar" or decision["huella"] != proposal["huella"]:
            raise Problem(409, "sin_aprobacion", "Se requiere una aprobación humana vigente.")
        if doc["estado"] == "registrado":
            result = db.execute(
                """SELECT f.id AS factura_id, c.id AS cuenta_id FROM facturas f
                   JOIN cuentas_por_pagar c ON c.factura_id = f.id WHERE f.aprobacion_id = ?""",
                (decision["id"],),
            ).fetchone()
            return Result(200, dict(result))
        recoverable = (doc["estado"], doc["fase_error"], doc["ultimo_estado"]) == ("error", "registro", "aprobado")
        if doc["estado"] != "aprobado" and not recoverable:
            raise Problem(409, "estado_no_registrable", "El documento requiere nueva revisión.")

        raw_content = verified_content(proposal)
        content = ProposalInput.model_validate(raw_content)
        findings = validate(db, doc, content, today())
        if has_blocks(findings):
            set_state(db, doc["id"], "pendiente de revisión")
            audit(db, doc["id"], actor, request_id, "aprobacion_invalidada", proposal_id)
            audit_findings(db, doc["id"], actor, request_id, proposal_id, findings)
            return validation_result(findings)

        ids = persist_invoice(db, doc["id"], decision["id"], content)
        set_state(db, doc["id"], "registrado")
        audit(db, doc["id"], actor, request_id, "registrado", proposal_id)
        return Result(201, ids)

    try:
        return write_once(db, actor, "registro", key, {"propuesta": proposal_id}, action)
    except sqlite3.DatabaseError:
        # Tras revertir todas las escrituras financieras, conservar la fase si SQLite permite escribir.
        try:
            with transaction(db):
                row = db.execute(
                    """SELECT d.id FROM documentos d JOIN propuestas p ON p.documento_id = d.id
                       WHERE p.id = ? AND d.estado IN ('aprobado', 'error')
                         AND p.version = (SELECT MAX(version) FROM propuestas WHERE documento_id = d.id)""",
                    (proposal_id,),
                ).fetchone()
                if row:
                    db.execute(
                        """UPDATE documentos SET estado = 'error', fase_error = 'registro', ultimo_estado = 'aprobado'
                           WHERE id = ?""", (row["id"],)
                    )
                    audit(db, row["id"], actor, request_id, "error_tecnico", proposal_id, "registro")
        except sqlite3.Error:
            pass
        raise


def persist_invoice(db, doc_id, decision_id, content):
    header = content.cabecera
    supplier_id = db.execute("SELECT id FROM proveedores WHERE nit = ?", (header.nit,)).fetchone()["id"]
    total = cents(header.total_cop)
    invoice_id = db.execute(
        """INSERT INTO facturas(documento_id, aprobacion_id, proveedor_id, prefijo, numero, referencia_compra,
                   emision, vencimiento, base_centavos, impuesto_centavos, total_centavos)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (doc_id, decision_id, supplier_id, header.prefijo, header.numero, header.referencia_compra,
         header.emision.isoformat(), header.vencimiento.isoformat(), cents(header.base_cop),
         cents(header.impuesto_cop), total),
    ).lastrowid
    for line in content.lineas:
        detail_id = db.execute(
            """INSERT INTO detalles_factura(factura_id, linea, sku, unidad, cantidad, precio_unitario_centavos,
                       tasa_impuesto_pb, base_centavos, impuesto_centavos, total_centavos)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (invoice_id, line.linea, line.sku, line.unidad, line.cantidad, cents(line.precio_unitario_cop),
             line.tasa_impuesto_pb, cents(line.base_cop), cents(line.impuesto_cop), cents(line.total_linea_cop)),
        ).lastrowid
        db.execute("INSERT INTO movimientos_inventario(detalle_id, fecha, cantidad) VALUES (?, ?, ?)",
                   (detail_id, utc_now(), line.cantidad))
    payable_id = db.execute("INSERT INTO cuentas_por_pagar(factura_id, importe_centavos) VALUES (?, ?)",
                            (invoice_id, total)).lastrowid
    return {"factura_id": invoice_id, "cuenta_id": payable_id}
