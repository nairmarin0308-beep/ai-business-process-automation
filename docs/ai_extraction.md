# Extracción de facturas

## Flujo de la etapa 5

1. FastAPI recibe un PDF, CSV o XML y conserva su huella. El operador responsable solicita la extracción sobre el documento almacenado.
2. Python comprueba la huella. El lector obtiene valores candidatos y ubicaciones de origen. El esquema Pydantic conserva valores desconocidos como null y registra valores que no puede interpretar. Los importes se representan con Decimal.
3. Si el operador solicita el método de modelo y está habilitado, el adaptador recibe solo fragmentos acotados. Python valida la respuesta, coteja las citas con los fragmentos originales y conserva los valores deterministas ante discrepancias. Ante un fallo del proveedor, conserva la extracción tradicional si hay datos interpretables.
4. La API guarda una primera propuesta pendiente con el resultado, evidencia y hallazgos de validación. Si falta información necesaria para las reglas completas, la propuesta conserva los datos disponibles y muestra los campos que hay que revisar.
5. El operador coteja la factura y las recepciones. Envía una nueva versión manual con la confirmación y la evidencia. Un aprobador independiente decide sobre su huella. El registro financiero usa la transacción existente.

| Formato | Lector y evidencia |
| --- | --- |
| PDF | pypdf extrae texto y reconoce etiquetas, tabla y totales del diseño ficticio. Cada valor señala página y línea del texto extraído. |
| CSV | Python comprueba encabezados, anchos de fila y posiciones físicas. Pandas lee celdas como texto para conservar ceros iniciales y decimales. La evidencia indica fila y columna. |
| XML | defusedxml rechaza DTD, entidades y referencias externas. La evidencia identifica la ruta del elemento en la cabecera o en el detalle. |

El borrador guarda proveedor lógico, versión del adaptador, identificador del modelo si aplica, duración en milisegundos y advertencias. Si el servidor informa un identificador de modelo válido, se agrega a la versión del adaptador. Los fallos guardan código y duración en auditoría. Una extracción fallida permite captura manual. Una clave de idempotencia ya confirmada devuelve el resultado previo. Solicitudes simultáneas pueden repetir el cálculo o la llamada antes de que se confirme el primer borrador. La escritura vuelve a comprobar el estado dentro de la transacción y conserva una sola propuesta inicial.

## Invocación local

Iniciar la API y dar de alta los roles según el README. `POST /api/v1/documentos/{id}/extraccion` admite un cuerpo vacío o `{"metodo":"tradicional"}`. Para seleccionar el proveedor configurado, usar `{"metodo":"modelo"}`. Ambas variantes requieren Bearer del operador responsable e `Idempotency-Key`.

El resultado automático incluye `contenido.tipo = "extraccion"`, `contenido.recepcion_confirmada = false` y `contenido.extraccion`. Para confirmar o corregir, enviar el contrato `ProposalInput` a `POST /api/v1/documentos/{id}/propuestas` y usar `version_esperada: 1` cuando el borrador actual sea la primera versión. El envío de un `ProposalInput` a la ruta de extracción sigue disponible para iniciar una captura manual. El historial conserva la evidencia anterior.

## Proveedores

| Proveedor | Configuración | Verificación |
| --- | --- | --- |
| Tradicional | `LLM_PROVIDER=disabled`. Es el valor predeterminado. | 300 archivos medidos sin red. |
| Simulador de pruebas | Doble definido en las pruebas. No se selecciona por entorno. | Casos deterministas con citas válidas, datos inventados y documentos con instrucciones incrustadas. |
| Ollama | `LLM_PROVIDER=ollama`, `LLM_MODEL` y `OLLAMA_BASE_URL` en loopback. Usa `/api/chat` con esquema JSON. | Contrato probado con transporte simulado. Sin servidor ni modelo real ejecutado. [Referencia de Ollama](https://docs.ollama.com/api/chat) |
| API compatible | `LLM_PROVIDER=compatible`, `LLM_ALLOW_REMOTE=true`, URL HTTPS en `LLM_API_BASE_URL`, `LLM_MODEL` y `LLM_API_KEY` local. Usa `/chat/completions` en modo JSON. | Contrato probado con transporte simulado. Solo funcionará con servicios compatibles con los parámetros documentados. [Referencia de Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) |

Los tiempos de espera de HTTP y el límite de lectura son configurables dentro de 0,1 a 20 segundos. Se permite como máximo un reintento para errores temporales. La respuesta se limita a 256 kB y debe cumplir el esquema antes de usar las citas. La opción remota exige habilitación explícita en el servidor. Los documentos o las solicitudes de la API no pueden determinar el destino ni el modelo.

## Controles y límites

- El documento y la respuesta del modelo se tratan como datos sin privilegios. La instrucción del sistema se mantiene separada de los fragmentos. Si el detector reconoce una instrucción incrustada, la API omite el envío al modelo y deja una advertencia para revisión. El detector usa patrones y su cobertura está acotada. La separación de permisos sigue aplicándose aunque un patrón pase inadvertido.
- El modelo entrega citas de texto con campos y ubicaciones admitidos. Los valores citados se cotejan con fragmentos reales. Python descarta respuestas fuera del esquema, conflictos con valores tradicionales y llamadas a herramientas. Una cita acredita presencia textual. La relación semántica entre el fragmento y el campo sigue sujeta a revisión humana.
- El adaptador recibe fragmentos, sin herramientas, credenciales de la API operativa ni acceso a SQLite. La clave opcional de inferencia viaja solo en el encabezado de transporte. Las redirecciones y la configuración de proxy del entorno se deshabilitan para esas solicitudes.
- Los archivos se limitan a 2 MiB y los textos a 32.000 caracteres. El piloto admite hasta 10 páginas PDF y 100 líneas de detalle. El lector PDF usa texto seleccionable y busca el diseño conocido. Los escaneos, OCR, diseños arbitrarios, facturas fiscales reales y aislamiento de análisis en un proceso separado quedan fuera del piloto.
- La propuesta extraída siempre queda bloqueada hasta que un operador entregue una versión confirmada. La aprobación sigue vinculada a esa versión y requiere una persona distinta. El modelo no puede registrar, pagar ni enviar información a autoridades.

## Equipo verificado

En la sesión del 3 de diciembre de 2026 se detectó Windows 26H2, compilación 26300, AMD Ryzen 5 9600X con 12 procesadores lógicos, 15,16 GiB de RAM total, unos 5,13 GiB disponibles al medir y unos 341 GiB libres en la unidad del proyecto. Ollama no estaba disponible como comando. La consulta CIM no permitió confirmar GPU ni VRAM. El almacenamiento libre supera el requisito de 4 GB para el programa de Windows. Los modelos requieren espacio adicional y su memoria efectiva depende del tamaño, la cuantización y el contexto. La capacidad para ejecutar un modelo concreto aún no se ha comprobado. La opción base sigue siendo el lector tradicional. Para una prueba local posterior habrá que escoger el modelo y revisar tamaño y memoria antes de instalarlo o descargarlo. [Requisitos oficiales de Ollama en Windows](https://docs.ollama.com/windows)
