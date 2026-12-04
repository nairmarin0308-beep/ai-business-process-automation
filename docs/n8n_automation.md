# Automatización local con n8n

**Integración opcional de uso experimental.** FastAPI, SQLite y Streamlit funcionan sin n8n. Las dependencias de la instalación ensayada mantienen avisos críticos. Usa datos ficticios y una instancia local restringida. [Alcance y riesgos residuales](security_audit.md#cierre-101)

## Instalación y diagnóstico

Se preparó la edición Community mediante una instalación local por npm dentro de `.n8n-local/`. El equipo reportó Windows 26H2 compilación 26300, Node.js 24.22.3, 15,16 GiB de RAM total, unos 4,96 GiB disponibles y 340,93 GiB libres al medir. npm, Docker y n8n no estaban disponibles en el PATH inicial. El registro npm ofreció npm 12.2.3 y n8n 2.50.6, compatibles con el Node.js detectado. El paquete de n8n 2.x queda en mantenimiento de seguridad. npm informó advertencias de dependencias transitivas y bloqueó scripts de instalación por defecto. Solo se habilitó el script necesario para el binario de SQLite.

La instalación oficial por npm está disponible para la rama 2.x. Para adoptar n8n 3.x, la vía oficial usa Docker. En Windows, la opción Docker Desktop exige comprobar WSL 2, virtualización, memoria y condiciones de licencia. `wsl.exe --status` devolvió el código 50 e indicó que WSL no está instalado. Docker Desktop, cambios de virtualización e instalaciones globales requieren autorización previa. La etapa usa la vía local de npm. [Instalación oficial por npm](https://docs.n8n.io/deploy/host-n8n/install-options/install-with-npm.md) · [Edición Community](https://docs.n8n.io/deploy/host-n8n/community-edition-features.md) · [Docker en Windows](https://docs.docker.com/desktop/setup/install/windows-install/) · [Versión de n8n](https://github.com/n8n-io/n8n/releases/tag/n8n%402.50.6)

### Reproducir la instalación local

Ejecutar desde la raíz en PowerShell. Si ya se dispone de la carpeta local utilizada en esta etapa, basta con verificar las dos versiones. Si se instala más adelante, revisar las versiones estables y sus motores en el registro antes de cambiar los pines de este ensayo.

```powershell
$local = Join-Path (Get-Location).Path '.n8n-local'
New-Item -ItemType Directory -Force $local | Out-Null
$npm = Invoke-RestMethod 'https://registry.npmjs.org/npm/12.2.3'
Invoke-WebRequest $npm.dist.tarball -OutFile "$local/npm.tgz"
$hash = [Convert]::ToBase64String([System.Security.Cryptography.SHA512]::HashData([IO.File]::ReadAllBytes("$local/npm.tgz")))
if ("sha512-$hash" -ne $npm.dist.integrity) { throw 'Integridad de npm incorrecta' }
tar.exe -xzf "$local/npm.tgz" -C $local
node "$local/package/bin/npm-cli.js" install --prefix "$local" --cache "$local/cache" --no-audit --no-fund --save-exact n8n@2.50.6
node "$local/package/bin/npm-cli.js" install-scripts approve sqlite3 --prefix "$local" --cache "$local/cache"
node "$local/package/bin/npm-cli.js" rebuild sqlite3 --prefix "$local" --cache "$local/cache"
node "$local/package/bin/npm-cli.js" --version
node "$local/node_modules/n8n/bin/n8n" --version
```

### Configurar un entorno de demostración

1. Generar los datos ficticios de la etapa 3 si hacen falta. Ejecutar `python -m src.db init` con el Python de `.venv` para crear la tabla de alcances en bases existentes. Arrancar Uvicorn en `127.0.0.1:8000` como indica el README.
2. Crear dos credenciales FastAPI con `python -m src.db servicio n8n-ingesta ingesta` y `python -m src.db servicio n8n-indicadores indicadores`. Guardar los tokens en el almacén de credenciales de n8n como Header Auth con nombre de encabezado `Authorization` y valor `Bearer <token>`.
3. Crear dos credenciales Header Auth distintas para los webhooks. Usar el encabezado `X-Simulacion-Key` y una clave aleatoria diferente por workflow. Guardarlas en n8n. Los exports solo llevan referencias a credenciales.
4. Iniciar n8n en loopback con un perfil bajo `.n8n-local`. Crear el propietario local e importar los dos JSON desde el editor. Asignar las credenciales correctas en cada Webhook y HTTP Request. Los nodos Preparar carga y Configurar consulta guardan la URL administrativa de FastAPI. El cliente del webhook no elige el destino.
5. En el editor usar la URL de prueba mientras escucha. Publicar los workflows para activar las rutas `/webhook/` permanentes. [Webhooks de prueba y producción](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/)

```powershell
$env:N8N_USER_FOLDER = (Resolve-Path .n8n-local).Path
$env:N8N_LISTEN_ADDRESS = '127.0.0.1'
$env:N8N_HOST = '127.0.0.1'
$env:N8N_PORT = '5678'
$env:N8N_SECURE_COOKIE = 'false'
$env:N8N_DIAGNOSTICS_ENABLED = 'false'
$env:N8N_VERSION_NOTIFICATIONS_ENABLED = 'false'
$env:N8N_TEMPLATES_ENABLED = 'false'
$env:N8N_PERSONALIZATION_ENABLED = 'false'
$env:N8N_EXPRESSION_ENGINE = 'quickjs'
$env:N8N_BLOCK_ENV_ACCESS_IN_NODE = 'true'
$env:N8N_UNVERIFIED_PACKAGES_ENABLED = 'false'
$env:N8N_COMMUNITY_PACKAGES_ENABLED = 'false'
$env:N8N_PUBLIC_API_DISABLED = 'true'
$env:NODES_INCLUDE = '["n8n-nodes-base.webhook","n8n-nodes-base.code","n8n-nodes-base.httpRequest","n8n-nodes-base.if","n8n-nodes-base.respondToWebhook"]'
$env:N8N_RUNNERS_TASK_TIMEOUT = '60'
$env:N8N_RUNNERS_BROKER_LISTEN_ADDRESS = '127.0.0.1'
$env:N8N_SSRF_PROTECTION_ENABLED = 'true'
$env:N8N_SSRF_ALLOWED_IP_RANGES = '127.0.0.1/32'
$env:N8N_PAYLOAD_SIZE_MAX = '3'
$env:N8N_FORMDATA_FILE_SIZE_MAX = '2'
node .n8n-local/node_modules/n8n/bin/n8n start
```

La configuración HTTP sin cookie segura corresponde a la demostración local. Mantener el editor, los webhooks y FastAPI ligados a loopback y sin túneles ni reenvíos de puertos. Limitar el acceso de edición en n8n a administradores locales. Los perfiles, dependencias y credenciales almacenadas quedan bajo la carpeta local ignorada por Git. Conservar la clave de cifrado del perfil de n8n de forma privada.

## Workflows

```mermaid
flowchart LR
  A[Webhook POST protegido] --> B[Validar archivo y clave]
  B --> C[FastAPI recibe o recupera por hash]
  C --> D{Estado del documento}
  D -->|Recibido o error recuperable| E[Extracción tradicional y validaciones]
  D -->|Ya procesado| F[Responder duplicado]
  C -->|Fallo temporal| T[Un reintento de la fase]
  E -->|Fallo temporal| T
  E --> G[Clasificar hallazgos]
  G --> H[Notificación interna simulada]
  H --> I[Responder para revisión humana]
  J[Webhook GET protegido] --> K[Leer indicadores]
  K --> L[Leer cuentas hasta siete días]
  L --> M[Responder resumen y listado]
```

| Nodos | Función |
| --- | --- |
| Webhook | Acepta POST multipart en `simulacion-facturas` o GET en `simulacion-indicadores`. Exige Header Auth antes de la ejecución. |
| Code de preparación | En ingesta, valida un archivo en el campo `archivo` y una clave ASCII de hasta 80 caracteres. En consulta, fija la fecha de Bogotá, el horizonte de siete días y un límite de 50 filas. |
| HTTP Request | Llama a la API local con la credencial asignada. En ingesta llama a recepción y extracción tradicional. En consulta llama a indicadores y cuentas por pagar. |
| Code de clasificación e IF | Separa éxito, duplicado binario o empresarial, campos faltantes, inconsistencias, revisión de seguridad y fallos técnicos. Los fallos de conexión, 408, 429 y 5xx tienen un reintento por fase. Los POST usan la misma clave y un máximo de 6,5 s por intento. Los GET tienen un máximo de 5 s por intento. El flujo completo limita la ejecución a 70 s. |
| Code de notificación y resumen | Añade un evento local al resultado del webhook o compone el resumen de consulta. El listado contiene una primera página e incluye vencidas y próximas hasta el corte. |
| Respond to Webhook | Devuelve JSON. Los borradores pendientes responden 202. Los duplicados binarios ya procesados responden 200. Los conflictos de clave responden 409 y los fallos agotados de conectividad responden 503. |

El token de ingesta puede cargar y solicitar extracción tradicional sobre sus propios documentos. El token de indicadores solo consulta indicadores y cuentas por pagar. Python implementa los alcances a partir de la identidad autenticada. Un operador humano puede asumir un documento de ingesta al crear una versión manual válida para el estado y la versión vigentes. La reasignación queda auditada. La aprobación sigue reservada a otra persona y el registro sigue protegido por la misma transacción.

La API conserva una clave diferente por fase, derivada de la clave del cliente. Si se interrumpe después de la carga, se puede repetir con el mismo archivo y clave. Un duplicado por hash que aún está recibido puede retomar extracción si pertenece al servicio. La repetición puede devolver otra vez la misma notificación simulada en la respuesta. El evento no se envía por correo ni mensajería.

## Comprobaciones

Para probar el recorrido completo con n8n real y bases temporales, ejecutar `.\.venv\Scripts\python.exe -m src.evaluate_n8n`. El evaluador importa los workflows y credenciales desechables por CLI, los publica en una instancia temporal de loopback, arranca FastAPI en otro puerto y elimina las bases de prueba al terminar. No usa un modelo de lenguaje. El informe resultante se escribe en `reports/n8n_execution_metrics.csv` si todas las comprobaciones concluyen. Los tiempos corresponden a la respuesta de cada recorrido vía webhook y varían entre ejecuciones.

Además se puede ejecutar `.\.venv\Scripts\python.exe -m pytest -q` para comprobar contratos, permisos y regresiones. Las pruebas de sockets requieren un entorno que permita loopback. Los exports se distribuyen inactivos y la evaluación publica solo las copias temporales.

### Solicitudes manuales en localhost

Una vez publicados los workflows, usar las dos claves de webhook configuradas en n8n. Para reintentar la primera solicitud con el mismo documento, conservar el valor de la clave de idempotencia.

```powershell
$ingesta = Read-Host 'Clave local de ingesta' -MaskInput
$consulta = Read-Host 'Clave local de consultas' -MaskInput
$archivo = Get-Item data/raw/simulacion/pdf/doc-001.pdf
$clave = [guid]::NewGuid().ToString()
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:5678/webhook/simulacion-facturas' `
    -Headers @{ 'X-Simulacion-Key' = $ingesta; 'Idempotency-Key' = $clave } `
    -Form @{ archivo = $archivo }
Invoke-RestMethod -Uri 'http://127.0.0.1:5678/webhook/simulacion-indicadores' `
    -Headers @{ 'X-Simulacion-Key' = $consulta }
```

## Resultados medidos

El ensayo final ejecutó 15 solicitudes contra n8n Community 2.50.6 real. Las dos instancias escucharon en 127.0.0.1 y se cerraron al terminar. Se conservó un CSV con código HTTP, resultado, duración e intentos cuando corresponden. [Métricas de ejecución](../reports/n8n_execution_metrics.csv)

| Caso representativo | Resultado | Duración observada |
| --- | --- | ---: |
| FastAPI apagado | HTTP 503 tras dos intentos de recepción | 221,48 ms |
| Recuperación con la misma clave | HTTP 202 | 169,92 ms |
| Interrupción después de persistir la carga | HTTP 202 sobre el mismo documento | 129,13 ms |
| Factura válida | HTTP 202, pendiente de revisión | 124,74 ms |
| Reintento idempotente | HTTP 202 con el mismo ID de propuesta | 134,91 ms |
| Duplicado binario | HTTP 200 con el documento existente | 113,40 ms |
| Duplicado empresarial | HTTP 202 con hallazgo y revisión pendiente | 155,98 ms |
| Campos faltantes e impuesto inconsistente | HTTP 202 en ambos casos, con hallazgo específico | 156,68 y 161,48 ms |
| Consulta de indicadores y cuentas | HTTP 200 | 125,54 ms |

La consulta de cuentas se comprobó con una cartera vacía. La autenticación del webhook rechazó una clave inválida y la clave de ingesta no abrió la consulta. Las identidades de servicio recibieron 403 en decisión y registro. La base temporal terminó con ocho documentos, ocho versiones de propuesta y cero aprobaciones, facturas, detalles, movimientos o cuentas por pagar. Pytest aprobó 47 pruebas.

Dos ensayos de arranque devolvieron 404 hasta que los webhooks se publicaron. La primera comprobación usó el endpoint de salud demasiado pronto. La segunda esperó el endpoint de preparación, pero la publicación de los webhooks todavía estaba en cola. El evaluador ahora espera confirmación de ambas rutas antes de medir. n8n avisó que el ejecutor Python interno no estaba instalado y que el modo interno está en desuso. Los workflows ejecutaron JavaScript y llamaron al Python de FastAPI por HTTP. Esta instalación temporal se destina a la demostración local. La evaluación de un modelo real continúa pendiente.

La etapa final verificó ambos workflows con la configuración restringida. Las entradas críticas de dependencias requieren evaluación adicional. [Auditoría de seguridad](security_audit.md) · [Regresión de n8n](../reports/n8n_stage10_metrics.csv)
