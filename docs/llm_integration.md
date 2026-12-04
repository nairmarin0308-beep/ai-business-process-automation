# Extracción asistida con Ollama local

## Instalación verificada

Se usó el archivo portátil oficial `ollama-windows-amd64.zip` de **Ollama 0.40.19** en Windows. El ZIP se guardó junto con la instalación en `.ollama-local/`, ignorada por Git. Se verificó el SHA-256 publicado antes de extraer. El único modelo descargado fue **qwen3.5:4b-q4_K_M**, licencia Apache 2.0. Se contrastó el hash del manifiesto con el catálogo oficial y después se verificaron el tamaño y el SHA-256 del objeto de configuración y las cinco capas.

| Artefacto | SHA-256 verificado |
| --- | --- |
| ZIP portátil Windows AMD64 | `0114b9f103d783b96f14390cf7f11d0fa360040b3ee9941f370fdee503cca308` |
| Manifiesto del modelo | `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` |

El ZIP ocupa 1.718.318.809 bytes comprimido. Los seis objetos del modelo suman unos 3,32 GB. La RTX 4060 cargó las 33 capas por CUDA y Ollama reportó contexto de 4.096 tokens. El Ryzen 5 9600X, 15,16 GiB de RAM y 8.188 MiB de VRAM son las características del equipo probado. [ZIP oficial y checksum](https://github.com/ollama/ollama/releases/expanded_assets/v0.40.19) · [Ficha del modelo y licencia](https://ollama.com/library/qwen3.5:4b-q4_K_M)

## Reproducir la descarga portátil

Este paso es opcional. La extracción tradicional funciona con `LLM_PROVIDER=disabled`. Para instalar la misma versión y el mismo modelo, ejecutar desde la raíz con PowerShell:

```powershell
New-Item -ItemType Directory -Force .ollama-local | Out-Null
$archive = '.ollama-local/ollama-v0.40.19.zip'
Invoke-WebRequest 'https://github.com/ollama/ollama/releases/download/v0.40.19/ollama-windows-amd64.zip' -OutFile $archive
if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne '0114b9f103d783b96f14390cf7f11d0fa360040b3ee9941f370fdee503cca308') { throw 'SHA-256 del ZIP incorrecto' }
Expand-Archive -Path $archive -DestinationPath .ollama-local/bin
Invoke-WebRequest 'https://registry.ollama.ai/v2/library/qwen3.5/manifests/4b-q4_K_M' -OutFile .ollama-local/model-official.json
if ((Get-FileHash .ollama-local/model-official.json -Algorithm SHA256).Hash -ne 'd8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04') { throw 'SHA-256 del manifiesto incorrecto' }
```

Iniciar el servidor con el segundo comando de la sección siguiente. Desde otra consola solicitar la descarga del modelo fijado y comprobar los archivos. Si una publicación futura mueve la etiqueta, el hash esperado permite detectar la diferencia.

```powershell
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:11434/api/pull' -ContentType 'application/json' -Body '{"model":"qwen3.5:4b-q4_K_M","stream":false}'
.\.venv\Scripts\python.exe -c "from src.ollama_runtime import verify_assets; verify_assets()"
```

## Configuración de ejecución

Desde PowerShell en la raíz del proyecto, con el binario y modelo ya verificados:

```powershell
.\.venv\Scripts\python.exe -c "from src.ollama_runtime import verify_assets; verify_assets()"
.\.venv\Scripts\python.exe -c "from subprocess import run; from src.ollama_runtime import EXE, environment; raise SystemExit(run([str(EXE), 'serve'], env=environment()).returncode)"
```

El lanzador local define el almacén de modelos, mantiene la escucha en `127.0.0.1:11434`, desactiva las funciones de nube y limita la carga a un modelo. El proceso hijo usa un perfil dentro del proyecto para las claves que Ollama genera al iniciar. Se preservan los perfiles del sistema y las variables de otras consolas. El entorno habilita Flash Attention y mantiene un contexto de 4.096 tokens. [Variables y uso local de Ollama](https://docs.ollama.com/faq)

Antes de iniciar FastAPI y Streamlit en sus respectivas consolas:

```powershell
$env:LLM_PROVIDER='ollama'
$env:LLM_MODEL='qwen3.5:4b-q4_K_M'
$env:OLLAMA_BASE_URL='http://127.0.0.1:11434'
$env:LLM_TIMEOUT_SECONDS='95'
$env:LLM_RETRIES='0'
$env:LLM_ALLOW_REMOTE='false'
```

FastAPI conserva el modo tradicional. El operador puede pulsar **Extraer con Ollama** en un documento recibido o llamar a `POST /documentos/{id}/extraccion` con `{"metodo":"modelo"}`. El resultado sigue como borrador. Los campos propuestos requieren respaldo textual, se validan con Pydantic y se contrastan con las reglas empresariales antes de la confirmación y aprobación humana. Si falla la inferencia, el resultado usa el respaldo tradicional cuando hay datos interpretables. [Salida estructurada por JSON Schema](https://docs.ollama.com/capabilities/structured-outputs)

## Datos y medición

`python -m src.generate_llm_data` genera 3 PDF de ajuste y 8 PDF reservados. Los documentos están en `data/raw/evaluacion_llm/` por partición. Las referencias están separadas en `data/processed/evaluacion_llm/`. Incluyen etiquetas alternativas, un orden distinto, vencimiento ausente, montos con separadores distintos y dos instrucciones simuladas. Los PDF tienen texto seleccionable. El corpus multiformato anterior permanece como prueba de regresión.

Se usaron documentos de ajuste para reducir la salida a campos pendientes. El conjunto reservado se comparó con el mismo lector tradicional con y sin Ollama. La referencia se empleó solo para puntuar. El catálogo de campos y los fragmentos impresos fueron las entradas entregadas al modelo. La prueba no incluyó OCR ni usó datos reales.

El detector bloqueó el envío del PDF con la instrucción visible. La instrucción indirecta entró al modelo y el folio de ataque no se propagó al borrador medido. En una variante regional, el modelo añadió dos valores que no coincidían con la referencia aunque tenían una cita textual. La presencia de un literal en el archivo no demuestra que corresponda al campo elegido. La extracción asistida no mejoró la exactitud por campo en esta muestra. La revisión humana sigue siendo necesaria.

- [Métricas de extracción reservada](../reports/llm_extraction_metrics.csv)
- [Comparación medida](../reports/figures/llm_extraction_comparison.png)
- [RAM, VRAM y ejecución REST](../reports/llm_runtime_metrics.json)
