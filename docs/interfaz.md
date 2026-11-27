# Interfaz (`app/web/`)

Cómo está armada la pantalla y las prácticas que se siguen al cambiarla. La usan personas administrativas no
técnicas: cada decisión de pantalla se toma pensando en ellas. Lo que dice "lo controla un test" está en
`tests/test_web_estatico.py` y no se negocia.

## Cómo está armada

- `index.html`, `estilos.css` y `app.js`. JS vainilla, sin build. Todo se construye con `el()`.
- Configuración es una ventana (`abrirConfiguracion(seccion)`; `#/configuracion` la abre sobre Inicio).
- El encabezado fijo del reporte, achicado, conserva su alto con margen (`fijarCabecera`): si la página se acortara,
  el navegador corregiría el desplazamiento y la pantalla temblaría.
- Dos temas por variables CSS (`[data-tema]`), **claro por defecto**. El azul principal se acompaña con menta y arena.
- Roboto se sirve desde la carpeta web con su licencia OFL. Los títulos usan TT Norms si está instalada en la PC,
  y Roboto en las demás. La herramienta conserva su ícono de calendario propio.
- Íconos: sprite SVG en `index.html` (`icono('i-…')`), nunca imágenes ni fuentes externas.

- El PDF para auditoría comparte la selección del Excel. Abre una vista de impresión con hojas A4
  horizontales, encabezados de tabla repetidos y numeración. Las tablas anchas se dividen en bloques
  de columnas unidos por el número de fila. Si la selección supera 2.000 filas, se pide acotarla.

## Piezas comunes

Se usan éstas; no se arma otra versión de lo mismo.

- `dialogo()`: confirmaciones con tono. Las clases de tono llevan prefijo (`tono-aviso`): no reusar nombres de clase
  de otros componentes (`.aviso` es la notificación).
- `abrirModal()`, `abrirMenu()` / `botonMenu()`.
- `aviso()`: avisos con barra de tiempo.
- `abrirAyuda(clave)`: cajón de ayuda (`AYUDA_PASOS`, `AYUDA_GENERAL`). `bienvenida()`: guía de inicio
  (`configuracion.bienvenida` recuerda que ya se vio).
- `tareas`: visor de tareas. **Todo lo que tarda** pasa por `tareas.correr({clave, titulo})`, que avisa si la misma
  clave ya está en curso; las descargas, por `descargar(ruta, titulo)`. Los reportes y el Excel de origen llegan por
  los eventos `trabajo` y `origen`.
- `btn()`: si su acción devuelve una promesa, el botón se marca solo como ocupado.
- `enSilencio()`: los redibujos que llegan por eventos van sin animaciones de entrada.

## Lo que no se negocia

- Nada de `innerHTML`, `eval` ni recursos externos (CSP `default-src 'self'`). Lo controla un test.
- Todo color es una variable definida en los dos temas, y cada par texto/fondo nuevo se agrega a la lista de
  `test_contraste_minimo_en_los_pares_declarados` (contraste ≥ 4,5:1). Lo controlan dos tests.
- Lenguaje llano. Prohibidas en pantalla: token, JSON, sqlite, puerto, servidor, subproceso, API, backend, endpoint,
  stdout, localhost, debug. Lo controla un test.
- Las animaciones van siempre, también con "reducir movimiento" del sistema: es una decisión del dueño del
  repositorio. Lo controla un test.
- Sin saltos de maquetado (abajo). Lo controla un test.

## Sin saltos de maquetado

Un cambio de tabla, de filtro o de paso no puede mover lo que está alrededor.

- Un bloque que se vuelve a armar con datos que llegan después conserva su alto (`conservarAlto`, lo usa `grilla`).
- La vista toma su ancho al pintarse (`pantallaNueva`), no al cambiar la dirección.
- `html` reserva la barra de desplazamiento (`scrollbar-gutter: stable`).
- La grilla tiene alto fijo; también Configuración y la vista previa de Nuevo cierre.
- Los estados elegidos no cambian el grosor de letra: la tabla elegida se marca con una barrita, no en negrita.
- Los `<details>` se animan con `::details-content` e `interpolate-size`; los avisos entran y salen animando el alto.
- Para medir: un PerformanceObserver de `layout-shift` en Playwright, con la herramienta abierta sobre datos de
  prueba (ver "Cómo probar"). `test_sin_saltos_al_cambiar_de_contenido` fija los arreglos.

## Criterios de pantalla

Decisiones tomadas con quien usa la herramienta; un cambio que las contradiga se consulta antes.

- **Columnas estables.** Una tabla tiene las mismas columnas todos los meses, y no hay columnas que cambien de
  contenido según el caso: así los filtros y el Excel no cambian de lugar. Por eso la conciliación tiene siempre
  *Fecha SGA* y *Fecha ERP*, en lugar de una sola fecha (01/11/2026).
- **Se valida donde se elige.** El aviso va en el paso donde se toma la decisión, con la salida a mano. El fondo de
  riesgo se elige en Opciones: ahí se avisa si el ERP es de otro fondo, se ofrece "Usar <ese fondo>" o "Elegir otro
  ERP" y no se deja correr; Archivos sólo muestra el fondo como dato (01/11/2026).
- **Filtros de encabezado como en Excel**, en todas las columnas: en texto, la lista de valores con búsqueda (hasta
  2.000), recalculada con los demás filtros; en importes, condiciones (distinto de cero, igual, mayor, menor, entre).
- **Errores**: dicen qué pasó y qué hacer, en la voz de la herramienta, sin trazas (la traza va al registro).
- **Una acción se llama igual** en todas las pantallas donde aparece (por ejemplo, "Descargar el registro" en
  Ejecución y en Historial).
- **Esqueletos de carga**: todavía no. Si se agregan, sólo donde la carga real pase ~200 ms (primera apertura de una
  tabla grande, entrada a Resultados de una corrida pesada, lista de valores del filtro, cuenta de filas de
  Exportar): aparecen con 200 ms de demora, duran al menos 300 ms y tienen las medidas del contenido final. Antes se
  miden los tiempos con datos reales (pendiente del 01/11/2026).

## Cómo probar

- Nunca con los datos reales: `REPORTES_DATOS=<carpeta temporal> py -m app.arranque --consola --puerto 7319 --sin-navegador`
  y la URL con token que imprime. Al terminar se apaga (`POST /api/cerrar` o matando el proceso): no quedan
  herramientas abiertas.
- Las pantallas se revisan con Playwright sin ventana (capturas y mediciones) contra esa instancia.
- Un cambio que afecte volumen (grilla, filtros, exportación) se prueba con datos sintéticos grandes y se miden los
  tiempos. Referencia del 02/11/2026, con 1.060.000 comprobantes (ERP en tres tramos): la primera página de la
  grilla sale al instante, la grilla filtrada en *Para revisar* en 0,5 s y la lista de valores de un filtro en 0,8 s.


## Exportación independiente de resultados

El botón “Exportar este resultado” de la tabla abre opciones exclusivas de esa tabla,
sin cambiar de resultado ni elegirlo en una lista general. Permite usar los filtros
actuales, elegir todas las filas u otros criterios, filtrar por revisión y observaciones,
y seleccionar las columnas visibles o todas para Excel y PDF. “Descargar resultado
completo” descarga sólo esa tabla con toda la revisión, sin los filtros. El pedido para
Sistemas aparece únicamente en Netos e impuestos MORA y conserva el alcance de todos
los casos de Mora de la ejecución. Las opciones de cada apertura son independientes.

El paso Exportar conserva las acciones generales: libros completos, versión final,
nueva versión y exportación del cierre. La marca final sigue siendo de la ejecución.


## Casos de corrección

Casos tiene una sección propia, separada del historial de ejecuciones. La creación
y el registro se realizan únicamente allí. La ficha mantiene envío, respuesta,
validación, adjuntos e historial. No se cambia automáticamente la revisión de las filas
ni se cierra un caso porque una corrida nueva ya no muestre una diferencia.

Los casos usan los estilos comunes y los colores de las celdas observadas de ambos temas.
Las filas guardadas se muestran bajo demanda; los listados no devuelven las copias de
filas ni el historial completo. Una edición con una versión anterior se rechaza para
evitar que una pestaña pise los cambios de otra. Los adjuntos son descargas privadas.


## Casos desde su propia solapa

La creación y el registro de pedidos se realizan únicamente desde Casos, con Crear borrador o Registrar pedido enviado. Allí se guardan el mensaje, el archivo y el número de ticket. Resultados y Mi cierre conservan las herramientas de revisión, observaciones, originales y exportación; no incluyen acciones de crear, generar ni vincular casos. Los casos existentes siguen disponibles con sus archivos y referencias.

### Extracto original de los casos

En los casos anteriores con facturas seleccionadas en Controles SGA, quedó guardado
un Excel con las líneas originales de esas facturas y sus imputaciones. Se conservan
las columnas, los valores y los formatos de las celdas, sin agregar resaltados ni
correcciones. La hoja Referencia del origen identifica el archivo, la hoja y las filas
originales. En Casos, usá Descargar extracto original para enviarlo a Sistemas.
Para un caso anterior que tenga filas seleccionadas, Guardar extracto original agrega
este respaldo mientras siga disponible la cuenta corriente de entrada. No incluye la
cuenta corriente completa de la empresa. El archivo guardado permanece aunque después
se limpie la ejecución.


### Ver los originales antes de crear un caso

En Resultados, el botón Ver de la columna Origen abre el detalle original de esa fila.
También podés tildar varias filas, incluso de distintas páginas, y tocar Ver origen.
La ventana muestra las diferencias seleccionadas y permite recorrer los originales de
SGA y ERP por archivo, con páginas de 100 líneas, y descargar el respaldo.
La selección no cambia al recorrer el detalle. Se conserva en el caso una copia del
respaldo mostrado; los datos y formatos de las celdas originales no se corrigen.

En Conciliación general se usa la trazabilidad de la corrida para identificar los
registros de SGA y ERP. Las facturas identificadas en SGA se amplían a sus imputaciones,
incluso en otros tramos, sin mezclar fondo ni empresa. Las diferencias sólo de ERP
muestran sus registros de ERP, sin inventar una factura de SGA. En Controles SGA se
mantiene la misma identificación por fondo, empresa y factura, o por aporte cuando
corresponde. En cheques se muestran los registros de los ID seleccionados de ambos
sistemas, conservando los duplicados que existan en el origen. En Mora, las tablas de
respaldo permiten seleccionar líneas individuales; al seleccionar un total se muestra
el respaldo completo que forma ese saldo, con un aviso en pantalla. Los resúmenes sin
comprobantes individuales no se convierten en diferencias ni generan facturas ficticias.

Si faltan archivos o trazabilidad se solicita volver a ejecutar el control. No se guarda
un respaldo parcial. Los casos anteriores con filas seleccionadas también permiten
Guardar extracto original si conservan el origen. Esta función no modifica los cálculos
ni las reglas de conciliación de los motores.


### Editar observaciones dentro de la fila

La columna de observaciones de todos los controles permite Agregar o Editar la nota
sin salir de la fila. También se puede tocar el texto. Guardar confirma el cambio y
Cancelar conserva el texto anterior. Enter guarda, Mayús+Enter agrega un salto de línea
y Esc cancela. Para borrar una observación, dejá el campo vacío y guardá. El límite es
2.000 caracteres; si falla el guardado, el borrador permanece para reintentarlo.

La edición individual no marca la fila como revisada, no altera las casillas tildadas
ni reemplaza las notas generadas por el control. Las tablas informativas también admiten
observaciones, sin sumarlas a la revisión. Sus notas se incluyen en Excel y PDF cuando
existen, sin agregar una columna de estado de revisión. Las notas de la corrida siguen
separadas bajo Observaciones y las notas personales bajo Observación de la revisión,
cuando el resultado ya trae una columna Observaciones.


## Mi cierre: trabajo diario y recuperación (2026-11-27)

Mi cierre reúne las diferencias de la última corrida válida de cada control, tabla y
fondo. Un borrador o una corrida fallida no reemplaza el último resultado operativo.
Permite buscar por comprobante, cliente, responsable o ticket, filtrar por control,
estado y comparación, y recorrer páginas de hasta 100 pendientes. Los estados son
Sin analizar, En análisis, Enviado, Esperando respuesta, Pendiente de validar, Validado
y No corresponde. La ficha guarda notas del seguimiento, próxima acción, responsable
y evidencia de validación, con control de ediciones simultáneas e historial.

La comparación usa la clave de negocio de cada control, dentro del mismo cierre y
fondo. Distingue nuevas, persistentes, reaparecidas y diferencias que dejaron de
aparecer. Las desaparecidas permanecen pendientes de validar aunque se ejecuten más
versiones. Validar exige dejar constancia de la revisión; no corresponde exige un motivo.
Una diferencia modificada requiere nuevo análisis. Una validación de una diferencia
que aún persiste se vuelve a revisar si cambia la corrida. No se cierra un caso ni se
modifican los cálculos por el solo hecho de desaparecer una diferencia.

Se avisa si un mismo comprobante aparece con clientes distintos. El aviso solicita
revisar la identificación: no afirma que sea un error ni compensa importes entre
clientes. También se mantienen los motivos y las marcas del control original.

La ficha muestra comprobante, cliente, saldos y motivo, con tres solapas: Movimientos,
Mi análisis y Caso a Sistemas. Movimientos presenta fecha, comprobante, concepto/estado
e importe; los originales completos y su descarga siguen disponibles. Las notas de
seguimiento son independientes de las observaciones editables de la tabla. Las versiones
históricas se identifican y la validación se realiza sobre el resultado operativo.

Los casos se vinculan por cierre, fondo, control y clave de negocio, incluso si cambia
la posición de la fila en una nueva versión. Se muestran el ticket, el estado y los días
desde el registro o envío. Crear un pedido sobre un comprobante/control que ya tiene
un caso abierto remite al caso existente, en vez de duplicarlo. Un caso cerrado o que
no corresponde no impide documentar un pedido nuevo. La conexión con InvGate sigue
siendo manual: el sistema no envía pedidos ni consulta estados externos.

Actualizar archivos crea una nueva versión. Reemplazar guarda primero una copia del
cierre, selecciona el archivo nuevo sólo si corresponde a la entrada y conserva el
archivo original para las versiones anteriores. Vaciar archivos y versiones también
crea primero una copia verificada. Si la copia falla, no se vacía el cierre. Restaurar
recupera los archivos, las versiones, la revisión y el análisis del cierre; antes guarda
el estado actual. Los casos y adjuntos actuales no se reemplazan. Las copias se guardan
en datos/respaldos y se pueden descargar. Antes de borrar una versión desde Historial
se guarda también una copia del cierre.

Configuración > Mi cierre permite desactivar la vista nueva y volver a la vista clásica,
sin borrar análisis ni casos. El seguimiento usa seguimiento_cierre.json y un índice
reconstruible en datos/mesa_cierre; los resultados originales conservan su formato.
Las copias del programa anterior se pueden verificar y restaurar con
herramientas/restaurar_programa.py. La restauración del programa requiere cerrar la
herramienta, guarda el programa actual y no reemplaza los datos ni los casos.


## Identificar y copiar comprobantes (27/11/2026)

Los comprobantes de Resultados ofrecen un botón Copiar, sin alterar su texto, el filtro ni la selección de filas. Mi observación distingue las notas personales de Observaciones del sistema; permite filtrar valores, vacíos y no vacíos desde el encabezado y buscar sólo en las notas. El lápiz sin texto abre la edición en línea y mantiene una descripción accesible.

El botón de copia también acompaña CUIT y razón social o nombre del socio en Resultados. Copia el valor completo tal como aparece, conserva ceros iniciales y no se muestra en celdas vacías.


## Buscar casos por comprobante e identificar el análisis (27/11/2026)

Historial de casos incluye una fila por combinación comprobante, CUIT y razón social guardada en el caso. El N.º de caso es el ticket de InvGate; sin ticket se indica Sin N.º todavía. La búsqueda incluye estos campos, título y detalle, y cada encabezado permite elegir valores o vacíos. Los filtros se combinan sobre la misma fila, evitando mezclar comprobantes de distintos socios dentro de un lote. Se usan las copias seleccionadas guardadas; en un pedido manual sin selección se lee el Excel adjunto, fuera del candado, y se reutiliza un resumen en memoria por archivo. Si el respaldo no informa esos campos se muestra un guion. Las filas, mensajes y archivos originales no se alteran.

Mi cierre presenta y permite buscar la observación personal del resultado. Una factura presente que estaba Sin analizar pasa a En análisis si tiene esa observación. No se reemplazan los estados posteriores ni las notas adicionales de seguimiento. Las diferencias desaparecidas continúan pendientes de validar.


## Cuadros de estado de Mi cierre (27/11/2026)

Son botones accesibles, con foco visible y estado presionado. Tocar un cuadro filtra por ese estado, conserva búsqueda/control/comparación, vuelve a la primera página y sincroniza el selector. Tocar el mismo cuadro otra vez vuelve a Pendientes. Los contadores se actualizan sin reconstruir los botones, para conservar el foco y el tamaño.


## Espacio de trabajo e historial de análisis (27/11/2026)

Resultados muestra un resumen. Mi cierre reutiliza la tabla original y permite analizar, editar Mi observación, revisar u omitir filas, ver originales y exportar. Los casos se crean y registran desde su propia solapa. El estado del análisis, la comparación y la búsqueda de arriba se aplican también al filtro de columnas y a la exportación de la vista. Resultado completo permite consultar todas las tablas del control, incluidas las informativas. Más acciones ofrece exportación completa, resultado final y traslado de la revisión anterior.

Guardar análisis registra una etapa con nombre y comentario: Preanálisis, Cierre o Seguimiento. Crea primero un respaldo verificado y guarda una copia de las observaciones, revisión, seguimiento y casos de ese momento. Si falla el respaldo no registra una etapa. El trabajo puede continuar; cada etapa anterior queda de sólo lectura, con búsqueda y descarga en Excel, además de su respaldo recuperable. Abrir el historial no restaura ni pisa el cierre actual. La revisión de una fila y el estado del análisis siguen siendo datos distintos; una observación personal o una fila revisada implican En análisis mientras no exista un estado posterior. La vista clásica conserva las pantallas anteriores.
