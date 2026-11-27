# Casos de corrección

La preparación de casos y originales reutiliza una copia de consulta del archivo de entrada. La primera selección prepara esa copia; las siguientes recuperan las líneas necesarias sin leer nuevamente todo el Excel. Se conservan las facturas, sus imputaciones, los valores y los estilos. Un cambio en la entrada invalida la copia automáticamente.

`app/casos.py` guarda metadatos en `datos/casos.json` mediante Almacen (escritura
atómica y respaldos) y los adjuntos en `datos/casos/<id>/<id-adjunto>`. Los identificadores
son aleatorios; los nombres visibles se sanean y nunca se usan como rutas.

Dominio crea una instancia de Casos. La API aplica la misma autenticación y protección
de origen que las demás rutas. GET/POST /api/casos, GET/PATCH /api/casos/<id>,
POST /api/casos/<id>/origenes y POST/GET de adjuntos permiten la gestión local. No hay
integración de escritura con servicios externos.

Las ediciones requieren la versión vigente. Las operaciones se serializan y no alteran
la copia en memoria si falla la escritura. Cada modificación registra sus valores nuevos
y fecha; la creación registra los valores iniciales. Los orígenes son copias inmutables
de la tabla y de las filas expresamente seleccionadas, no una lectura en vivo. Agregar
resultados no reemplaza los antecedentes. Los casos no se eliminan con cierres o
ejecuciones ni se incluyen en el ZIP de exportación de un cierre.

No se modifica la matemática de los controles. Validaciones y estados se documentan en
LEEME. Pruebas: tests/test_casos.py, incluida persistencia, concurrencia, duplicados,
reglas de cierre, adjuntos, autenticación y conservación tras borrar una ejecución.


## Registrar un pedido ya enviado

Después de analizar el archivo y cargar el pedido en la mesa de ayuda, abrí Casos y
elegí Registrar pedido enviado. Completá el título, el N.º de InvGate, la fecha de envío,
el mensaje exacto y el archivo que enviaste (hasta 10 MB). El enlace del ticket es opcional.
Los tres elementos se guardan juntos: si no se puede guardar el archivo o el historial,
no queda un pedido incompleto. La ficha conserva una constancia original con número,
fecha, mensaje y descarga del archivo; el seguimiento posterior se guarda por separado.
El mensaje mantiene sus saltos de línea y espacios. Los borradores siguen disponibles.


## Creación únicamente desde Casos (27/11/2026)

Resultados, Mi cierre, fichas, originales y exportación no ofrecen Crear caso, Generar caso ni Vincular a un caso. La usuaria descarga y analiza el Excel; desde Casos puede Crear borrador o Registrar pedido enviado, adjuntar su archivo y guardar el mensaje y el número de ticket. Los casos, adjuntos y referencias existentes se conservan. Las rutas de preparación anteriores permanecen disponibles internamente, sin botones en los espacios de trabajo.

## Respaldo de la cuenta corriente original

Los casos creados con facturas seleccionadas en Controles SGA guardan además
`Cuenta_corriente_original.xlsx`: sólo las facturas tildadas y todas sus imputaciones,
identificadas por fondo, empresa y factura. Los controles por aporte identifican primero
las facturas del aporte elegido. Nunca se exporta toda la cuenta corriente de una empresa
por faltar un identificador. Se conserva el orden dentro de cada tramo, las columnas,
los valores, los formatos numéricos y los estilos de las celdas originales; no se agregan
resaltados ni se completan importes. Cada tramo va en una hoja, con encabezado original.
La hoja Referencia del origen indica archivo, hoja y filas de entrada.

El respaldo es un adjunto independiente del Excel de diferencias o del archivo editado;
persiste aunque luego se limpie la ejecución. En los casos anteriores que guardaron
filas seleccionadas de SGA, Guardar extracto original permite obtenerlo mientras estén
disponibles los archivos de entrada. Si falta la fuente o un comprobante no coincide,
se informa el problema y no se guarda un extracto parcial. No se reconstruye desde los
valores de la tabla de resultados. Los casos sin selección o de reportes que no usan
la cuenta corriente de SGA no generan este archivo automáticamente.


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


## Buscar casos por comprobante e identificar el análisis (27/11/2026)

Historial de casos incluye una fila por combinación comprobante, CUIT y razón social guardada en el caso. El N.º de caso es el ticket de InvGate; sin ticket se indica Sin N.º todavía. La búsqueda incluye estos campos, título y detalle, y cada encabezado permite elegir valores o vacíos. Los filtros se combinan sobre la misma fila, evitando mezclar comprobantes de distintos socios dentro de un lote. Se usan las copias seleccionadas guardadas; en un pedido manual sin selección se lee el Excel adjunto, fuera del candado, y se reutiliza un resumen en memoria por archivo. Si el respaldo no informa esos campos se muestra un guion. Las filas, mensajes y archivos originales no se alteran.

Mi cierre presenta y permite buscar la observación personal del resultado. Una factura presente que estaba Sin analizar pasa a En análisis si tiene esa observación. No se reemplazan los estados posteriores ni las notas adicionales de seguimiento. Las diferencias desaparecidas continúan pendientes de validar.
