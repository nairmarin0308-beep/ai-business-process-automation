# Modelo de datos relacional

Este diseño lógico usa identificadores internos y fechas ISO. Los importes persistidos son enteros en centavos COP y las tasas son puntos básicos (1900 representa 19 %). Los borradores usan el mismo contrato monetario cuando el valor se puede normalizar y conservan el valor original para revisión.

```mermaid
erDiagram
  USUARIOS ||--o{ DOCUMENTOS : recibe
  USUARIOS ||--o{ PROPUESTAS : prepara
  USUARIOS ||--o{ APROBACIONES : decide
  USUARIOS o|--o{ AUDITORIA : origina
  DOCUMENTOS ||--o{ PROPUESTAS : tiene_versiones
  DOCUMENTOS ||--o{ AUDITORIA : genera
  PROPUESTAS ||--o| APROBACIONES : recibe_decision
  APROBACIONES ||--o| FACTURAS : respalda
  DOCUMENTOS ||--o| FACTURAS : origina
  PROVEEDORES ||--o{ FACTURAS : emite
  FACTURAS ||--|{ DETALLES_FACTURA : contiene
  PRODUCTOS ||--o{ DETALLES_FACTURA : identifica
  DETALLES_FACTURA ||--|| MOVIMIENTOS_INVENTARIO : genera_entrada
  FACTURAS ||--|| CUENTAS_POR_PAGAR : genera
```

| Tabla | Campos principales y restricciones |
| --- | --- |
| `usuarios` | PK id, identidad única, rol operador/aprobador/consulta, activo. Las identidades técnicas tendrán permisos separados y no podrán decidir. |
| `documentos` | PK id, FK operador, hash SHA-256 único, ruta interna, fecha de recepción, estado, fase de error y último estado confirmado. Captura original y evidencias como JSON validado en aplicación. |
| `proveedores` | PK id, identificador tributario canónico único, razón social y activo. |
| `productos` | PK id, SKU único, nombre, unidad, precio de referencia opcional no negativo y activo. |
| `propuestas` | PK id, FK documento y autor humano responsable, versión entera positiva, contenido JSON con campos, líneas, evidencia, referencia de compra y confirmación de recepción, huella del contenido, validaciones y fecha. UNIQUE(documento_id, versión). La versión mayor es la vigente. |
| `aprobaciones` | PK id, FK propuesta única y aprobador, decisión aprobar/rechazar, motivo y fecha. La huella aprobada se conserva. Rechazo exige motivo. La propuesta y la decisión son inmutables. |
| `facturas` | PK id, FK únicas a documento y aprobación, FK proveedor, prefijo no nulo, número, fechas de emisión y vencimiento, base, impuesto y total. UNIQUE(proveedor_id, prefijo, número). |
| `detalles_factura` | PK id, FK factura y producto, número de línea positivo, cantidad entera positiva, precio positivo, tasa admitida, base, impuesto y total. UNIQUE(factura_id, número_línea). |
| `movimientos_inventario` | PK id, FK detalle única, fecha y cantidad positiva. Tipo entrada. El SKU se obtiene del detalle asociado. |
| `cuentas_por_pagar` | PK id, FK factura única, importe positivo y estado abierto. El vencimiento se obtiene de la factura. |
| `auditoria` | PK id, FK documento, FK usuario opcional, identidad del servicio si aplica, evento, fase, versión, fecha UTC, identificador de solicitud y resultado o código de regla. Solo anexar a través de la aplicación. |
| `solicitudes_idempotentes` | PK compuesta por identidad, operación y clave. Guarda huella de la solicitud y respuesta confirmada con referencia al recurso. |

## Integridad

- Activar claves foráneas en cada conexión y restringir el borrado de registros referenciados. Desactivar catálogos mediante su estado activo.
- Aplicar restricciones de unicidad y comprobaciones por fila para estados, signos, fechas coherentes y total igual a base más impuesto. Python valida fechas reales y agregados entre tablas.
- El servicio verifica dentro de la transacción que la aprobación pertenezca al mismo documento, que su decisión sea favorable y que coincida con la versión vigente y su huella. También verifica que el aprobador sea una persona distinta del operador responsable.
- La transacción exige al menos un detalle y crea exactamente un movimiento por detalle y una cuenta por factura. Sus cantidades e importes deben coincidir con el detalle y la cabecera. Las claves únicas garantizan como máximo un efecto por origen y la transacción garantiza que estén todos presentes al confirmar.
- Los borradores y la evidencia quedan separados de las tablas registradas. Los catálogos vigentes se revalidan antes del registro. Si cambian de modo incompatible, una nueva versión exige una nueva decisión.
