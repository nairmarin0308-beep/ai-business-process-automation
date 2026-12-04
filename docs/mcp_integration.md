# Integración MCP local

## MCP y FastAPI

FastAPI publica el contrato REST y gobierna la autenticación, las reglas, las consultas y los cambios autorizados. MCP ofrece a un cliente compatible un catálogo descubrible de herramientas, sus esquemas y recursos de documentación. El servidor MCP llama por GET a la API local. El cliente MCP lanza un proceso hijo y conversa con él por JSON-RPC en stdin y stdout. Los diagnósticos van a stderr. Este proceso no abre un puerto MCP.

```mermaid
flowchart LR
  A[Cliente o asistente compatible] <-->|MCP stdio| M[Servidor MCP de consulta]
  M -->|GET con token mcp_consulta| F[FastAPI en loopback]
  F -->|Permisos y consultas| S[(SQLite)]
  O[Operador y aprobador humanos] -->|Flujo autorizado de registro| F
  M --> R[Reglas e indicadores]
```

Se consultaron la especificación oficial de transportes y la documentación del SDK oficial para Python. Se instaló `mcp==2.3.0` en Python 3.12.10. Convive con FastAPI 0.165.1 y HTTPX 0.29.0. El SDK incluye su dependencia HTTPX2 separada. El cliente oficial negoció `2025-11-25` para stdio. [Especificación de transportes](https://modelcontextprotocol.io/specification/latest/basic/transports) · [SDK oficial Python](https://py.sdk.modelcontextprotocol.io/) · [MCP Inspector](https://github.com/modelcontextprotocol/inspector)

## Inicio y conexión

Desde la raíz, preparar los catálogos y volver a ejecutar `src.db init` en bases existentes. Esta inicialización amplía la tabla de alcances y conserva identidades de n8n y datos.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m src.db init
.\.venv\Scripts\python.exe -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

En otra consola, crear una identidad local de consulta y pasar su token al proceso por entorno. El alta de una identidad se hace una sola vez por nombre. No guardar el token en un archivo cliente.

```powershell
$env:MCP_API_TOKEN = .\.venv\Scripts\python.exe -m src.db servicio mcp-lectura mcp_consulta
$env:MCP_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
.\.venv\Scripts\python.exe -m mcp_server.client
.\.venv\Scripts\python.exe -m mcp_server.client --herramienta identificar_existencias_bajas --argumentos '{"umbral":10,"limite":5}'
```

Para conectar un cliente compatible con stdio, indicar el ejecutable de `.venv`, la raíz del proyecto como directorio de trabajo y los argumentos que siguen. Inyectar `MCP_API_TOKEN` desde el entorno del host o desde el mecanismo de entorno de su lanzador. El nombre de las secciones del JSON puede variar por cliente.

```json
{
  "mcpServers": {
    "ferreteria": {
      "command": "<RAIZ_PROYECTO>/.venv/Scripts/python.exe",
      "args": ["-m", "mcp_server.server"],
      "cwd": "<RAIZ_PROYECTO>",
      "env": {
        "MCP_API_BASE_URL": "http://127.0.0.1:8000/api/v1"
      }
    }
  }
}
```

También se puede iniciar el proceso con `python -m mcp_server.server` desde la raíz. El transporte espera mensajes del cliente en stdin.

## Herramientas y recursos

| Herramienta MCP | Entrada específica | Salida |
| --- | --- | --- |
| `consultar_proveedores` | Paginación | Proveedores y su estado activo. |
| `consultar_productos` | Paginación | Productos y precio de referencia en centavos COP. |
| `consultar_existencias` | SKU opcional y paginación | Existencia inicial, entradas y saldo. |
| `identificar_existencias_bajas` | Umbral de 0 a 100.000 y paginación | Saldo menor o igual al umbral, filtrado antes de paginar. |
| `consultar_facturas_registradas` | ID positivo opcional y paginación | `pagina` con resúmenes o `detalle` con líneas, según el ID. |
| `consultar_documentos_pendientes` | Paginación | Solo ID, estado y fecha de recepción de documentos en revisión. |
| `consultar_cuentas_por_pagar` | Fechas inclusivas y paginación | Estado, vencimiento e importe en centavos COP. |
| `identificar_vencimientos_proximos` | De 0 a 90 días, por defecto 7, y paginación | Cuentas desde hoy en Bogotá hasta el horizonte indicado. |
| `consultar_indicadores_operativos` | Fechas inclusivas opcionales | Indicadores operativos. La exactitud de extracción en línea sigue como null. |

Las páginas devuelven `items`, `limite`, `offset` y `siguiente_offset`. El máximo es de 100 filas y el offset llega hasta 10.000. Los tipos y restricciones se publican en `tools/list`. Hay dos recursos Markdown, `ferreteria://docs/reglas` y `ferreteria://docs/indicadores`, con rutas fijas.

## Seguridad

El proceso acepta un destino REST HTTP de loopback con puerto explícito. Las herramientas usan rutas predefinidas, parámetros tipados y un cliente sin redirecciones ni proxies del entorno. La respuesta de FastAPI se valida contra los modelos esperados, con un límite de 512 KiB y cuatro segundos. Los errores no reproducen el cuerpo de la API. La bitácora local conserva ruta, código HTTP e identificador de solicitud cuando está disponible.

El alcance `mcp_consulta` se comprueba de nuevo en FastAPI. Solo permite las consultas de esta integración. En documentos, la API vuelve a imponer el estado pendiente de revisión. MCP no publica herramientas de escritura, ejecución de programas ni lectura arbitraria de archivos. Los textos de catálogo y factura se devuelven como datos. Las anotaciones de solo lectura orientan al cliente y los permisos efectivos se aplican en FastAPI. El registro financiero sigue sujeto a la aprobación independiente. Los datos de demostración son ficticios.

## Evaluación reproducible

```powershell
.\.venv\Scripts\python.exe -m src.evaluate_mcp
.\.venv\Scripts\python.exe -m pytest -q
```

El evaluador inicia Uvicorn en un puerto efímero y usa SQLite temporal. Prepara una factura ficticia mediante recepción, propuesta, decisión explícita de una identidad de prueba distinta y registro. También prepara un documento pendiente y otro simplemente recibido. Las referencias de existencias y precios se calculan desde el catálogo y las líneas ficticias, de forma independiente de las respuestas MCP. La prueba compara el estado financiero antes y después de las consultas y comprueba los rechazos de escritura en FastAPI.

La ejecución medida verificó **22 de 22 comprobaciones**, incluidas **10 de 10 consultas de datos exactas**. Las diez consultas tardaron entre **142,08 y 191,12 ms**, con mediana de **144,88 ms**. La inicialización tomó 497,56 ms y el descubrimiento de herramientas 2,55 ms. También se verificaron credenciales incorrectas, parámetros inválidos, factura inexistente, ausencia de una herramienta de escritura y FastAPI desconectada. El cliente oficial y el Inspector son clientes de prueba del protocolo. No se conectó un modelo de lenguaje real. [Métricas medidas](../reports/mcp_execution_metrics.csv)

Se instaló el Inspector oficial **2.17.0** de forma local bajo `.mcp-local/`. Su CLI en modo estricto descubrió las nueve herramientas por stdio, sin iniciar la interfaz web ni consultar datos. Para repetir ese descubrimiento, usar un token ficticio sin acceso y ejecutar desde la raíz:

```powershell
$env:MCP_STORAGE_DIR = (Resolve-Path .mcp-local).Path
$env:MCP_INSPECTOR_SECRET_STORE = 'memory'
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$inspector = '.mcp-local/node_modules/@modelcontextprotocol/inspector/clients/launcher/build/index.js'
node $inspector --cli --method tools/list --strict --format json -e 'MCP_API_TOKEN=token_ficticio_solo_descubrimiento' -- $python -m mcp_server.server
```

El Inspector se puede instalar con el npm local de la etapa anterior mediante `node .n8n-local/package/bin/npm-cli.js install --prefix .mcp-local --cache .mcp-local/cache --ignore-scripts --save-exact @modelcontextprotocol/inspector@2.17.0`. El flujo MCP está diseñado para un proceso local confiable y una API local. La evaluación no abarca clientes remotos, sesiones con un modelo ni pruebas de carga.

Se aprobaron 56 pruebas Pytest, incluido el cierre limpio del proceso al perder stdin. Se repitieron las 15 solicitudes de ambos workflows n8n con una base temporal y se preservaron las métricas publicadas de la etapa 6. La base principal conservó cero aprobaciones, facturas, movimientos y cuentas por pagar.
