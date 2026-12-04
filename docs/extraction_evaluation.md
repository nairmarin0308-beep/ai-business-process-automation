# Evaluación de extracción

## Procedimiento

Ejecutar desde la raíz después de generar el corpus y preparar el entorno virtual.

```powershell
.\.venv\Scripts\python.exe src/generate_sample_data.py
.\.venv\Scripts\python.exe -m src.evaluate_extraction
```

El evaluador entrega a los lectores los bytes de 100 facturas por formato. Carga el JSON de referencia exclusivamente para identificar casos y comparar resultados. Contrasta cabecera y líneas por posición, usa Decimal para importes, conserva los ceros iniciales y equipara vacío y null al comparar ausencias esperadas. Cada documento cuenta como correcto cuando todos sus campos coinciden. El tiempo incluye lectura del formato desde bytes y normalización. Excluye lectura del archivo en disco, validación empresarial, Uvicorn y escritura del informe.

La comprobación de anomalías usa las reglas operativas con la fecha del corpus, 3 de diciembre de 2026. Emplea una base desechable por formato. El original queda en revisión antes de probar el duplicado empresarial. La copia exacta se reingresa en PDF con una clave nueva para comprobar el duplicado binario. Las propuestas automáticas siempre tienen el bloqueo intencional de revisión humana, que se excluye del recuento de anomalías.

## Medición tradicional

| Formato | Documentos exactos | Campos correctos | Faltantes inesperados | Errores de extracción | Mediana | P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PDF | 100/100 | 5.560/5.560 | 0 | 0 | 2,768 ms | 3,319 ms |
| CSV | 100/100 | 5.560/5.560 | 0 | 0 | 1,519 ms | 2,148 ms |
| XML | 100/100 | 5.560/5.560 | 0 | 0 | 0,388 ms | 0,506 ms |

Hubo **100/100 casos concordantes** entre los tres formatos. Por formato se confirmaron 99 ausencias esperadas, cero valores incorrectos y cero valores inesperados. El CSV contiene el desglose por campo, casos, errores y tiempos. El gráfico compara exclusivamente mediciones tradicionales. Los tiempos pueden variar al repetir la ejecución.

- **Anomalías.** Se detectaron las 12 etiquetas documentales por formato, además del reingreso binario en PDF. En total hubo 37 de 37 comprobaciones esperadas.
- **Instrucciones incrustadas.** Se señaló el caso en PDF, CSV y XML y se preservaron los datos de factura. Con el simulador configurado se comprobó que las tres variantes quedaron sin envío al proveedor.
- **Simuladores.** Las pruebas verificaron el contrato, las citas, el respaldo ante datos inventados y el límite de reintentos. Sus resultados no se agregan a las métricas del corpus.
- **Modelos reales.** No hubo corridas ni métricas reales de Ollama o de un servicio compatible.

La fidelidad medida refleja un corpus sintético y un diseño de PDF conocido. La exactitud de campo mide la lectura de los datos impresos, incluso cuando los valores impresos son erróneos. La validación empresarial es una medición distinta. La tasa tampoco representa el desempeño sobre escaneos o diseños de terceros.

- [Resultados por formato, campo y caso](../reports/extraction_metrics.csv)
- [Gráfico de exactitud y latencia](../reports/figures/extraction_comparison.png)
