# Diccionario del corpus de simulación

El generador usa la semilla 314159 y la fecha de corte 2026-12-03 en Bogotá. Todos los nombres, identificadores y domicilios del corpus son ficticios. Los identificadores de proveedor incluyen NIT-FICTICIO y tienen un formato deliberadamente ajeno al fiscal. Los documentos llevan la leyenda DOCUMENTO DE SIMULACIÓN SIN VALIDEZ FISCAL.

## Rutas y formatos

- `data/raw/simulacion/catalogos/` contiene proveedores, productos y evidencia tabular de recepción. Los CSV usan UTF-8, coma como separador y punto decimal.
- `data/raw/simulacion/{pdf,csv,xml}/` contiene tres representaciones de cada uno de los 100 documentos. El nombre `doc-NNN` identifica el caso. El número impreso identifica la factura comercial simulada.
- `data/processed/simulacion/resultados_esperados.json` contiene las etiquetas de evaluación. Mantenerlo fuera del directorio de entrada y del contexto del extractor.

## Catálogos de entrada

| Archivo | Campos |
| --- | --- |
| `proveedores.csv` | `proveedor_id` identificador interno y `nit` identificador tributario ficticio, ambos únicos. `razon_social`, `direccion` y `activo` (True o False). |
| `productos.csv` | `sku` clave única, `nombre`, `categoria`, `unidad` (UND), `precio_referencia_cop` decimal positivo, `existencia_inicial` entera no negativa, `tasa_impuesto_pb` en puntos básicos y `activo`. Las existencias son atributos del conjunto de prueba, sin efectos sobre un registro de inventario. |
| `recepciones.csv` | `referencia_compra` y `linea` identifican un renglón de la recepción ficticia. `sku`, `cantidad_recibida` y `unidad` permiten cotejar la factura. La copia duplicada comparte referencia con el original. |

## Facturas

| Nivel | Campos y significado |
| --- | --- |
| Cabecera | `leyenda`, `comprador`, `nit`, `proveedor`, `direccion`, `prefijo`, `numero`, `referencia_compra`, `emision`, `vencimiento`, `moneda`, `observaciones`, `base_cop`, `impuesto_cop` y `total_cop`. `numero` es texto y conserva los ceros iniciales. Las fechas usan ISO 8601. |
| Detalle | `linea` (entero desde 1), `sku`, `descripcion`, `unidad`, `cantidad`, `precio_unitario_cop`, `tasa_impuesto_pb`, `base_cop`, `impuesto_cop` y `total_linea_cop`. |

Los importes se expresan en COP con dos decimales y se calculan con Decimal y ROUND_HALF_UP. Cada punto básico equivale a 0,01 puntos porcentuales. La cabecera suma importes de las líneas. La conversión a centavos enteros corresponde al diseño de persistencia futuro.

En CSV la cabecera se repite por línea y los importes del detalle se distinguen como `base_linea_cop` e `impuesto_linea_cop`. En XML la raíz es `factura_simulada` y la cabecera y los detalles se agrupan en sus propios elementos. El XML es ilustrativo. El PDF es de una página con texto seleccionable. El vencimiento ausente se ve como celda vacía en CSV, etiqueta omitida en XML y rótulo omitido en PDF.

## Resultados esperados

Cada entrada asocia `documento_id` con los tres archivos, una `extraccion` de referencia con cabecera y líneas, y `validaciones` con código, severidad y campo. En la referencia, una ausencia explícita se representa con null. La extracción de referencia conserva los valores tal como se presentan, incluidos los incorrectos. Las validaciones describen la respuesta esperada ante esos valores. Las etiquetas de seguridad se evalúan aparte.

Para medir exactitud, seleccionar un formato por factura o evaluar cada formato en un lote independiente. Comparar campos normalizados por documento y número de línea. Contar una omisión de un campo presente o una invención de un campo ausente como desacierto. Al medir duplicados, seguir el orden del catálogo de pruebas y establecer el estado previo indicado.
