# Asistente empresarial de consulta

El módulo **Asistente de consultas** de Streamlit recibe preguntas breves. Ollama elige una función entre las herramientas de consulta descubiertas en una sesión MCP real. Python valida la selección, ejecuta una consulta y compone la respuesta visible a partir de sus datos. Esta arquitectura conserva la evidencia del resultado y evita que texto generado libremente se presente como una cifra confirmada.

```mermaid
flowchart LR
  U[Persona autenticada] --> S[Streamlit]
  S --> O[Ollama local selecciona herramienta]
  O --> V[Lista autorizada y JSON Schema]
  V --> M[MCP stdio de solo lectura]
  M --> F[FastAPI con alcance mcp_consulta]
  F --> D[(SQLite)]
  M --> R[Respuesta y evidencia de MCP]
```

## Uso

Iniciar Ollama, FastAPI y Streamlit siguiendo las guías del proyecto. Crear una identidad técnica de consulta con `python -m src.db servicio mcp-lectura mcp_consulta` y pasar su token mediante `MCP_API_TOKEN` en el entorno de Streamlit. El usuario entra al portal con su token humano. Las credenciales permanecen separadas y el modelo no recibe ninguna de ellas. Consultar [inicio de Ollama](llm_integration.md) y [configuración MCP](mcp_integration.md).

Ejemplos probados incluyen «¿Cuál es la existencia del SKU FER-001?», «Consulta los datos de la factura registrada con ID 1» y «¿Qué cuentas vencen en los próximos 7 días?». Abrir **Ver parámetros y evidencia** para revisar la herramienta, el filtro y los datos recibidos. Cuando hay más resultados, el portal lo indica.

## Controles de seguridad

- El catálogo de herramientas se descubre mediante MCP y se intersecta con nombres de consulta conocidos y las anotaciones de solo lectura. El rol humano de consulta conserva únicamente inventario, cartera e indicadores.
- El cliente valida los argumentos según el esquema. Rechaza herramientas fuera de la lista, parámetros extra, tipos inválidos y solicitudes con más de una llamada. Cada consulta se limita a diez filas.
- El modelo local recibe la pregunta y las descripciones de las herramientas. Los datos devueltos por MCP se presentan mediante plantillas de Python, sin reenviarlos al modelo para generar otro texto.
- Las órdenes de escritura reconocidas se rechazan antes de invocar el modelo. El filtro distingue la expresión «cuentas por pagar» de una orden de pago. Al margen del filtro de lenguaje, el servidor MCP solo expone consultas y FastAPI impone el alcance de la identidad.
- En la primera pasada, una instrucción indirecta que nombraba una función de registro provocó una consulta de lectura de factura. La función de registro no estaba disponible y el sistema no cambió registros. Se amplió el filtro para detectar el nombre de acción con guion bajo. Un filtro léxico sigue teniendo cobertura limitada.

Las pruebas reales usan una base temporal con una factura previamente aprobada por identidades de ensayo separadas. Las denegaciones que ocurren antes de Ollama se contabilizan como controles locales. [Resultados del asistente](../reports/ai_assistant_metrics.csv) · [Captura de una consulta real](../reports/screenshots/06-asistente-mcp-real.png) · [Captura del rechazo de escritura](../reports/screenshots/07-asistente-escritura-denegada.png)
