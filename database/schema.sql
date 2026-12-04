PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    identidad TEXT NOT NULL UNIQUE,
    rol TEXT NOT NULL CHECK (rol IN ('operador', 'aprobador', 'consulta')),
    token_hash TEXT NOT NULL UNIQUE CHECK (length(token_hash) = 64),
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
) STRICT;
CREATE TABLE IF NOT EXISTS usuarios_tecnicos (
    usuario_id INTEGER PRIMARY KEY REFERENCES usuarios(id),
    alcance TEXT NOT NULL CHECK (alcance IN ('ingesta', 'indicadores', 'mcp_consulta'))
) STRICT;
CREATE TABLE IF NOT EXISTS proveedores (
    id TEXT PRIMARY KEY NOT NULL,
    nit TEXT NOT NULL UNIQUE,
    razon_social TEXT NOT NULL,
    direccion TEXT NOT NULL,
    activo INTEGER NOT NULL CHECK (activo IN (0, 1))
) STRICT;
CREATE TABLE IF NOT EXISTS productos (
    sku TEXT PRIMARY KEY NOT NULL,
    nombre TEXT NOT NULL,
    categoria TEXT NOT NULL,
    unidad TEXT NOT NULL,
    precio_referencia_centavos INTEGER NOT NULL CHECK (precio_referencia_centavos > 0),
    existencia_inicial INTEGER NOT NULL CHECK (existencia_inicial >= 0),
    tasa_impuesto_pb INTEGER NOT NULL CHECK (tasa_impuesto_pb IN (0, 500, 1900)),
    activo INTEGER NOT NULL CHECK (activo IN (0, 1))
) STRICT;
CREATE TABLE IF NOT EXISTS recepciones (
    referencia_compra TEXT NOT NULL,
    linea INTEGER NOT NULL CHECK (linea > 0),
    sku TEXT NOT NULL REFERENCES productos(sku),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    unidad TEXT NOT NULL,
    PRIMARY KEY (referencia_compra, linea)
) STRICT;
CREATE TABLE IF NOT EXISTS documentos (
    id INTEGER PRIMARY KEY,
    operador_id INTEGER NOT NULL REFERENCES usuarios(id),
    nombre TEXT NOT NULL,
    formato TEXT NOT NULL CHECK (formato IN ('pdf', 'csv', 'xml')),
    hash TEXT NOT NULL UNIQUE CHECK (length(hash) = 64),
    contenido BLOB NOT NULL CHECK (length(contenido) BETWEEN 1 AND 2097152),
    recibido_en TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN (
        'recibido', 'extraído', 'pendiente de revisión', 'aprobado', 'rechazado', 'registrado', 'error'
    )),
    fase_error TEXT,
    ultimo_estado TEXT
) STRICT;
CREATE TABLE IF NOT EXISTS propuestas (
    id INTEGER PRIMARY KEY,
    documento_id INTEGER NOT NULL REFERENCES documentos(id),
    autor_id INTEGER NOT NULL REFERENCES usuarios(id),
    version INTEGER NOT NULL CHECK (version > 0),
    huella TEXT NOT NULL CHECK (length(huella) = 64),
    contenido TEXT NOT NULL CHECK (json_valid(contenido)),
    validaciones TEXT NOT NULL CHECK (json_valid(validaciones)),
    creada_en TEXT NOT NULL,
    UNIQUE (documento_id, version)
) STRICT;
CREATE TABLE IF NOT EXISTS aprobaciones (
    id INTEGER PRIMARY KEY,
    propuesta_id INTEGER NOT NULL UNIQUE REFERENCES propuestas(id),
    aprobador_id INTEGER NOT NULL REFERENCES usuarios(id),
    decision TEXT NOT NULL CHECK (decision IN ('aprobar', 'rechazar')),
    huella TEXT NOT NULL CHECK (length(huella) = 64),
    motivo TEXT,
    fecha TEXT NOT NULL,
    CHECK (decision <> 'rechazar' OR (motivo IS NOT NULL AND length(trim(motivo)) > 0))
) STRICT;
CREATE TABLE IF NOT EXISTS facturas (
    id INTEGER PRIMARY KEY,
    documento_id INTEGER NOT NULL UNIQUE REFERENCES documentos(id),
    aprobacion_id INTEGER NOT NULL UNIQUE REFERENCES aprobaciones(id),
    proveedor_id TEXT NOT NULL REFERENCES proveedores(id),
    prefijo TEXT NOT NULL,
    numero TEXT NOT NULL CHECK (length(numero) > 0),
    referencia_compra TEXT NOT NULL,
    emision TEXT NOT NULL,
    vencimiento TEXT NOT NULL CHECK (vencimiento >= emision),
    base_centavos INTEGER NOT NULL CHECK (base_centavos > 0),
    impuesto_centavos INTEGER NOT NULL CHECK (impuesto_centavos >= 0),
    total_centavos INTEGER NOT NULL CHECK (total_centavos = base_centavos + impuesto_centavos),
    UNIQUE (proveedor_id, prefijo, numero)
) STRICT;
CREATE TABLE IF NOT EXISTS detalles_factura (
    id INTEGER PRIMARY KEY,
    factura_id INTEGER NOT NULL REFERENCES facturas(id),
    linea INTEGER NOT NULL CHECK (linea > 0),
    sku TEXT NOT NULL REFERENCES productos(sku),
    unidad TEXT NOT NULL,
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    precio_unitario_centavos INTEGER NOT NULL CHECK (precio_unitario_centavos > 0),
    tasa_impuesto_pb INTEGER NOT NULL CHECK (tasa_impuesto_pb IN (0, 500, 1900)),
    base_centavos INTEGER NOT NULL CHECK (base_centavos = cantidad * precio_unitario_centavos),
    impuesto_centavos INTEGER NOT NULL CHECK (
        impuesto_centavos = (base_centavos * tasa_impuesto_pb + 5000) / 10000
    ),
    total_centavos INTEGER NOT NULL CHECK (total_centavos = base_centavos + impuesto_centavos),
    UNIQUE (factura_id, linea)
) STRICT;
CREATE TABLE IF NOT EXISTS movimientos_inventario (
    id INTEGER PRIMARY KEY,
    detalle_id INTEGER NOT NULL UNIQUE REFERENCES detalles_factura(id),
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'entrada' CHECK (tipo = 'entrada'),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0)
) STRICT;
CREATE TABLE IF NOT EXISTS cuentas_por_pagar (
    id INTEGER PRIMARY KEY,
    factura_id INTEGER NOT NULL UNIQUE REFERENCES facturas(id),
    importe_centavos INTEGER NOT NULL CHECK (importe_centavos > 0),
    estado TEXT NOT NULL DEFAULT 'abierto' CHECK (estado = 'abierto')
) STRICT;
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    documento_id INTEGER NOT NULL REFERENCES documentos(id),
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    propuesta_id INTEGER REFERENCES propuestas(id),
    evento TEXT NOT NULL,
    fecha TEXT NOT NULL,
    solicitud_id TEXT NOT NULL,
    resultado TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS auditoria_documento ON auditoria(documento_id, id);
CREATE INDEX IF NOT EXISTS detalles_sku ON detalles_factura(sku);
CREATE UNIQUE INDEX IF NOT EXISTS factura_recepcion_unica ON facturas(referencia_compra);
CREATE TABLE IF NOT EXISTS solicitudes_idempotentes (
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    operacion TEXT NOT NULL,
    clave TEXT NOT NULL,
    huella TEXT NOT NULL CHECK (length(huella) = 64),
    estado_http INTEGER NOT NULL,
    respuesta TEXT NOT NULL CHECK (json_valid(respuesta)),
    PRIMARY KEY (usuario_id, operacion, clave)
) STRICT;

CREATE TRIGGER IF NOT EXISTS propuesta_sin_edicion BEFORE UPDATE ON propuestas
BEGIN SELECT RAISE(ABORT, 'propuesta inmutable'); END;
CREATE TRIGGER IF NOT EXISTS propuesta_sin_borrado BEFORE DELETE ON propuestas
BEGIN SELECT RAISE(ABORT, 'propuesta inmutable'); END;
CREATE TRIGGER IF NOT EXISTS decision_sin_edicion BEFORE UPDATE ON aprobaciones
BEGIN SELECT RAISE(ABORT, 'decisión inmutable'); END;
CREATE TRIGGER IF NOT EXISTS decision_sin_borrado BEFORE DELETE ON aprobaciones
BEGIN SELECT RAISE(ABORT, 'decisión inmutable'); END;
CREATE TRIGGER IF NOT EXISTS auditoria_sin_edicion BEFORE UPDATE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoría de solo anexado'); END;
CREATE TRIGGER IF NOT EXISTS auditoria_sin_borrado BEFORE DELETE ON auditoria
BEGIN SELECT RAISE(ABORT, 'auditoría de solo anexado'); END;

CREATE TRIGGER IF NOT EXISTS comprobar_decision BEFORE INSERT ON aprobaciones
WHEN NOT EXISTS (
    SELECT 1 FROM propuestas p
    JOIN documentos d ON d.id = p.documento_id
    JOIN usuarios u ON u.id = NEW.aprobador_id
    WHERE p.id = NEW.propuesta_id AND p.huella = NEW.huella
      AND d.estado = 'pendiente de revisión' AND u.activo = 1 AND u.rol = 'aprobador'
      AND (NEW.decision = 'rechazar' OR NOT EXISTS (
          SELECT 1 FROM json_each(p.validaciones) WHERE json_extract(value, '$.severidad') = 'bloqueo'
      ))
      AND u.id NOT IN (p.autor_id, d.operador_id)
      AND p.version = (SELECT MAX(version) FROM propuestas WHERE documento_id = d.id)
)
BEGIN SELECT RAISE(ABORT, 'decisión no autorizada'); END;

CREATE TRIGGER IF NOT EXISTS comprobar_aprobacion BEFORE INSERT ON facturas
WHEN NOT EXISTS (
    SELECT 1 FROM aprobaciones a
    JOIN propuestas p ON p.id = a.propuesta_id
    JOIN documentos d ON d.id = p.documento_id
    WHERE a.id = NEW.aprobacion_id AND d.id = NEW.documento_id
      AND a.decision = 'aprobar' AND a.huella = p.huella
      AND (d.estado = 'aprobado' OR (d.estado = 'error' AND d.fase_error = 'registro'
                                    AND d.ultimo_estado = 'aprobado'))
      AND p.version = (SELECT MAX(version) FROM propuestas WHERE documento_id = d.id)
)
BEGIN SELECT RAISE(ABORT, 'factura sin aprobación vigente'); END;

CREATE TRIGGER IF NOT EXISTS movimiento_coherente BEFORE INSERT ON movimientos_inventario
WHEN NEW.cantidad <> (SELECT cantidad FROM detalles_factura WHERE id = NEW.detalle_id)
BEGIN SELECT RAISE(ABORT, 'cantidad de movimiento inconsistente'); END;

CREATE TRIGGER IF NOT EXISTS cuenta_coherente BEFORE INSERT ON cuentas_por_pagar
WHEN NEW.importe_centavos <> (SELECT total_centavos FROM facturas WHERE id = NEW.factura_id)
BEGIN SELECT RAISE(ABORT, 'importe de cuenta inconsistente'); END;
