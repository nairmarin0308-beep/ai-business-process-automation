# Arquitectura funcional

El prototipo se ejecutará en un equipo local. FastAPI será el punto de entrada y Python reunirá las reglas en funciones reutilizables. SQLite será la fuente de verdad. Los módulos de aplicación permanecerán en un único proyecto.

```mermaid
flowchart LR
  U[Operador, aprobador y consulta] --> S[Streamlit]
  S --> F[FastAPI]
  N[n8n opcional] -->|Solicita extracción y consulta| F
  M[MCP de solo lectura] -->|Consultas| F
  F --> P[Servicios Python y Pandas]
  P --> D[(SQLite)]
  P --> A[Archivos ficticios locales]
  P -->|Texto acotado| L[Adaptador de extracción]
  L -->|Campos candidatos| P
```

| Componente | Responsabilidad |
| --- | --- |
| Python | Normalizar y validar, calcular importes con Decimal, controlar estados, registrar en una transacción y emitir eventos. Pandas se usa para conciliaciones tabulares e indicadores. |
| SQLite | Persistir catálogos, documentos, propuestas, decisiones, auditoría y efectos registrados. Activar claves foráneas por conexión y acotar la espera por bloqueo. |
| FastAPI | Validar contratos, autenticar, comprobar permisos y llamar a servicios. Centralizar los accesos desde las interfaces. |
| Streamlit | Carga, revisión lado a lado, decisión humana y consultas de inventario y vencimientos. |
| n8n | Orquestación futura y opcional de la extracción con una identidad técnica. El operador también puede solicitarla desde Streamlit. |
| MCP | Adaptador futuro para consultas limitadas y de solo lectura, reutilizando permisos y filtros de la API. |
| Modelo de lenguaje | Extracción opcional de candidatos con evidencia. El modo manual o determinista conserva el mismo contrato de salida. |
| Pytest | Probar reglas, estados y transacciones con bases temporales o en memoria. Usar sustitutos del extractor en pruebas. |

La extracción y el análisis de archivos se ejecutarán fuera de la transacción de registro. Los archivos se guardarán bajo identificadores internos fuera de rutas públicas. SQLite guardará referencias y huellas. Las lecturas de inventario calcularán existencias sumando movimientos. La demo parte de cero y solo registra entradas aprobadas.

## Verificaciones del entorno en la etapa 2

Comprobaciones del 3 de diciembre de 2026, en Windows con Python 3.12.10 y el entorno virtual del proyecto. `pip check` no encontró dependencias rotas. Las comprobaciones usaron código efímero sin datos empresariales.

| Comprobación | Resultado |
| --- | --- |
| FastAPI 0.165.1 con HTTPX 0.29.0 | Se intentó una petición ASGI en memoria a una ruta mínima. Se agotó el límite externo de 15 s y el segundo intento, con `SelectorEventLoop`, se agotó a los 12 s. No se obtuvo respuesta HTTP ni traza de excepción. La generación de OpenAPI había pasado en la etapa 1. |
| Streamlit 1.68.0 con AppTest | El primer lanzador falló con `SyntaxError: unterminated string literal` por el escape de un salto de línea en el código de prueba. Corregido el lanzador, AppTest inició y emitió `missing ScriptRunContext`. Los ensayos se cortaron a los 15 s y 12 s sin que finalizara el renderizado, pese al límite interno de 5 s y 3 s, respectivamente. |

Los límites externos terminaron los subprocesos que seguían activos. La causa de los bloqueos queda sin confirmar. La petición ASGI y el renderizado siguen pendientes de validación funcional en este entorno.

## Implementación de la etapa 4

FastAPI concentra los contratos Pydantic y la autenticación Bearer. Las identidades individuales se dan de alta con un comando local. Las solicitudes se autorizan a partir del rol guardado en SQLite. El servicio de compras opera con una conexión por solicitud y transacciones explícitas. Utiliza importes en centavos COP y tasas en puntos básicos. El operador responsable entrega la captura manual. El estado extraído queda en la auditoría y la captura pasa a revisión dentro de la misma transacción.

El archivo se guarda como BLOB interno, limitado a 2 MiB, para confirmar recepción, huella y auditoría en una sola transacción. La API comprueba la clase de archivo mediante su extensión y firma o encabezado básico. No analiza páginas, anexos ni instrucciones incrustadas. La admisión no equivale a validar toda la estructura del archivo. El modelo de IA, Streamlit, n8n y MCP permanecen como componentes del diseño.

SQLite usa 13 tablas STRICT, claves foráneas por conexión, datos de catálogo importados y renglones de recepción ficticia para la conciliación. La existencia actual es la inicial más las entradas registradas. Una recepción completa solo puede aplicarse una vez. Las claves únicas, la huella de archivo y la clave empresarial cubren distintos escenarios de duplicado. Cada versión y su decisión son inmutables mediante disparadores. El registro toma un bloqueo de escritura, revalida y confirma factura, detalle, inventario, cuenta, auditoría y resultado idempotente en conjunto.

## Diagnóstico técnico de la etapa 4

En el entorno aislado, la prueba ASGI de la ruta mínima agotó 6 segundos tras anunciar el inicio de asyncio. Cinco intentos de HTTP local en 127.0.0.1:18764 devolvieron un error de permisos de socket de Windows. El proceso Uvicorn de esa prueba se detuvo al terminar los intentos.

Al repetir las mismas comprobaciones con el mismo Python y dependencias, fuera de ese aislamiento, la petición ASGI devolvió HTTP 200 con el JSON esperado y la misma ruta servida por Uvicorn devolvió HTTP 200. La comparación aísla la restricción de sockets del entorno como causa del bloqueo observado en FastAPI. No hizo falta cambiar FastAPI, HTTPX ni Uvicorn.

La suite de la etapa 4 también arrancó la API real en un puerto efímero de 127.0.0.1 y comprobó Swagger, OpenAPI, salud y el registro completo de una factura con una base temporal. La ejecución completa, con 25 pruebas aprobadas, se realizó fuera del aislamiento que bloqueaba sockets. AppTest de Streamlit no se repitió. Sigue pendiente la comprobación de Streamlit descrita para la etapa 2.

## Extracción de la etapa 5

Los lectores tradicionales y los adaptadores opcionales comparten un informe Pydantic con evidencia. La extracción se realiza sobre el BLOB guardado, fuera de la transacción de escritura. El resultado ingresa como borrador pendiente. La API exige una versión confirmada manualmente antes de aceptar la aprobación. Consultar [extracción](ai_extraction.md) y [evaluación del corpus](extraction_evaluation.md).

## Orquestación n8n de la etapa 6

n8n se ejecuta localmente y ofrece dos webhooks protegidos mediante credenciales Header Auth distintas. Las llamadas a FastAPI usan dos tokens de servicio con alcances independientes. El de ingesta solo recibe documentos y pide extracción tradicional de sus documentos. El de consulta solo puede leer indicadores y cuentas abiertas. Los destinos se definen por un administrador en los workflows y apuntan a loopback.

La ingesta entrega un borrador y la notificación interna simulada en la respuesta. Un operador humano asume el documento al guardar una versión manual. FastAPI registra la transferencia de responsabilidad y aplica sus controles de aprobación e idempotencia. n8n conserva sus credenciales en su propio perfil y la evaluación usa bases separadas. [Diseño, nodos y comprobaciones](n8n_automation.md)

## MCP de la etapa 7

El cliente inicia un proceso MCP local por stdio. Ese proceso llama a FastAPI por GET mediante un token específico de consulta. FastAPI sigue siendo la única interfaz hacia SQLite y aplica el alcance según la identidad. MCP expone catálogos, existencias, facturas registradas, cola de revisión, cuentas por pagar e indicadores, además de documentación en recursos fijos. El proceso MCP no recibe archivos de factura ni publica operaciones financieras. [Integración, diagrama y evaluación](mcp_integration.md)

## Interfaz Streamlit de la etapa 8

El navegador usa Streamlit en loopback. El portal consulta la identidad real en `GET /api/v1/sesion` y conserva el token en la sesión de servidor. FastAPI valida cada lectura y escritura de forma independiente. La confirmación de recepción crea una versión y las decisiones y el registro mantienen confirmaciones separadas. Las claves de idempotencia se derivan del contenido y de la operación.

El portal usa FastAPI para indicadores, compras, auditoría y consultas de inventario, incluida la lectura filtrada de movimientos registrados. Puede comprobar la preparación de n8n y abrir una sesión MCP de consulta si se configuran los servicios. Los archivos y las evidencias se muestran como datos, con apoyo de los lectores tradicionales. [Guía por rol y pruebas](user_guide.md)

## Ollama local de la etapa 9

La extracción puede usar Ollama después del lector tradicional para proponer campos faltantes. FastAPI envía fragmentos de texto y un esquema acotado, valida la respuesta y verifica las citas. La propuesta sigue sujeta a las reglas empresariales y aprobación humana. La extracción tradicional funciona con Ollama deshabilitado.

El asistente usa una conexión distinta. Streamlit obtiene la identidad humana de FastAPI. Ollama propone una llamada de consulta. Python valida el rol, el nombre de la herramienta y el esquema de argumentos antes de llamar al servidor MCP por stdio. El token técnico se entrega solo al proceso MCP y FastAPI aplica sus límites. La interfaz muestra los datos devueltos a través de plantillas. [Diagrama y controles](ai_assistant.md) · [Extracción y configuración](llm_integration.md)
