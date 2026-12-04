# Guía de usuario de Tornillo Andino

Portal local de compras, inventario y cuentas por pagar para una ferretería ficticia. Usa únicamente datos de simulación. Los importes se muestran en COP, mientras que FastAPI y SQLite conservan centavos enteros.

## Iniciar los servicios

Ejecutar estos comandos desde la raíz del proyecto en PowerShell. Las herramientas usan el Python de `.venv`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/generate_sample_data.py
.\.venv\Scripts\python.exe -m src.db init
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

En otra terminal, crear cada identidad una sola vez y guardar su token en el entorno local o en un gestor de secretos. El CLI muestra el token al crearlo. El rol se asigna en FastAPI.

```powershell
.\.venv\Scripts\python.exe -m src.db usuario operador-demo operador
.\.venv\Scripts\python.exe -m src.db usuario aprobador-demo aprobador
.\.venv\Scripts\python.exe -m src.db usuario consulta-demo consulta
```

Para abrir la interfaz, usar:

```powershell
$env:UI_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Abrir [Streamlit local](http://127.0.0.1:8501) e ingresar el token individual. El contrato REST está disponible en [Swagger local](http://127.0.0.1:8000/docs).

- **n8n.** Iniciar el perfil local según la [guía de automatización](n8n_automation.md). Para verificarlo desde el panel, definir `UI_N8N_HEALTH_URL=http://127.0.0.1:5678/healthz/readiness` antes de iniciar Streamlit. La comprobación usa la ruta de preparación. Los workflows se configuran y publican por separado.
- **MCP.** Crear la identidad con `python -m src.db servicio mcp-lectura mcp_consulta`, usando el Python de `.venv`. Inyectar `MCP_API_TOKEN` en el entorno de Streamlit para autorizar únicamente la comprobación. Un cliente compatible también puede iniciar el proceso `python -m mcp_server.server` por stdio, según la [guía MCP](mcp_integration.md). La pantalla comprueba una sesión real y una consulta de indicadores.

Todos los servicios HTTP se enlazan a loopback. La sesión de Streamlit mantiene el token solo en memoria del servidor. Cerrar sesión elimina ese estado. La navegación refleja el rol informado por FastAPI, que vuelve a comprobar cada solicitud protegida. Las claves de idempotencia se determinan por acción, versión y contenido. El registro mantiene además sus restricciones únicas y su transacción en SQLite.

## Operador

1. Abre **Cargar factura** y selecciona un PDF, CSV o XML ficticio de hasta 2 MiB. Pulsa **Cargar documento**. Si el archivo ya existe, el portal puede abrir su documento original.
2. En **Documentos y revisión**, usa **Extraer con Python**. El portal muestra hallazgos y valores extraídos. Abre **Evidencia de origen** para consultar la página y línea, fila y columna, o ubicación XML. Si la lectura falla, queda habilitada la captura manual.
3. Abre **Editar datos de la factura**. Revisa la cabecera y la tabla editable. Completa fechas en formato AAAA-MM-DD e importes con punto decimal. Coteja la recepción física y deja una referencia en **Evidencia de revisión**.
4. Confirma el cotejo físico y guarda una nueva versión. FastAPI vuelve a validar cantidades, precios, impuestos, totales y duplicados. El operador puede asumir mediante esta revisión los documentos adquiridos por el servicio de ingesta.

## Aprobador

1. En **Documentos y revisión**, filtra la cola o escribe el ID para abrir un documento. Revisa la versión vigente, los hallazgos, los datos y el historial de evidencias.
2. Selecciona **Aprobar** o **Rechazar**. Una versión con bloqueos admite rechazo. Escribe el motivo del rechazo y confirma la decisión sobre la versión exacta.
3. En una propuesta aprobada, confirma por separado sus efectos y pulsa **Registrar compra**. FastAPI registra de forma transaccional la factura, las entradas de inventario y la cuenta por pagar simulada.
4. Abre **Auditoría** e introduce el ID. La tabla muestra los eventos y sus identificadores de solicitud.

## Usuario de consulta

- **Panel ejecutivo.** Muestra cola actual, duplicados, vencimientos y calidad del proceso. El selector de período filtra los eventos. El saldo y las colas muestran el estado actual.
- **Inventario.** Filtra por SKU o activa el umbral inclusivo de existencias bajas. La pestaña Movimientos muestra entradas vinculadas a facturas registradas y admite un rango de fechas.
- **Cuentas por pagar.** Filtra cuentas vencidas, próximas en siete días o por fechas. El importe mostrado sobre la tabla corresponde a la página de resultados.
- **Integraciones.** Distingue configuración pendiente de un servicio comprobado. Usa **Comprobar servicios** para actualizar el resultado.

## Verificación y límites

La prueba mínima AppTest se interrumpió a los 6,5 segundos dentro del aislamiento después del aviso `missing ScriptRunContext`. La misma prueba pasó fuera del aislamiento que restringe sockets. AppTest comprueba widgets en memoria. La evaluación del portal también inicia Streamlit realmente y usa Edge local con Playwright para comprobar interacción y generar capturas.

```powershell
.\.venv\Scripts\python.exe -m src.evaluate_streamlit
.\.venv\Scripts\python.exe -m pytest -q
```

El evaluador usa n8n y Playwright locales de la etapa anterior y Edge de Windows. Se puede indicar otro ejecutable local de Edge con `STAGE8_EDGE` y una instalación local de Playwright con `STAGE8_PLAYWRIGHT`. Crea bases temporales y usa puertos de loopback. La cartera ficticia se prepara con vencimientos relativos al día de la ejecución y las compras de ese ensayo se registran con identidades de prueba separadas. Las capturas se escriben en `reports/screenshots/`.

La interfaz usa extracción tradicional. Los escaneos sin texto y el uso efectivo de un proveedor de lenguaje real siguen pendientes. La comprobación de n8n en la interfaz solo verifica disponibilidad. La consulta de cartera mediante un webhook se ejecuta por separado durante el ensayo. El portal opera cuentas abiertas ficticias y conserva fuera de alcance pagos y envíos tributarios.

## Resultado de la verificación

El recorrido automatizado en Edge 158 y Playwright 1.65.2 comprobó el acceso, el flujo PDF de carga a registro, el rechazo de un XML incompleto y la extracción CSV, incluido un formato no interpretable. También comprobó el reingreso binario, las confirmaciones, una recarga sin un segundo registro, catálogos, existencias bajas, movimientos, vencimientos, auditoría y el estado de FastAPI, n8n y MCP. En la base temporal quedaron cuatro compras aprobadas, 19 movimientos y cuatro cuentas por pagar, incluidas las tres compras iniciales del escenario.

La regresión comprobó 59 pruebas Pytest. El webhook de n8n devolvió una cuenta vencida, una próxima y excluyó la cuenta posterior al horizonte. Los totales de ambas categorías se cotejaron con los importes esperados. [Medición de cartera n8n](../reports/n8n_cartera_metrics.csv)

Las etiquetas y mensajes de la aplicación están en español. Los componentes nativos de Streamlit pueden mostrar etiquetas del framework en inglés, como el texto predeterminado de carga. Las capturas corresponden a escritorio y a una cartera de prueba temporal.

AppTest complementa el ensayo en navegador con comprobaciones de widgets. [Documentación oficial de AppTest](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest)
