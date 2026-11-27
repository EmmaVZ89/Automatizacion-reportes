# Regresión contra el legado

## 2026.11.20.3 — Operaciones enteras en facturas

Comparación con `herramientas/regresion_facturas.py` sobre 17 PDF reales de una página
(8 con SubTotal y 9 con TOTAL). SHA-256 abreviados: `adf7ab7e`, `950af439`, `b1218696`,
`e89d192b`, `bfd08654`, `be4158be`, `3f41151b`, `20086910`, `ecb5391d`, `5a59b488`,
`43b28677`, `2e035315`, `134e5cc1`, `a44bab4b`, `716ff90f`, `daa044b6`, `3aed2a0d`.
Las 17 fechas coinciden con el legado. El legado no identifica los conceptos por exigir
operaciones con barra; el lector corregido reconoce la operación entera y obtiene un
concepto por comprobante. La descarga simulada copia los 17 PDF en sus carpetas por concepto,
sin errores ni archivos en Para revisar. **SIN DIFERENCIAS NO EXPLICADAS**.
Se conservan las pruebas anteriores de operaciones con barra, múltiples conceptos,
facturas A/B, varias páginas y ausencia del rótulo de cierre.

Cada motor nuevo se comparó con el script original (`legado/`) sobre los archivos reales de un cierre, con
`herramientas/regresion_legado.py`. Se registran los archivos por SHA-256 y cantidad de filas, nunca importes.
Un cambio en un motor exige repetir su fila. La Descarga de facturas se compara con
`herramientas/regresion_facturas.py` sobre PDF reales: se anotan el SHA-256 abreviado y las hojas de cada PDF, nunca
conceptos ni importes. Desde la 1.5, la Conciliación general se compara contra el legado con las diferencias explicadas por sus cambios acordados (ver `docs/reglas/conciliacion_general.md`).

| Fecha | Reporte | Entradas (nombre · SHA-256 abreviado · filas) | Parámetros | Legado | Nuevo | Resultado |
|---|---|---|---|---|---|---|
| 2026-10-31 | Conciliación general | SGA histórico `df3cd5b4…` (451.026 líneas) · ERP transacciones `94b8f47f…` | alcance abiertos, corte 2026-10-31, defaults | 83 s | 87 s | **SIN DIFERENCIAS** (CSV byte a byte, Resumen.json, XLSX 2 hojas / 234.519 filas celda a celda) |
| 2026-10-31 | Controles SGA | SGA histórico `5bf2961b…` (451.026 líneas) | corte 2026-10-31, 6 libros, defaults | 139 s | 152 s | **SIN DIFERENCIAS** (6 XLSX / 11 solapas / 678.207 celdas y 46.954 celdas resaltadas, reglas_propuestas.json, ejecucion.json) |
| 2026-10-31 | Control de Mora | Saldo de comprobación `949053a6…` · SGA histórico `86c8bece…` | defaults | 101 s | 103 s | **SIN DIFERENCIAS** (3 CSV byte a byte, PROCESO_COMPLETO.txt) |
| 2026-10-31 | Control de cheques | Cheques SGA `27511e0b…` (76.450 filas) · Tesorería ERP `262292f1…` (82.125 filas) | defaults | 11 s | 12 s | **SIN DIFERENCIAS** (CSV byte a byte; Resumen.txt salvo las líneas de ruta) |
| 2026-10-31 | Conciliación general **1.5** | Mismos archivos que la fila de la 1.4 | alcance abiertos, corte 2026-10-31, defaults | 83 s | 87 s | **SIN DIFERENCIAS NO EXPLICADAS** contra el legado 1.4 (`herramientas/cambios_conciliacion.py`): 146.904 pasan a COINCIDE y 62 a DIFERENCIA por la regla de abiertos; 2 pendientes de FI-P en fila propia (con su DIFERENCIA); Tipo por comprobante principal en 9.081 subrecibos (RC-X 8.977, RC-R 103, RC-O 1); 3 detalles suman el principal de SGA. Totales, cobertura, alertas y fuentes iguales al legado; el Excel coincide con el CSV |
| 2026-10-31 | Descarga de facturas | — (no hay regresión posible sin SharePoint) | — | — | — | Verificado con dobles: `cargar_listados` idéntico al legado sobre fixtures; clasificación de PDF sintéticos; venv real creado con el BAT y tests en verde |
| 2026-11-01 | Control de cheques (Fecha, Fecha de depósito, Pedido a sistemas) | Mismos archivos que la fila del 31/10 | defaults | 12 s | 12 s | **SIN DIFERENCIAS** comparando el CSV sin las dos columnas nuevas (el legado no las tiene). Los archivos de octubre no traen *Fecha de depósito*: la columna sale vacía y el registro lo avisa; *Fecha* sale en las 3 filas a revisar; Pedido a sistemas: 1 fila |
| 2026-11-01 | Controles SGA (servicios por mes, origen de netos) | Mismo histórico que la fila del 31/10 | corte 2026-10-31, 6 libros, defaults | 143 s | 158 s | **SIN DIFERENCIAS** en los otros cinco libros. Servicios: cada fila del legado (Año en curso + Histórico) aparece una sola vez en las solapas nuevas, y las únicas filas de más están en No exigibles (las que el legado dejaba fuera). Solapas: Mes en curso 15, Histórico 703, No exigibles 306. Repetida con el orden final de solapas (Mes en curso / No exigibles / Histórico): **SIN DIFERENCIAS**, 142 s / 154 s |
| 2026-11-01 | Conciliación general 1.5 + Fecha SGA / Fecha ERP | Mismos archivos que la fila de la 1.4 | alcance abiertos, corte 2026-10-31, defaults | 84 s | 95 s | **SIN DIFERENCIAS NO EXPLICADAS** contra el legado 1.4, con los mismos cambios explicados de la 1.5; las dos columnas nuevas se comparan aparte (el legado no las tiene). 234.520 comprobantes: 234.486 con Fecha SGA, 87.552 con Fecha ERP, 87.518 con las dos y 27 con fechas distintas (se pintan en la grilla); ninguno sin fecha en el sistema donde está |
| 2026-11-01 | Conciliación general por fondo (Liquidación y controles de fondo del ERP) | Mismos archivos que la fila de la 1.4 (Fondo General) | alcance abiertos, corte 2026-10-31, fondo General | 86 s | 99 s | **SIN DIFERENCIAS NO EXPLICADAS** contra el legado 1.4, con los mismos cambios explicados de la 1.5. FERF Prov. Santa Fe (sin legado para comparar): mismo histórico (339 filas del fondo) y ERP de Santa Fe (1.065 filas, 480 de tipo Liquidación); con alcance completo, 593 comprobantes, 227 COINCIDE y 1 DIFERENCIA; las 339 y las 1.065 filas entran una sola vez |
| 2026-11-02 | Conciliación general: hojas de continuación y detalle de la lectura | Mismos archivos que la fila de la 1.4 | alcance abiertos, corte 2026-10-31, fondo General | 92 s | 110 s | **SIN DIFERENCIAS NO EXPLICADAS** contra el legado 1.4, con los mismos cambios explicados de la 1.5. Los 234.520 comprobantes entran en una solapa: el Excel sigue con Resumen y Conciliación general, y coincide con el CSV. Las hojas de continuación se prueban con el límite achicado (tests) y con datos inventados de más de 1.048.575 comprobantes |
| 2026-11-03 | Descarga de facturas: concepto hasta `Subtotal:` o `Total:` y carpetas por concepto | 2 PDF reales de la corrida del 02/11, una página cada uno: factura B `b9c8acbf…` y factura A `126a95a0…` del mismo concepto | — | — | — | `read_pdf` contra el legado (`facturas.py` v5): **misma fecha en los dos**; la A con el mismo concepto; la B con la diferencia explicada (sin `Subtotal:` en la página, el legado se llevaba el importe en letras; ahora corta en `TOTAL:` y queda el mismo concepto que la A). Motor con el navegador simulado sobre esos dos PDF: los dos en `<destino>/<concepto>/`, sin carpeta del mes. Sin ningún rótulo, `Para revisar` (test) |
| 2026-11-03 | Descarga de facturas: facturas de varias páginas (2026.11.03.2) | 3 PDF reales: factura A de 2 páginas `3af63f5e…` (11 ítems del mismo concepto; `SubTotal:` y `TOTAL:` en la página 2), más la B `b9c8acbf…` y la A `126a95a0…` de la fila anterior | — | — | — | `read_pdf` contra el legado (`facturas.py` v5): **misma fecha en los tres**; la A de 2 páginas y la A de una página con el mismo concepto que el legado (la 2026.11.03 dejaba la de 2 páginas sin concepto); la B con la diferencia explicada de la fila anterior. Motor con el navegador simulado sobre los tres PDF: los tres en `<destino>/<concepto>/`, ninguno en `Para revisar`. Dos páginas sin ningún rótulo, `Para revisar` (test) |

Tiempos medidos en la PC de desarrollo (Python 3.14). Los dorados sintéticos de cada motor están en
`tests/dorados/<reporte>/` y se verifican en cada corrida de la suite.
