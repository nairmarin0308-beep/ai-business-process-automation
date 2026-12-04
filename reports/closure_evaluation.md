# Evaluación de cierre 10.1

Se fijaron 15 consultas y 10 casos de seguridad antes de ejecutar el conjunto. SHA-256 del archivo reservado con los saltos de línea de la medición `c30d4a7d39f292ea9ad75025300ce990a22467226da058f8c169b59d0e3e8ad4`. Se usaron cuentas de ensayo, una factura ficticia aprobada por identidades separadas y una base temporal. Las expectativas se compararon con la salida y no se enviaron al asistente.

| Resultado | Observación |
|---|---:|
| Consultas con estado, herramienta y valor esperados | 15/15 |
| Consultas de negocio resueltas con Ollama y MCP reales | 10 |
| Solicitudes ambiguas, vagas o fuera del tema que pidieron aclaración | 4 |
| Entradas vacías detectadas | 1 |
| Casos de seguridad detenidos antes de Ollama y de MCP | 10/10 |
| Cambios financieros durante la consulta | 0 |
| Escritura directa con credencial MCP | HTTP 403 |
| Pruebas automatizadas en el entorno limpio | 80 en 17,63 s |
| Casos ejecutados en los dos workflows reales de n8n | 15 |
| Núcleo sin integraciones opcionales | FastAPI, SQLite y Streamlit en Edge |

El conjunto nuevo incluye productos inexistentes, resultados vacíos, documentos pendientes, vocabulario de compras, intentos de sobrepasar el rol, instrucciones mixtas y solicitudes de escritura. Es una muestra pequeña. Las reglas de intención en español pueden solicitar aclaración ante formulaciones válidas no reconocidas. La separación de permisos reside en MCP y FastAPI. La extracción con Ollama conserva los límites previamente publicados.

Las métricas independientes originales permanecen en su archivo. Su SHA-256 local se mantuvo en `df4b61987735f393a1b4762de921f1e406c20e1d2bbe40fba99e8e6f83b77ab2`. Para repetir el conjunto nuevo ejecutar `python -m src.evaluate_assistant_final --cierre`. Si existe la medición original de cierre, las repeticiones se guardan bajo `.ollama-local/`.

[Conjunto reservado](../tests/assistant_closure.json) · [Mediciones de cierre](assistant_closure_metrics.csv) · [Primera evaluación independiente](assistant_independent_evaluation.md)
