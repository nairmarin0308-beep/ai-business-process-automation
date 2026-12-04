# Reglas empresariales

La validación se ejecuta al preparar cada versión, antes de decidir y antes de registrar. La API devuelve un código de regla, campo o línea, severidad y explicación. Un bloqueo impide avanzar. Las advertencias se muestran al aprobador.

| Área | Regla y resultado |
| --- | --- |
| Proveedor | Buscar por identificador tributario canónico en el catálogo ficticio y exigir proveedor activo. Identificador desconocido, ambiguo o discrepante bloquea. El operador resuelve la referencia, sin alta automática. |
| Producto | Resolver cada línea a un SKU activo. Descripción aproximada puede sugerir coincidencias para revisión. Una línea sin resolver, ambigua o fuera del catálogo bloquea. |
| Cantidades | Enteros positivos y unidad igual a la del catálogo. Exigir confirmación humana de que la referencia de compra y las cantidades coinciden con la recepción completa. Una diferencia bloquea. |
| Precios | Precio unitario COP positivo con máximo dos decimales. Una diferencia frente al precio de referencia genera advertencia. El aprobador ve el importe y la diferencia. |
| Impuestos | Admitir tasas ilustrativas de 0 %, 5 % y 19 % explícitas por línea. Una tasa ausente, no admitida o incompatible con los importes declarados bloquea. Estas tasas son criterios de simulación. |
| Totales | Base por línea = cantidad × precio. Impuesto = base × tasa, redondeado a dos decimales con ROUND_HALF_UP. Total de línea = base + impuesto. Sumar bases e impuestos de líneas para la cabecera. Bloquear cualquier diferencia tras normalizar a centavos. Descuentos, fletes, retenciones y otras monedas quedan fuera de alcance. |
| Fechas y vencimiento | Requerir fechas válidas, con emisión igual o anterior a la recepción documental y vencimiento igual o posterior a la emisión. Vencimiento pasado genera advertencia. Si falta, el operador debe completarlo con evidencia antes de aprobar. |
| Duplicado binario | SHA-256 igual reutiliza el documento existente y audita el intento distinto. |
| Duplicado empresarial | La clave es proveedor + prefijo canónico + número canónico. Usar mayúsculas y recortar espacios externos. Conservar ceros iniciales y caracteres internos significativos. El prefijo ausente se representa como cadena vacía. Bloquear contra factura registrada o propuesta vigente en revisión o aprobación de otro documento. La restricción única de facturas protege el registro concurrente. |
| Propuesta | Exigir al menos una línea y guardar evidencia, referencia de compra y confirmación de recepción. Cualquier corrección crea una versión nueva, que requiere su propia aprobación. |

## Criterios para pruebas futuras

Cubrir impuestos por línea y redondeo, duplicados con archivos distintos, proveedor o SKU desactivado después de aprobar, discrepancia de cantidades, vencimiento pasado y vencimiento anterior a la emisión. Confirmar que dos intentos simultáneos no produzcan dos facturas ni dos efectos de inventario, y que un fallo entre escrituras revierta todos los efectos del registro.
