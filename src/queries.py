"""Consultas y métricas del prototipo. Las fechas de informes usan Bogotá."""

from datetime import date, datetime, time, timedelta, timezone
from statistics import median

from src.purchases import DOCUMENT_FIELDS, Problem
from src.rules import BOGOTA

PENDING = ("recibido", "extraído", "pendiente de revisión", "aprobado")


def bounds(start, end):
    if start and end and start > end:
        raise Problem(422, "rango_invalido", "La fecha inicial excede la fecha final.")
    lower = datetime.combine(start, time.min, BOGOTA).astimezone(timezone.utc).isoformat() if start else ""
    # Usar el extremo inclusivo evita desbordamientos sin cambiar la fecha solicitada.
    upper = datetime.combine(end, time.max, BOGOTA).astimezone(timezone.utc).isoformat() if end and end < date.max else "~"
    return lower, upper


def documents(db, state, start, end, limit, offset):
    lower, upper = bounds(start, end)
    return rows(db, f"""SELECT {DOCUMENT_FIELDS} FROM documentos
                    WHERE (? IS NULL OR estado = ?) AND recibido_en BETWEEN ? AND ?
                    ORDER BY id LIMIT ? OFFSET ?""", (state, state, lower, upper, limit, offset))


def rows(db, sql, parameters=()):
    return [dict(row) for row in db.execute(sql, parameters)]


def inventory(db, limit, offset, sku, maximum=None):
    return rows(
        db, """SELECT p.sku, p.nombre, p.unidad, p.existencia_inicial,
                      COALESCE(SUM(m.cantidad), 0) AS entradas,
                      p.existencia_inicial + COALESCE(SUM(m.cantidad), 0) AS existencia
               FROM productos p LEFT JOIN detalles_factura d ON d.sku = p.sku
               LEFT JOIN movimientos_inventario m ON m.detalle_id = d.id
               WHERE (? IS NULL OR p.sku = ?)
               GROUP BY p.sku
               HAVING (? IS NULL OR p.existencia_inicial + COALESCE(SUM(m.cantidad), 0) <= ?)
               ORDER BY p.sku LIMIT ? OFFSET ?""", (sku, sku, maximum, maximum, limit, offset),
    )


def payables(db, start, end, limit, offset):
    if start and end and start > end:
        raise Problem(422, "rango_invalido", "La fecha inicial excede la fecha final.")
    return rows(
        db, """SELECT c.id, c.factura_id, f.proveedor_id, f.vencimiento, c.estado, c.importe_centavos
               FROM cuentas_por_pagar c JOIN facturas f ON f.id = c.factura_id
               WHERE f.vencimiento BETWEEN ? AND ? ORDER BY f.vencimiento, c.id LIMIT ? OFFSET ?""",
        (start.isoformat() if start else "", end.isoformat() if end and end < date.max else "~", limit, offset),
    )


def indicators(db, start, end, today):
    lower, upper = bounds(start, end)
    events = db.execute(
        """SELECT a.evento, a.documento_id, a.propuesta_id, a.resultado, a.fecha, d.recibido_en
           FROM auditoria a JOIN documentos d ON d.id = a.documento_id
           WHERE a.fecha BETWEEN ? AND ?""", (lower, upper),
    ).fetchall()
    elapsed = [
        (datetime.fromisoformat(row["fecha"]) - datetime.fromisoformat(row["recibido_en"])).total_seconds() / 60
        for row in events if row["evento"] == "registrado"
    ]
    counts = dict(db.execute("SELECT estado, COUNT(*) FROM documentos GROUP BY estado"))
    due = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(c.importe_centavos), 0)
           FROM cuentas_por_pagar c JOIN facturas f ON f.id = c.factura_id
           WHERE c.estado = 'abierto' AND f.vencimiento < ?""", (today.isoformat(),),
    ).fetchone()
    soon = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(c.importe_centavos), 0)
           FROM cuentas_por_pagar c JOIN facturas f ON f.id = c.factura_id
           WHERE c.estado = 'abierto' AND f.vencimiento BETWEEN ? AND ?""",
        (today.isoformat(), (today + timedelta(days=7)).isoformat()),
    ).fetchone()
    duplicates = {row["propuesta_id"] for row in events if row["resultado"] == "duplicado_empresarial"}
    return {
        "minutos_mediana": median(elapsed) if elapsed else None,
        "exactitud_extraccion": None,
        "documentos_con_bloqueos": len({row["documento_id"] for row in events if row["evento"] == "bloqueo"}),
        "documentos_con_errores_tecnicos": len({row["documento_id"] for row in events if row["evento"] == "error_tecnico"}),
        "duplicados_binarios": sum(row["evento"] == "duplicado_binario" for row in events),
        "duplicados_empresariales": len(duplicates),
        "pendientes": {state: counts.get(state, 0) for state in PENDING},
        "errores_recuperables": counts.get("error", 0),
        "vencidas": {"cantidad": due[0], "importe_centavos": due[1]},
        "proximas": {"cantidad": soon[0], "importe_centavos": soon[1]},
    }



def movements(db, sku, start, end, limit, offset):
    lower, upper = bounds(start, end)
    return rows(db, """SELECT m.id, d.factura_id, d.sku, d.unidad, m.cantidad, m.tipo, m.fecha
                       FROM movimientos_inventario m JOIN detalles_factura d ON d.id = m.detalle_id
                       WHERE (? IS NULL OR d.sku = ?) AND m.fecha BETWEEN ? AND ?
                       ORDER BY m.id DESC LIMIT ? OFFSET ?""",
                (sku, sku, lower, upper, limit, offset))
