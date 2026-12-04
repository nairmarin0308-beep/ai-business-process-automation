# Seguridad y aprobación humana

## Roles

| Rol | Acciones autorizadas |
| --- | --- |
| Operador | Cargar, solicitar extracción y reintentos de esa fase, corregir borradores, confirmar recepción y consultar documentos e informes. |
| Aprobador | Revisar la evidencia, aprobar o rechazar una versión preparada por otra persona y solicitar el registro de la versión aprobada. También puede consultar. |
| Usuario de consulta | Leer inventario, vencimientos e indicadores. |
| Identidades técnicas | n8n puede solicitar extracción si se habilita. MCP solo consulta vistas limitadas. El extractor carece de identidad de escritura y de permiso de decisión. |

Las identidades serán individuales y la API derivará el rol de su autenticación. Ante una identidad ausente, inactiva o sin permiso, la API denegará la operación. La pantalla separará la aprobación del registro, mostrará el documento y la versión exacta y exigirá confirmación explícita. La revisión humana incluye evidencia, diferencias y advertencias. Las acciones financieras quedan fuera de las interfaces técnicas.

## Registro, reintentos y auditoría

1. Exigir una clave de idempotencia en cada escritura. Asociarla con el actor, la operación, el recurso y el contenido canónico de la solicitud. Una repetición equivalente devuelve la respuesta confirmada. Reutilizar la clave para otro contenido devuelve conflicto. Autenticar y autorizar antes de devolver una respuesta guardada.
2. Para registrar, iniciar una transacción de escritura corta con `BEGIN IMMEDIATE`. Verificar estado aprobado o error de registro recuperable, decisión vigente, identidad, huella, validaciones y duplicados. Usar las restricciones únicas como última barrera.
3. Escribir factura, detalles, inventario, cuenta por pagar, auditoría y resultado idempotente en la misma transacción. Cualquier fallo revierte la operación. Tras revertir, intentar anotar el error en una transacción independiente que respete el estado vigente. Si SQLite no está disponible, devolver error temporal y conservar un registro técnico local sin datos sensibles.
4. Un reintento después de confirmar recupera los identificadores originales, incluso con otra clave si es el mismo registro aprobado y el actor tiene permiso. Los conflictos empresariales devuelven a revisión y requieren una nueva versión y decisión. Registrar eventos de recepción, extracción, corrección, decisión, rechazo de duplicados, registro y error.

La extracción usa una actualización condicional de estado al guardar resultados. Si dos intentos procesan el mismo contenido, solo se acepta la transición que todavía corresponde al estado de partida. Los archivos se escriben con nombre interno y se verifican por hash antes de leerlos. Si falla la persistencia de la referencia, retirar el archivo huérfano sin afectar un documento previo.

## Documentos como entrada no confiable

- Permitir formatos previstos y límites de tamaño, páginas y texto extraído. Verificar tipo real y nombre seguro. Procesar con recursos acotados y sin ejecutar scripts, macros, adjuntos ni enlaces.
- Enviar al extractor texto delimitado como datos. La salida se limita a un esquema de campos, valores y referencias a la evidencia. Validar tipos y límites, descartar salidas fuera del contrato y marcar contenido sospechoso para revisión.
- El extractor opera sin herramientas, acceso al sistema de archivos, credenciales de la API ni conexión directa con SQLite. Los valores extraídos tampoco se usan para construir destinos, comandos, llamadas a herramientas ni SQL dinámico. Usar consultas parametrizadas y mostrar contenido como texto.
- Validar todos los valores en Python aunque el documento parezca legítimo. Solo la API autenticada puede registrar una decisión humana. El piloto usa documentos ficticios y mantiene desactivados proveedores remotos por defecto.
