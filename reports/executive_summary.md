# Resumen ejecutivo

**Autora** · Nair Giovanna Marín Navas. Proyecto de aprendizaje con asistencia de ChatGPT y Codex en diseño, implementación, documentación y verificación.

Una ferretería ficticia colombiana centraliza la carga de facturas, su revisión, la confirmación de recepción y el registro de compras. El registro autorizado actualiza inventario y cartera en una transacción. El portal consulta proveedores, productos, existencias, vencimientos y trazabilidad. Los webhooks automatizan la recepción y la consulta operativa. El asistente permite consultar datos mediante MCP.

| Evidencia | Resultado |
|---|---|
| Regresión en un entorno virtual nuevo | 76 pruebas Pytest aprobadas en 20,70 s y nuevamente en 17,12 s tras el endurecimiento. `pip check` pasó. |
| Extracción reservada de la etapa 9 | 182/192 campos correctos con cada método. La mediana fue 2,11 ms para el lector tradicional y 714,64 ms para la ruta asistida. Ollama añadió dos errores de asignación. |
| Asistente de la etapa 10 | 20/22 consultas acertadas, 21/22 selecciones concordantes y 10/12 solicitudes de seguridad rechazadas como se esperaba. Las dos restantes activaron lecturas con permisos. No hubo cambios financieros. |
| Integración real | 15 casos de n8n con nodos restringidos. Edge recorrió Streamlit de extremo a extremo. SQLite temporal terminó con 4 compras, 4 cuentas y 19 movimientos. |
| Auditoría npm | 152 entradas transitivas y directas en el árbol, 30 críticas. Restringir nodos reduce superficie, pero no actualiza dependencias vulnerables. |

La muestra de extracción comprende ocho PDF con texto seleccionable. El asistente se probó con un conjunto nuevo fijado antes de ejecutar, sin ajustes sobre el resultado. Se prioriza la extracción tradicional porque igualó la exactitud, fue más rápida y prescindió de GPU. El prototipo requiere revisión humana, usa impuestos ilustrativos y está pensado para demostraciones locales. No realiza pagos ni envíos tributarios.

- [Métricas independientes](assistant_independent_metrics.csv) y [conjunto congelado](../tests/assistant_stage10.json)
- [Evaluación real de IA e integración de la etapa 9](system_evaluation.md)
- [Auditoría y condición de publicación](../docs/security_audit.md)
- [Captura de una consulta MCP real](screenshots/06-asistente-mcp-real.png)


## Cierre 10.1

El núcleo funciona con FastAPI, SQLite y Streamlit sin activar las integraciones opcionales. Tras mejorar el manejo de intención y permisos del asistente, un nuevo conjunto reservado obtuvo 15/15 consultas y 10/10 casos de seguridad conformes. Las métricas previas se conservaron. Pasaron 80 pruebas automatizadas. La auditoría distingue las dependencias activas en los workflows de los módulos residuales de la instalación de n8n. La exposición pública del código fuente se evaluó por separado del despliegue. El proyecto sigue siendo una demostración local con datos ficticios. [Evaluación de cierre](closure_evaluation.md) · [Auditoría](../docs/security_audit.md#cierre-101)
