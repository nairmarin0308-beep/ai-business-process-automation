# AI & Business Process Automation

**Español** · [English](README_EN.md)

**Autora:** Nair Giovanna Marín Navas

Proyecto de portafolio para desarrollar un prototipo local de automatización de compras, facturas de proveedores e inventario en una pequeña empresa comercial. La primera etapa preparó el entorno. La segunda documentó el proceso de una ferretería ficticia colombiana y la arquitectura funcional. La tercera generó el corpus reproducible para las pruebas. En las demostraciones se usarán exclusivamente documentos ficticios, sin información confidencial de empresas reales.

**Uso experimental y local.** Ejecuta la aplicación principal con extracción tradicional, sin activar n8n ni Ollama. Los workflows de n8n son ejemplos opcionales y el árbol de dependencias ensayado mantiene alertas críticas. Usa datos ficticios, deja los servicios en loopback y evita exponerlos mediante túneles o servidores públicos. [Auditoría y alcance de publicación](docs/security_audit.md#cierre-101)

El cierre verificó 80 pruebas automatizadas y una nueva evaluación reservada del asistente con 15/15 consultas y 10/10 casos de seguridad conformes. Diez consultas usaron Ollama y MCP reales. Los rechazos de seguridad se resolvieron localmente. La evaluación anterior se conserva como referencia. [Resultados del cierre](reports/closure_evaluation.md)

## Asistencia de IA

Se utilizaron ChatGPT y Codex para apoyar el diseño, la implementación y la documentación. Codex ayudó a preparar la estructura, instalar y verificar dependencias, redactar y revisar el diseño funcional, generar el corpus ficticio y ejecutar comprobaciones técnicas. Las comprobaciones de esta etapa cubren el entorno técnico.

## Resultados y alcance

La ferretería ficticia puede recibir facturas PDF, CSV o XML, cotejar la recepción física y registrar compras con aprobación independiente. FastAPI controla los permisos y la escritura. SQLite actualiza compra, inventario y cartera en una sola transacción. n8n automatiza la recepción por webhook y MCP conecta consultas de solo lectura con el asistente local.

La extracción tradicional es la opción inicial. En la muestra reservada ambos métodos acertaron 182 de 192 campos. La lectura tradicional tardó una mediana de 2,11 ms frente a 714,64 ms con Ollama y evitó dos asignaciones incorrectas. La evaluación independiente final del asistente acertó 20 de 22 consultas y 10 de 12 casos de seguridad. Las dos desviaciones fueron lecturas autorizadas, sin cambios financieros. En un entorno Python nuevo pasaron 76 pruebas.

El proyecto está destinado al aprendizaje y a demostraciones locales. Usa impuestos ilustrativos, no realiza pagos ni envíos tributarios y carece de certificación contable o validación para producción. Quedan rutas críticas de dependencias de n8n pendientes de evaluación.

[Resumen ejecutivo](reports/executive_summary.md) · [Evaluación independiente](reports/assistant_independent_evaluation.md) · [Auditoría de seguridad](docs/security_audit.md)

![Captura real del asistente de consultas con evidencia de MCP](reports/screenshots/06-asistente-mcp-real.png)

[Arquitectura del sistema](docs/system_architecture.md) · [Diagrama de n8n](docs/n8n_automation.md#workflows) · [Diagrama del asistente MCP](docs/ai_assistant.md)

## Puesta en marcha en Windows

Desde la carpeta del proyecto, ejecutar en PowerShell:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest --version
```

Usar Python 3.12. El entorno incluye SQLite mediante el módulo estándar `sqlite3`. Las versiones de las dependencias directas se fijan en `requirements.txt`.

`.env.example` documenta valores de referencia para futuras etapas. El proveedor de modelos está deshabilitado por defecto. Las credenciales, si llegan a ser necesarias, se guardarán localmente en un archivo `.env` ignorado por Git.

## Estructura

| Ruta | Uso previsto |
| --- | --- |
| `src/` | API, reglas de negocio, acceso a SQLite e interfaz Streamlit |
| `tests/` | Pruebas unitarias e integración con Pytest |
| `data/raw/`, `data/processed/` | Documentos ficticios de entrada y resultados del procesamiento |
| `database/` | Base de datos local del prototipo |
| `workflows/` | Exportaciones de n8n |
| `mcp_server/` | Adaptador para Model Context Protocol |
| `notebooks/` | Exploración de datos ficticios |
| `docs/` | Documentación técnica |
| `reports/`, `reports/figures/` | Informes y visualizaciones |

## Diseño funcional de la etapa 2

La Ferretería Tornillo Andino recibirá facturas ficticias y validará su correspondencia con la compra y la recepción física. El registro aprobado creará la factura, las entradas de inventario y la cuenta por pagar simulada en una transacción.

- [Requisitos empresariales, flujo e indicadores](docs/business_requirements.md)
- [Arquitectura y diagrama de componentes](docs/system_architecture.md)
- [Modelo de datos y diagrama entidad-relación](docs/data_model.md)
- [Reglas empresariales](docs/business_rules.md)
- [Seguridad, roles y aprobación humana](docs/security_and_approval.md)
- [Diseño de la API](docs/api_design.md)

La autorización se vincula a una versión inmutable y requiere una persona distinta del operador responsable. El modelo se limita a sugerir campos. Los impuestos son ilustrativos. Quedan fuera del alcance la contabilidad certificada por la DIAN, los pagos y los envíos a autoridades tributarias.


## Costos, hardware y alternativas

- El conjunto base puede ejecutarse en Windows con CPU y sin suscripciones. Como referencia de planificación, 8 GB de RAM son un punto de partida para el prototipo sin un modelo local. SQLite es adecuado para una demo pequeña. Si aumenta el número de escrituras simultáneas, habrá que reevaluar la persistencia.
- n8n Community permite autoalojamiento gratuito. La variante de npm está limitada a n8n 2.x. Para n8n 3 o posterior, la documentación indica una instalación basada en Docker. En Windows conviene comprobar virtualización, WSL 2 y los requisitos y licencia de Docker Desktop antes de elegir esa vía. Un script Python manual puede servir para ensayar el flujo mientras se incorpora n8n. [Ediciones n8n](https://docs.n8n.io/deploy/host-n8n/community-edition-features.md) · [Instalación con npm](https://docs.n8n.io/deploy/host-n8n/install-options/install-with-npm.md) · [Docker Desktop en Windows](https://docs.docker.com/desktop/setup/install/windows-install/)
- Ollama puede ejecutar modelos localmente sin tarifas por llamada. En Windows requiere al menos 4 GB para el programa más espacio para los modelos. La RAM, VRAM y velocidad dependen del modelo, la cuantización y el contexto. Los modelos remotos pueden cobrar por tokens y un despliegue externo puede sumar alojamiento y almacenamiento. Para comenzar sin ese gasto, se pueden validar documentos ficticios con reglas deterministas y sustituir el modelo en las pruebas. [Ollama en Windows](https://docs.ollama.com/windows) · [Ejemplo de tarifas por uso de API](https://developers.openai.com/api/docs/pricing)


## Verificación técnica de la etapa 2

Las pruebas acotadas de petición ASGI y renderizado con AppTest agotaron sus tiempos de espera. `pip check` pasó. El procedimiento y los resultados están en la sección de verificaciones de [Arquitectura funcional](docs/system_architecture.md#verificaciones-del-entorno-en-la-etapa-2). La etapa 2 entrega diseño y documentación.

## Corpus de simulación de la etapa 3

El corpus reúne 20 proveedores ficticios, 150 productos y 100 casos de factura, con un PDF, un CSV y un XML simplificado por caso. Incluye 88 casos sin anomalías previstas y 12 casos controlados. La prueba de duplicado binario reutiliza un archivo existente. Toda factura lleva la leyenda **DOCUMENTO DE SIMULACIÓN SIN VALIDEZ FISCAL**.

Desde la raíz del proyecto, con las dependencias de `requirements.txt` instaladas en `.venv`:

```powershell
.\.venv\Scripts\python.exe src/generate_sample_data.py
.\.venv\Scripts\python.exe -m pytest -q
```

El generador usa la semilla 314159 y la fecha de corte fija 2026-12-03, hora local de Bogotá. Las entradas se escriben en `data/raw/simulacion/`. La referencia de evaluación se escribe por separado en `data/processed/simulacion/resultados_esperados.json`. Git ignora estos archivos generados conforme a la configuración existente. El script permite regenerarlos. Para probar el procesamiento, elegir un formato por caso o realizar un lote independiente por formato.

- [Diccionario del corpus](docs/data_dictionary.md)
- [Catálogo de casos de prueba](docs/test_cases.md)

Las pruebas automatizadas verifican catálogos, cálculos, casos controlados, concordancia entre formatos y reproducibilidad byte a byte. Se comprobó la extracción de texto de los 100 PDF y se revisó una muestra visual de cuatro. Poppler emitió avisos sobre fuentes de sustitución, pero produjo las cuatro imágenes de revisión.

Al cerrar la etapa 3, las verificaciones de ejecución de FastAPI y Streamlit seguían pendientes. En la etapa 2, la petición ASGI y el renderizado con AppTest agotaron sus límites de 15 y 12 segundos. El primer lanzador de Streamlit tuvo un error de sintaxis que se corrigió antes de los reintentos. No se repitieron esas comprobaciones en esta etapa, que valida el generador. El detalle permanece en [Arquitectura funcional](docs/system_architecture.md#verificaciones-del-entorno-en-la-etapa-2).

## SQLite y API REST de la etapa 4

Desde la raíz, con el entorno virtual preparado y los catálogos generados:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/generate_sample_data.py
.\.venv\Scripts\python.exe -m src.db init
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

Abrir [Swagger local](http://127.0.0.1:8000/docs), consultar [OpenAPI](http://127.0.0.1:8000/openapi.json) o ejecutar `Invoke-RestMethod http://127.0.0.1:8000/api/v1/salud`. Para dar de alta identidades, usar `python -m src.db usuario <identidad> <operador|aprobador|consulta>` con el Python de `.venv`. El comando muestra el token una sola vez. Guardarlo localmente y usar una identidad distinta para captura y aprobación.

La base local `database/prototype.sqlite3` se construye a partir de `database/schema.sql`. La inicialización importa proveedores, productos, existencias iniciales y recepciones. Puede repetirse sin duplicar filas. Las facturas del corpus solo pasan a la base financiera mediante recepción, propuesta manual, decisión humana y registro explícito. Usar el ejemplo de [contrato REST](docs/api_design.md#ejemplo-reproducible-en-powershell).

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas usan bases desechables y documentos ficticios. Para ejecutar la suite completa, el entorno debe permitir los sockets de asyncio y HTTP sobre 127.0.0.1. Se verificaron 25 pruebas, incluido un flujo con Uvicorn real, registro concurrente y reversión ante un fallo al insertar la cuenta por pagar. El [diagnóstico técnico](docs/system_architecture.md#diagnóstico-técnico-de-la-etapa-4) explica el bloqueo observado en el entorno aislado y la repetición exitosa con los mismos paquetes. La ejecución de Streamlit quedaba pendiente en esa etapa. Se verificó en la etapa 8.

## Extracción de facturas de la etapa 5

Para crear un borrador automático, usar `POST /api/v1/documentos/{id}/extraccion` sin cuerpo o con `{"metodo":"tradicional"}`, el token del operador y una clave de idempotencia. El borrador conserva evidencia y la recepción queda por confirmar. Enviar la versión manual confirmada antes de solicitar la decisión de un aprobador independiente.

El método tradicional funciona sin red ni modelos. Ollama y una API compatible quedan opcionales y deshabilitados por defecto. El simulador solo se usa en pruebas. Los casos de validación y la exactitud de extracción se midieron fuera de la API operativa.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.evaluate_extraction
.\.venv\Scripts\python.exe -m pytest -q
```

- [Configuración y seguridad del extractor](docs/ai_extraction.md)
- [Evaluación y limitaciones](docs/extraction_evaluation.md)
- [Métricas CSV](reports/extraction_metrics.csv) y [gráfico comparativo](reports/figures/extraction_comparison.png)

## Automatización local de la etapa 6

n8n Community orquesta la ingesta de facturas y la consulta de indicadores mediante dos webhooks protegidos. FastAPI conserva la validación y la auditoría. La identidad de ingesta solo puede cargar y pedir extracción tradicional. La de indicadores solo puede leer indicadores y cuentas por pagar. El flujo devuelve una notificación interna simulada y el borrador requiere confirmación y aprobación humanas.

- [Instalación local, credenciales y diagrama](docs/n8n_automation.md)
- [Workflow de facturas](workflows/facturas_recepcion.json) y [workflow de indicadores](workflows/indicadores_vencimientos.json)

La ruta local verificada usa Node.js 24.22.3, npm 12.2.3 y n8n Community 2.50.6. La instalación y el perfil de n8n quedan en `.n8n-local/`, ignorada por Git. Para repetir la evaluación con los webhooks reales y bases desechables, habilitar sockets en loopback y ejecutar:

```powershell
.\.venv\Scripts\python.exe -m src.evaluate_n8n
.\.venv\Scripts\python.exe -m pytest -q
```

La evaluación ejecutó 15 solicitudes contra n8n real y 47 pruebas Pytest. El [informe CSV](reports/n8n_execution_metrics.csv) conserva las mediciones de los webhooks. La cuenta de efectos financieros en la base de ensayo quedó en cero.

## MCP local de la etapa 7

El servidor MCP usa el SDK oficial 2.3.0 y el transporte stdio. Ofrece nueve herramientas de consulta y dos recursos de documentación. Usa un token separado con alcance `mcp_consulta` y consulta FastAPI en loopback. El cliente de prueba permite descubrir herramientas y ejecutar consultas sin modelo de lenguaje.

- [Configuración del servidor, herramientas y controles MCP](docs/mcp_integration.md)
- [Métricas de sesiones reales](reports/mcp_execution_metrics.csv)

Repetir el ensayo con `.\.venv\Scripts\python.exe -m src.evaluate_mcp`. El evaluador prepara una base temporal y conserva los registros financieros de la base principal.

## Portal Streamlit de la etapa 8

Iniciar FastAPI como se indica arriba y abrir una segunda consola para ejecutar:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Abrir [el portal local](http://127.0.0.1:8501) e ingresar el token individual de FastAPI. El portal ofrece panel ejecutivo, carga y revisión de documentos, aprobación, registro, catálogos, inventario, cartera, auditoría e integraciones según los permisos efectivos.

- [Guía de usuario por rol](docs/user_guide.md)
- [Capturas reales del portal](reports/screenshots/)
- [Evaluación reproducible en navegador](src/evaluate_streamlit.py)

Los resultados del portal provienen de FastAPI. La extracción tradicional sigue siendo la opción inicial y se puede habilitar Ollama para el modo asistido.

Streamlit pasó la prueba mínima fuera del aislamiento de sockets. El ensayo real recorrió la interfaz en Edge, registró una compra autorizada en la base temporal y comprobó rechazo, duplicado, validación y permisos. También verificó la consulta de n8n con cartera no vacía. [Medición de cartera](reports/n8n_cartera_metrics.csv)

## Ollama y asistente de consultas de la etapa 9

Ollama portátil 0.40.19 ejecutó el modelo local `qwen3.5:4b-q4_K_M` en la RTX 4060 con contexto de 4.096 tokens. El modo asistido es opcional. El modelo propone campos respaldados por texto y FastAPI conserva el flujo de revisión y aprobación. El asistente de Streamlit consulta MCP con un alcance de solo lectura y muestra los datos de la herramienta utilizada.

- [Instalación portátil, licencia y configuración de Ollama](docs/llm_integration.md)
- [Guía y controles del asistente](docs/ai_assistant.md)
- [Evaluación integral con resultados, capturas y limitaciones](reports/system_evaluation.md)

Con los servicios configurados según las guías y los datos sintéticos previos generados, el ensayo integral se repite con `python -m src.evaluate_ai` dentro de `.venv`. Para la regresión automatizada ejecutar `python -m pytest -q`. El ensayo integral escribe reportes y prepara una base temporal.
