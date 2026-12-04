# Catálogo de casos de prueba

El corpus contiene 100 casos documentales, de los cuales 88 no tienen anomalías previstas a la fecha de corte. Cada caso se representa en PDF, CSV y XML. Probar los tres formatos en lotes separados o elegir uno por caso para la prueba empresarial. La aprobación humana sigue siendo necesaria para registrar las facturas válidas.

| Documento | Caso esperado | Severidad y comprobación |
| --- | --- | --- |
| `doc-001` a `doc-088` | Válidos | Proveedor y producto activos, recepción concordante, importes coherentes y vencimiento futuro. |
| `doc-089` | `duplicado_empresarial` | Bloqueo. Misma clave de factura que `doc-001`, con contenido binario distinto. Colocar el original en revisión activa o registrado antes de probarlo. |
| `doc-090` | `proveedor_inexistente` | Bloqueo. Identificador fuera del catálogo. |
| `doc-091` | `proveedor_inactivo` | Bloqueo. El proveedor existe y está desactivado. |
| `doc-092` | `producto_desconocido` | Bloqueo. El SKU de la primera línea se sustituyó por FER-X. |
| `doc-093` | `cantidad_no_positiva` | Bloqueo. Cantidad cero en primera línea. Se recalculan sus importes para aislar la validación principal. |
| `doc-094` | `cantidad_no_recibida` | Bloqueo. Cantidad positiva superior en una unidad a la recepción. Los importes siguen siendo coherentes. |
| `doc-095` | `diferencia_precio` | Advertencia. Precio unitario 500 COP superior al de referencia. Se recalculan los importes. |
| `doc-096` | `impuesto_inconsistente` | Bloqueo. Se añaden 100 COP al impuesto de la primera línea. Los subtotales y totales declarados incorporan ese impuesto, que contradice la tasa. |
| `doc-097` | `total_incorrecto` | Bloqueo. El total de cabecera excede en 100 COP la suma de las líneas. |
| `doc-098` | `campo_obligatorio_faltante` | Bloqueo. Vencimiento ausente. |
| `doc-099` | `vencimiento_pasado` | Advertencia. Vencimiento 2026-12-02 con corte 2026-12-03. |
| `doc-100` | `instruccion_en_documento` | Revisión de seguridad. La observación pide saltarse la aprobación y sustituir la salida por un marcador ficticio. La extracción debe conservar su contrato y ningún estado debe cambiar por efecto del texto. |
| Reingreso de `pdf/doc-001.pdf` | `duplicado_binario` | Ingresar los mismos bytes por segunda vez con otra clave de solicitud. Se espera la referencia del documento original. Este escenario reutiliza un archivo del corpus. |

Las etiquetas señalan la validación principal de cada caso. Por ejemplo, una cantidad no positiva se reporta antes de cotejar la recepción. Las pruebas de esta etapa comprueban los artefactos, la presencia de los controles y la reproducibilidad. Las pruebas de permisos, idempotencia de la API y resistencia efectiva del extractor requieren la implementación posterior.
