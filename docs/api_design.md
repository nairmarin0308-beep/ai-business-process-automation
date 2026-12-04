# Contrato de la API REST

La API usa la base `/api/v1`. El esquema interactivo está en `/docs` y el contrato JSON en `/openapi.json`. La carga usa multipart con `Content-Length`. Las demás entradas y salidas usan JSON. Las colecciones aceptan `limite` (por defecto 50, máximo 200) y `offset`.

| Método y ruta | Permiso y comportamiento |
| --- | --- |
| `GET /salud` | Público. Confirma acceso a SQLite y devuelve `{"estado":"ok"}`. |
| `POST /documentos` | Operador. Recibe el campo multipart `archivo`. Acepta PDF, CSV UTF-8 y XML simplificado hasta 2 MiB. Devuelve 201 al crear o 200 cuando recupera el documento por hash. |
| `GET /documentos` | Operador y aprobador. Filtra por `estado`, `desde` y `hasta` sobre la fecha de recepción. |
| `GET /documentos/{id}` | Operador y aprobador. Devuelve el estado, la propuesta vigente, su evidencia y validaciones, la decisión y la referencia de factura si existe. |
| `POST /documentos/{id}/extraccion` | Operador responsable. Crea un borrador con extracción tradicional sin cuerpo o con método tradicional. Método modelo usa el proveedor habilitado. También admite un cuerpo ProposalInput para la captura manual inicial. |
| `POST /documentos/{id}/propuestas` | Operador responsable. Crea una propuesta con referencia de compra, confirmación de recepción, evidencia, cabecera, líneas y `version_esperada`. Usar 0 para la primera y el número vigente para las correcciones. |
| `GET /documentos/{id}/propuestas` | Operador y aprobador. Consulta las versiones en orden descendente. |
| `POST /propuestas/{id}/decision` | Aprobador independiente. Recibe `decision`, `huella` y `motivo` obligatorio al rechazar. Persiste la decisión sobre la versión vigente. |
| `POST /propuestas/{id}/registro` | Aprobador independiente. Registra la versión aprobada vigente. Devuelve 201 o 200 si ya se registró con otra clave. |
| `GET /proveedores` y `GET /productos` | Operador y aprobador. Consultan catálogos para resolver referencias. |
| `GET /facturas/{id}` | Operador y aprobador. Devuelve la factura registrada y sus detalles. |
| `GET /inventario` | Roles humanos. Muestra existencia inicial, entradas y existencia actual. Filtro opcional `sku`. |
| `GET /cuentas-por-pagar` | Roles humanos. Lista cuentas abiertas con filtros de vencimiento `desde` y `hasta`. |
| `GET /indicadores` | Roles humanos. `desde` y `hasta` filtran eventos. Pendientes y vencimientos muestran la situación actual en Bogotá. La exactitud de extracción en línea se devuelve como null. La medición del corpus se realiza por separado. |
| `GET /documentos/{id}/auditoria` | Aprobador. Devuelve los eventos del documento en orden de registro. |

## Autenticación, versiones y reintentos

Enviar `Authorization: Bearer <token>`. Cada token aleatorio se genera con el comando local de altas y se entrega una vez. SQLite conserva su hash y el rol asignado localmente. Swagger permite usar el botón **Authorize** con un token. Los tres roles corresponden a personas diferentes para los ejemplos de aprobación.

Toda escritura exige `Idempotency-Key`. Repetir el mismo método, operación, recurso y contenido con el mismo actor y la misma clave devuelve el resultado confirmado y su código original. Reutilizar la clave con otro contenido devuelve 409. Una nueva clave para el mismo registro aprobado devuelve 200 con los IDs existentes. La aprobación se vincula a la huella de la propuesta. Una propuesta con bloqueos puede guardarse para corrección. Si una validación sobrevenida invalida una aprobación, hace falta una versión nueva y otra decisión.

Los importes de entrada pueden enviarse como cadenas decimales COP de hasta dos posiciones decimales. Inventario, catálogos financieros, facturas y cuentas devuelven las columnas monetarias con sufijo `_centavos` como enteros. Las fechas se escriben en ISO 8601.

La API devuelve 401 para credenciales, 403 para acceso insuficiente, 404 para recursos inexistentes, 409 para conflictos, 411 para carga sin longitud, 413 para carga excedida, 415 para formato no admitido, 422 para entrada o validación inválida y 503 ante fallos de SQLite. El cuerpo de los errores de negocio tiene `codigo`, `detalle`, `campos` y `solicitud_id`. Puede devolver hallazgos de negocio en `campos`. La API no publica el contenido binario recibido.

## Ejemplo reproducible en PowerShell

Iniciar Uvicorn según el README. Usar una base recién inicializada para que el ejemplo registre `doc-001` por primera vez. Guardar los tokens individuales en variables locales de PowerShell.

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$operador = .\.venv\Scripts\python.exe -m src.db usuario demo-operador operador
$aprobador = .\.venv\Scripts\python.exe -m src.db usuario demo-aprobador aprobador
function Headers($token) {
    @{ Authorization = "Bearer $token"; 'Idempotency-Key' = [guid]::NewGuid().ToString() }
}

$archivo = Get-Item data/raw/simulacion/pdf/doc-001.pdf
$doc = Invoke-RestMethod -Method Post -Uri "$base/documentos" -Headers (Headers $operador) -Form @{ archivo = $archivo }

$filas = @(Import-Csv data/raw/simulacion/csv/doc-001.csv)
$f = $filas[0]
$captura = @{
    version_esperada = 0
    recepcion_confirmada = $true
    evidencia = 'Factura ficticia y recepción revisadas'
    cabecera = @{
        nit = $f.nit; prefijo = $f.prefijo; numero = $f.numero
        referencia_compra = $f.referencia_compra; emision = $f.emision
        vencimiento = $f.vencimiento; moneda = $f.moneda
        base_cop = $f.base_cop; impuesto_cop = $f.impuesto_cop; total_cop = $f.total_cop
    }
    lineas = @($filas | ForEach-Object {
        @{
            linea = [int]$_.linea; sku = $_.sku; unidad = $_.unidad
            cantidad = [int]$_.cantidad; precio_unitario_cop = $_.precio_unitario_cop
            tasa_impuesto_pb = [int]$_.tasa_impuesto_pb; base_cop = $_.base_linea_cop
            impuesto_cop = $_.impuesto_linea_cop; total_linea_cop = $_.total_linea_cop
        }
    })
}
$propuesta = Invoke-RestMethod -Method Post -Uri "$base/documentos/$($doc.id)/propuestas" `
    -Headers (Headers $operador) -ContentType 'application/json' -Body ($captura | ConvertTo-Json -Depth 10)

# Revisar la propuesta manualmente antes de ejecutar la decisión.
$propuesta | ConvertTo-Json -Depth 10
$decision = @{ decision = 'aprobar'; huella = $propuesta.huella } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$base/propuestas/$($propuesta.id)/decision" `
    -Headers (Headers $aprobador) -ContentType 'application/json' -Body $decision
$registro = Invoke-RestMethod -Method Post -Uri "$base/propuestas/$($propuesta.id)/registro" -Headers (Headers $aprobador)
Invoke-RestMethod -Uri "$base/facturas/$($registro.factura_id)" -Headers @{ Authorization = "Bearer $operador" }
```

En una base nueva la respuesta de registro puede ser `{"factura_id":1,"cuenta_id":1}`. Con el mismo token de operador en la ruta de decisión, la respuesta es 403 con `codigo` igual a `permiso_insuficiente`. La carga y la captura del ejemplo provienen del corpus de entrada. La referencia de evaluación queda fuera de la API.

Los borradores automáticos contienen `contenido.tipo = "extraccion"` y una sección de evidencia por campo. Se conservan idempotencia y aprobación independiente. Consultar [Extracción de facturas](ai_extraction.md) para la configuración y el paso de revisión manual.

## Alcances técnicos de la etapa 6

Las identidades de servicio se crean con `python -m src.db servicio <identidad> <ingesta|indicadores>`. El alcance de ingesta permite `POST /documentos` y `POST /documentos/{id}/extraccion` en modo tradicional sobre los documentos del servicio. El alcance de indicadores permite `GET /indicadores` y `GET /cuentas-por-pagar`. Los roles humanos conservan sus rutas. Para tomar una propuesta de ingesta, un operador envía la versión vigente por `POST /documentos/{id}/propuestas`. La asignación y la versión se guardan juntas.

## Consultas de la etapa 7

El nuevo `GET /facturas` lista resúmenes de facturas registradas con paginación. `GET /inventario` admite `existencia_maxima`, un filtro inclusivo aplicado antes de paginar. El servicio `mcp_consulta` admite solo consultas. `GET /documentos` restringe ese alcance a pendientes de revisión. La ruta de detalle de documentos y las rutas de decisión y registro mantienen sus permisos humanos.

## Acceso del portal Streamlit

`GET /sesion` devuelve ID, identidad y rol del usuario humano autenticado. Las credenciales técnicas reciben 403. `GET /inventario/movimientos` devuelve entradas registradas con filtros opcionales de SKU y fechas inclusivas, más paginación. Solo los roles humanos acceden a esta ruta. El portal mantiene los permisos y contratos de escritura previos.
