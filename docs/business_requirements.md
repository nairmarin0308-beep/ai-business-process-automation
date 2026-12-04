# Requisitos empresariales

## Contexto y objetivos

La Ferretería Tornillo Andino, negocio ficticio colombiano de una sola sede, recibe facturas de proveedores y transcribe sus líneas para actualizar existencias y controlar cuentas por pagar. La captura repetida consume tiempo, facilita duplicados y dificulta saber quién validó un importe o cuándo vence una deuda.

El prototipo mostrará cómo recibir facturas ficticias, extraer y validar los campos, revisar excepciones, aprobar el registro de una compra y consultar sus efectos en inventario y cuentas por pagar. El operador confirmará la recepción física y la referencia de compra antes de solicitar aprobación. Para esta demo la compra se representa con la factura y esa referencia, sin módulo separado de órdenes, entregas parciales ni devoluciones. El alcance es una sede, COP, productos por unidad entera y compras a crédito simuladas. Quedan fuera pagos, conciliación bancaria, contabilidad certificada, envío a autoridades, notas crédito y ajustes de facturas registradas.

## Flujo empresarial

```mermaid
flowchart TD
  A[Recibido: guardar documento y huella] --> B[Extraído: capturar campos y evidencia]
  B --> C[Pendiente de revisión: validar y crear propuesta versionada]
  C --> D{¿Hay bloqueos?}
  D -->|Sí| E[Operador corrige y crea otra versión]
  D -->|Sí, decisión de cierre| G[Rechazado: registrar motivo]
  E --> C
  D -->|No| F{Decisión humana}
  F -->|Rechazar| G
  F -->|Aprobar| H[Aprobado: guardar decisión vinculada a versión]
  H --> I{Registrar en una transacción}
  I -->|Éxito| J[Registrado: factura, inventario y cuenta por pagar]
  A -. Fallo técnico .-> K[Error]
  B -. Fallo técnico .-> K
  I -->|Fallo técnico| K
  K --> L[Reintentar desde el último estado confirmado]
  L --> B
  L --> C
  L --> I
```

| Estado | Condición y siguiente paso |
| --- | --- |
| `recibido` | Archivo aceptado, con identificador y hash. La extracción inicia desde aquí. |
| `extraído` | Captura estructurada guardada con su evidencia. Pasa a revisión al guardar la propuesta y validaciones. |
| `pendiente de revisión` | Propuesta vigente, incluso si contiene bloqueos. El operador puede corregirla. Solo una versión válida puede aprobarse. |
| `aprobado` | La decisión humana ya está guardada. El aprobador puede ordenar el registro de esa versión. |
| `rechazado` | Estado final del documento en el piloto. La decisión incluye motivo. |
| `registrado` | Estado final tras confirmar la transacción. Los cambios quedan visibles para consulta. |
| `error` | Fallo técnico recuperable con fase, código y último estado confirmado. El reintento retoma esa fase. Una inconsistencia de negocio permanece en revisión o, si surgió después de aprobar, devuelve el documento a revisión invalidando la autorización vigente. |

Un hash idéntico devuelve la referencia existente sin repetir la captura. Un duplicado de negocio detectado al validar se muestra como bloqueo. Un fallo de admisión anterior a guardar el documento se devuelve como error de API sin crear un estado.

## Indicadores

| Indicador | Cálculo y fuente |
| --- | --- |
| Tiempo de procesamiento | Mediana de minutos entre recibido y registrado, para los documentos registrados en el período. Usar eventos de auditoría. |
| Exactitud de extracción | Campos extraídos inicialmente que coinciden con los campos verificables de una referencia revisada, divididos por el total de campos verificables de la muestra. Comparar valores normalizados, incluyendo líneas. Un campo esperado ausente cuenta como fallo. |
| Errores detectados | Documentos con al menos un bloqueo empresarial o fallo técnico durante el período. Mostrar ambas categorías por separado y contar cada documento una vez por categoría. |
| Duplicados | Intentos de ingreso por hash repetido y conflictos por clave empresarial, desglosados por tipo. Un reintento con la misma clave de idempotencia no incrementa el indicador. |
| Documentos pendientes | Documentos en recibido, extraído, pendiente de revisión o aprobado al corte. Mostrar errores recuperables aparte. |
| Vencimientos | Cuentas abiertas vencidas si su fecha es anterior a hoy y próximas si vence entre hoy y siete días inclusive. Mostrar cantidad y total COP por grupo con fecha local de Bogotá. |

La auditoría aporta eventos y marcas de tiempo UTC. Los períodos de informes se interpretan en hora de Bogotá y una métrica sin denominador se presenta como no disponible.
