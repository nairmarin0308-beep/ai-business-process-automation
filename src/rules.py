"""Validaciones de la factura estructurada. Las observaciones son texto opaco."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from src.models import Finding

BOGOTA = ZoneInfo("America/Bogota")


def today():
    return datetime.now(BOGOTA).date()


def cents(value):
    return int(Decimal(value) * 100)


def canonical(value):
    return value.strip().upper()


def invoice_key(header):
    return canonical(header.nit), canonical(header.prefijo), canonical(header.numero)


def validate(db, doc, proposal, as_of):
    findings = []

    def report(code, field, detail, severity="bloqueo"):
        findings.append(Finding(codigo=code, campo=field, detalle=detail, severidad=severity))

    header = proposal.cabecera
    nit, prefix, number = invoice_key(header)
    supplier = db.execute("SELECT id, activo FROM proveedores WHERE nit = ?", (nit,)).fetchone()
    if not supplier:
        report("proveedor_inexistente", "nit", "El proveedor no figura en el catálogo.")
    elif not supplier["activo"]:
        report("proveedor_inactivo", "nit", "El proveedor está inactivo.")
    if not number or not header.referencia_compra:
        report("campo_obligatorio_faltante", "cabecera", "Indique número y referencia de compra.")
    received = datetime.fromisoformat(doc["recibido_en"]).astimezone(BOGOTA).date()
    if header.emision > received:
        report("emision_futura", "emision", "La emisión es posterior a la recepción documental.")
    if header.vencimiento is None:
        report("campo_obligatorio_faltante", "vencimiento", "Indique el vencimiento.")
    elif header.vencimiento < header.emision:
        report("vencimiento_invalido", "vencimiento", "El vencimiento precede a la emisión.")
    elif header.vencimiento < as_of:
        report("vencimiento_pasado", "vencimiento", "La cuenta ya venció.", "advertencia")

    registered = supplier and db.execute(
        """SELECT id FROM facturas WHERE proveedor_id = ? AND prefijo = ? AND numero = ?
           AND documento_id <> ?""", (supplier["id"], prefix, number, doc["id"])
    ).fetchone()
    # Una propuesta válida que ya estaba en revisión conserva prioridad sobre copias posteriores.
    pending = db.execute(
        """SELECT p.id FROM propuestas p JOIN documentos d ON d.id = p.documento_id
           WHERE d.id <> ? AND (d.estado IN ('pendiente de revisión', 'aprobado')
                    OR (d.estado = 'error' AND d.ultimo_estado = 'aprobado'))
             AND p.version = (SELECT MAX(version) FROM propuestas WHERE documento_id = d.id)
             AND json_extract(p.contenido, '$.cabecera.nit') = ?
             AND json_extract(p.contenido, '$.cabecera.prefijo') = ?
             AND json_extract(p.contenido, '$.cabecera.numero') = ?
             AND NOT EXISTS (SELECT 1 FROM json_each(p.validaciones)
                             WHERE json_extract(value, '$.severidad') = 'bloqueo')""",
        (doc["id"], nit, prefix, number),
    ).fetchone()
    if registered or pending:
        report("duplicado_empresarial", "numero", "La clave de factura ya está en uso.")
    elif db.execute("SELECT id FROM facturas WHERE referencia_compra = ? AND documento_id <> ?",
                    (header.referencia_compra, doc["id"])).fetchone():
        report("recepcion_ya_registrada", "referencia_compra", "La recepción ya se aplicó a otra factura.")

    receipts = {r["linea"]: r for r in db.execute(
        "SELECT * FROM recepciones WHERE referencia_compra = ?", (header.referencia_compra,)
    )}
    line_numbers = {line.linea for line in proposal.lineas}
    if not proposal.recepcion_confirmada or not receipts or line_numbers != receipts.keys():
        report("recepcion_no_confirmada", "referencia_compra", "Confirme la recepción completa y su referencia.")
    if len(line_numbers) != len(proposal.lineas):
        report("linea_repetida", "lineas", "Los números de línea deben ser únicos.")

    base_sum = tax_sum = total_sum = 0
    for line in proposal.lineas:
        field = f"lineas.{line.linea}"
        sku = canonical(line.sku)
        unit = canonical(line.unidad)
        product = db.execute("SELECT * FROM productos WHERE sku = ?", (sku,)).fetchone()
        receipt = receipts.get(line.linea)
        price = cents(line.precio_unitario_cop)
        base, tax, total = map(cents, (line.base_cop, line.impuesto_cop, line.total_linea_cop))

        if not product or not product["activo"]:
            report("producto_desconocido" if not product else "producto_inactivo", field + ".sku",
                   "Identifique un SKU activo del catálogo.")
        else:
            if unit != product["unidad"]:
                report("unidad_incorrecta", field + ".unidad", "La unidad difiere del catálogo.")
            if price > 0 and price != product["precio_referencia_centavos"]:
                report("diferencia_precio", field + ".precio_unitario_cop",
                       "El precio difiere del de referencia.", "advertencia")

        if line.cantidad <= 0:
            report("cantidad_no_positiva", field + ".cantidad", "La cantidad debe ser positiva.")
        elif receipt and line.cantidad != receipt["cantidad"]:
            report("cantidad_no_recibida", field + ".cantidad", "La cantidad difiere de la recepción.")
        if receipt and product and (sku != receipt["sku"] or unit != receipt["unidad"]):
            report("producto_no_recibido", field + ".sku", "El SKU o unidad difiere de la recepción.")
        if price <= 0:
            report("precio_invalido", field + ".precio_unitario_cop", "El precio debe ser positivo.")
        if base != price * line.cantidad:
            report("base_incorrecta", field + ".base_cop", "La base difiere de cantidad por precio.")
        if line.tasa_impuesto_pb not in (0, 500, 1900) or tax != (base * line.tasa_impuesto_pb + 5000) // 10000:
            report("impuesto_inconsistente", field + ".impuesto_cop", "El impuesto difiere de la tasa admitida.")
        if total != base + tax:
            report("total_incorrecto", field + ".total_linea_cop", "El total de línea difiere de base más impuesto.")
        base_sum += base
        tax_sum += tax
        total_sum += total

    for field, actual in (("base_cop", base_sum), ("impuesto_cop", tax_sum), ("total_cop", total_sum)):
        if cents(getattr(header, field)) != actual:
            report("total_incorrecto", field, "El importe de cabecera difiere de la suma de líneas.")
    return findings


def has_blocks(findings):
    return any(f.severidad == "bloqueo" for f in findings)
