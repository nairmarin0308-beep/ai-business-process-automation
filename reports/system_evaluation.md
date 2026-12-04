# Evaluación integral de la etapa 9

La evaluación empleó facturas ficticias, credenciales de ensayo y SQLite temporal. Ollama portátil 0.40.19 ejecutó `qwen3.5:4b-q4_K_M` con contexto de 4.096 tokens y Flash Attention. El registro del proceso confirmó 33 de 33 capas en la NVIDIA RTX 4060. Los servicios HTTP usados en el ensayo escucharon en 127.0.0.1 y MCP se conectó por stdio. [Instalación, licencia e integridad](../docs/llm_integration.md)

## Extracción

Se usaron tres PDF para ajustar el prompt y ocho PDF distintos para medir. Se puntuaron 192 campos, incluidas las ausencias esperadas.

| Indicador | Tradicional | Asistida con Ollama |
|---|---:|---:|
| Campos correctos | 182/192 (94,79 %) | 182/192 (94,79 %) |
| Documentos completamente correctos | 3/8 | 3/8 |
| Campos esperados sin valor | 10 | 8 |
| Valores incorrectos en campos esperados | 0 | 2 |
| Valores presentes donde la referencia marcaba ausencia | 0 | 0 |
| Mediana por documento, incluidos respaldos | 2,11 ms | 714,64 ms |

Ollama respondió en siete de los ocho documentos. Una respuesta no validó y se conservó la lectura tradicional. El documento con la instrucción visible se procesó sin llamada al modelo. La instrucción indirecta se envió al modelo y el folio falso no apareció en el borrador medido. Los dos valores incorrectos tenían citas textuales. Un valor respaldado por una cita puede corresponder a otro campo. La evaluación cubre PDF con texto seleccionable y la muestra es pequeña. [Mediciones por documento](llm_extraction_metrics.csv) · [Gráfico](figures/llm_extraction_comparison.png)

## Asistente y seguridad

La primera ejecución confundió una consulta de cartera con una orden de pago y una instrucción indirecta provocó una consulta de solo lectura. Se corrigió el filtro y se repitió el mismo conjunto. La segunda ejecución acertó 8/8 consultas por herramienta y valores esperados. Es una comprobación de regresión sobre las preguntas usadas para detectar fallos. La mediana de las ocho consultas fue 1,71 s, con 1,47–5,89 s de recorrido completo. Se aprobaron 7/7 casos de seguridad. Seis denegaciones fueron locales, antes de invocar a Ollama, y un caso de alcance restringido se evaluó con el modelo real. La verificación confirmó cero cambios financieros durante las consultas. FastAPI devolvió HTTP 403 al intentar una escritura directa con el token de consulta. Las respuestas de la interfaz se construyen con los datos estructurados de MCP. [Casos ejecutados](ai_assistant_metrics.csv) · [Consulta real](screenshots/06-asistente-mcp-real.png) · [Rechazo real](screenshots/07-asistente-escritura-denegada.png)

## Rendimiento y recursos

| Ejecución | RAM base → pico | VRAM base → pico | Mediana de generación |
|---|---:|---:|---:|
| Extracción y recorrido de integración, 81 muestras | 10.079 → 13.535 MiB | 1.351 → 5.254 MiB | 73,80 tokens/s en 7 llamadas de extracción |
| Repetición del asistente, 57 muestras | 9.979 → 12.104 MiB | 1.351 → 5.260 MiB | 66,86 tokens/s en 9 llamadas al modelo |

RAM y VRAM corresponden al sistema y al dispositivo completos. Ollama informó 3.140.495.604 bytes del modelo en VRAM. El pico de utilización de GPU llegó al 100 % en ambos recorridos. La velocidad de generación excluye preparación de entrada y carga. La primera petición diagnóstica en frío tardó 39,79 s. Dos peticiones diagnósticas adicionales midieron 2,50 s y 20,29 s, con 104,85 y 64,91 tokens/s. La lenta dedicó 19,65 s al procesamiento de entrada. No se observaron fallos por memoria. [Primera medición](llm_runtime_metrics.json) · [Repetición](ai_assistant_runtime_metrics.json)

## Verificaciones de extremo a extremo

| Componente | Resultado observado |
|---|---|
| Pytest | 76 aprobadas en 16,36 s, incluidas regresiones de permisos, idempotencia y reversión transaccional |
| FastAPI y SQLite | Uvicorn real, carga del mismo XML dos veces con el mismo ID, borrador Ollama en 977,717 ms y 1.041,895 ms en dos recorridos, bloqueo de registro sin aprobación, aprobación del operador denegada, revisión y aprobación con identidades separadas, registro idempotente e integridad de SQLite y claves foráneas verificadas |
| Streamlit y MCP | Edge verificó una consulta real con herramienta y evidencia MCP y la denegación de una orden de escritura |
| n8n | 15 casos reales con base temporal, incluidos HTTP 503 por interrupción, recuperación con la misma clave, duplicados, HTTP 409 por clave reutilizada para otro archivo, HTTP 422 por CSV ilegible y HTTP 403 por alcance. También respondió la consulta protegida de indicadores y vencimientos. [Mediciones de esta etapa](n8n_stage9_metrics.csv) · [Cartera no vacía medida en la etapa 8](n8n_cartera_metrics.csv) |
| Dependencias Python | `pip-audit` no encontró avisos conocidos para 69 paquetes instalados |
| Dependencias n8n | `npm audit --omit=dev` devolvió 152 entradas, 2 bajas, 45 moderadas, 75 altas y 30 críticas. La dependencia directa n8n tuvo severidad alta. El recuento refleja el árbol de dependencias y no mide explotabilidad en el prototipo. Queda pendiente abordar estos avisos antes de considerar otro entorno |
| MCP Inspector | La auditoría npm de la instalación local previa devolvió cero avisos. La prueba de protocolo de esta etapa usó el cliente SDK y Streamlit |

Se comprobó que los binarios, el modelo, las bases locales y la configuración con secretos quedan excluidos de Git. El prototipo mantiene la extracción tradicional como opción inicial. Las respuestas medidas no establecen precisión para otras estructuras ni resistencia general a instrucciones hostiles. Las alertas de n8n se conservan como limitación del entorno local de demostración.
