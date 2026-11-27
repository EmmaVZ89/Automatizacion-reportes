# Servidor y procesos (`app/*.py`, `app/reportes/_comun/`, `herramientas/`)

Prácticas para cambiar lo que corre detrás de la pantalla. El mapa de módulos está en "Arquitectura" de `AGENTS.md`;
los motores de cada reporte tienen sus reglas en `docs/reglas/<reporte>.md`.

## Reportes en subproceso

- Cada corrida es `python -I app/reportes/<reporte>/ejecutar.py --trabajo <carpeta>`. Habla por líneas JSON en la
  salida estándar (`_comun/protocolo.py`: `log`, `paso`, `progreso`, `tabla`, `esperar`, `resumen`, `error`). Lo que
  imprime y no es JSON queda como log: para avisarle algo a la pantalla, se usa el protocolo.
- El subproceso recibe sus archivos por `entradas.json` y sus opciones por `parametros.json`, y escribe sólo en su
  carpeta de trabajo (`salidas/`, `resultados.sqlite`); la Descarga de facturas, además, en la carpeta destino.

## Datos

- Todo estado en JSON, con escritura atómica y backup (`almacen.escribir_json_atomico`, `Almacen`).
- Los datos reales viven en `%LOCALAPPDATA%\ReportesDeCierre\datos` y nunca van al repositorio. Las pruebas usan
  `REPORTES_DATOS=<carpeta temporal>` o `tests/_tmp/` (`tests/fixtures.carpeta_temporal`); nunca la carpeta real.
- Un nombre de archivo que llega de la pantalla pasa por `seguridad.nombre_seguro`, y una ruta pedida dentro de una
  carpeta, por `seguridad.ruta_confinada`. Cada pedido se autoriza con el token del arranque
  (`seguridad.peticion_autorizada`; cookie `HttpOnly; SameSite=Strict`).

## Candados e hilos

- Con un candado tomado no se llama a nada que lo vuelva a pedir ni que espere a otro hilo. `Origenes.estado()`
  llamado con `_lock` tomado trabó la herramienta entera (`/api/estado` y la copia en curso quedaban esperando,
  01/11/2026). El candado pasó a reentrante sólo como resguardo; el arreglo es pedir el estado después de soltarlo.
- Un problema de este tipo se arregla con un test que lo reproduce primero
  (`test_pedir_la_copia_mientras_se_arma_no_traba_la_herramienta`).

## Errores y registro

- La pantalla recibe un texto llano que dice qué pasó y qué hacer. La traza va a `datos/servidor.log` o al
  `registro.log` de la ejecución, que lleva la hora en cada línea (`Trabajos._escribir_registro`).
- Cada corrida deja un registro que se puede descargar para soporte (`app/registro_corrida.py`), termine bien o con
  error. Un reporte que junta varios archivos deja en el registro qué tomó de cada uno (la conciliación, con
  `informar_lectura`: filas, fechas y tipos por archivo y conteos): así se ve, por ejemplo, si dos tramos se superponen.
- `datos/servidor.log` (rotado): apertura con versión y pid, cierre con `motivo_cierre`, sesión anterior sin cerrar
  (quedó `.servidor.json`), errores sin atrapar (`arranque.registrar_fallas`, sólo en `python -m app.arranque`) y
  caídas del intérprete en `fallas.log` (faulthandler). `GET /api/registro` los baja juntos.

## Volumen

- Los originales de casos usan `indice_original`: una lectura inicial por entrada/hoja y consultas indexadas por fondo, cliente, factura, imputación, aporte, cheque o fila. La copia conserva los valores tipados y estilos, valida el tamaño y fecha de la entrada y se publica sólo al terminar. Las consultas no toman el candado global de casos. `filas-originales-*.sqlite` es reconstruible y se excluye de los respaldos igual que las copias de origen existentes. Prueba sintética: 25.000 movimientos, preparación 2,25 s; otra factura sobre esa copia, 0,004 s (27/11/2026; los tiempos dependen del equipo y archivo).

- Una hoja de Excel tiene hasta `MAX_FILAS_EXCEL` filas; lo que no entra sigue en "Nombre (2)", "(3)"… con el mismo
  encabezado (`_comun/xlsx_escritura.escribir_libro`, `nombre_de_hoja`), y `importar_cierre` las junta.
- Un cambio que afecte volumen se prueba con datos sintéticos grandes (02/11/2026: 1.060.000 comprobantes, con el
  ERP en tres tramos) y se miden los tiempos de la corrida y de cada exportación.

## La herramienta en marcha

- Si el código de `app/` cambia con la herramienta abierta, `/api/estado` devuelve `reiniciar` y la pantalla lo avisa.
- Inactividad: `_vigilar_inactividad` cuenta como uso una pestaña conectada a `/api/eventos` (`bus.suscriptores`) y
  una copia de origen en curso; sólo apaga sin pestañas.
- Si la pantalla pierde la conexión (`revisarConexion`: error del canal de eventos, un pedido que no llega o un 403
  de sesión vieja) muestra `#banda-conexion` e interrumpe las tareas de reportes y copias; al volver (`reconectada`)
  las pone al día.
- "Reiniciar la herramienta" (aviso de versión nueva y menú): `POST /api/reiniciar` → `Servidor.reiniciar` lanza
  `python -m app.arranque --reinicio TOKEN` con el mismo token y puerto y se cierra; la instancia nueva espera a que
  se suelte el puerto, y la pantalla espera a que `/api/estado` devuelva otra `instancia` y recarga.
- En Windows el puerto es exclusivo (`_ServidorHttp`, sin `allow_reuse_address`): con `SO_REUSEADDR`, la instancia
  nueva escuchaba con la vieja viva y la conexión abierta seguía hablando con la vieja.

## Herramientas (`herramientas/`)

- `regresion_legado.py` (cuatro reportes) y `regresion_facturas.py` (Descarga de facturas) comparan contra el
  legado con archivos reales y salen con 0 o 1; `cambios_conciliacion.py` explica las diferencias acordadas de la
  conciliación; `empaquetar.py` arma el ZIP de entrega (no lleva datos, tests, legado ni el `.venv`).
- Una herramienta nueva lleva su test en `tests/` con datos sintéticos, y su comando en "Comandos" de `AGENTS.md`.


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


## Preparación de casos sin bloquear consultas (27/11/2026)

El armado del Excel y del extracto se realiza fuera del candado de Casos. El guardado final mantiene el candado, vuelve a comprobar duplicados y usa escritura atómica. Guardar extracto toma una copia, prepara fuera del candado y comprueba de nuevo la versión antes de adjuntar; una edición simultánea se rechaza. Reiniciar devuelve la instancia en su respuesta y no depende de consultar antes el estado general.


## Espacio de trabajo e historial de análisis (27/11/2026)

Resultados muestra un resumen. Mi cierre reutiliza la tabla original y permite analizar, editar Mi observación, revisar u omitir filas, ver originales, crear o vincular casos y exportar. El estado del análisis, la comparación y la búsqueda de arriba se aplican también al filtro de columnas y a la exportación de la vista. Resultado completo permite consultar todas las tablas del control, incluidas las informativas. Más acciones ofrece exportación completa, resultado final y traslado de la revisión anterior.

Guardar análisis registra una etapa con nombre y comentario: Preanálisis, Cierre o Seguimiento. Crea primero un respaldo verificado y guarda una copia de las observaciones, revisión, seguimiento y casos de ese momento. Si falla el respaldo no registra una etapa. El trabajo puede continuar; cada etapa anterior queda de sólo lectura, con búsqueda y descarga en Excel, además de su respaldo recuperable. Abrir el historial no restaura ni pisa el cierre actual. La revisión de una fila y el estado del análisis siguen siendo datos distintos; una observación personal o una fila revisada implican En análisis mientras no exista un estado posterior. La vista clásica conserva las pantallas anteriores.

La escritura atómica reintenta hasta cinco veces adicionales únicamente los bloqueos transitorios de Windows al reemplazar el archivo (5/32/33), con espera total menor a un segundo. No reescribe el contenido durante los intentos ni elimina el original; otros errores se propagan y un bloqueo persistente sigue avisando del fallo.
