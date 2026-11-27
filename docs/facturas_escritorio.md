# Descarga de facturas de escritorio

La aplicación independiente se inicia con `python facturas_escritorio.py` desde la raíz,
usando el entorno de escritorio de facturas. `app_facturas/escritorio.py` contiene la ventana Qt,
con el mismo contenedor que la aplicación de extractos. `app_facturas/web.py` presenta los datos
en esa ventana, con acceso limitado a la propia aplicación. No abre una pestaña del navegador.

`app_facturas/web/estilos.css`, la fuente Roboto y el sprite SVG se copian del proyecto de cierre.
Se conserva el mismo diseño, los temas claro y oscuro y el recorrido Archivos, Opciones,
Ejecución, Resultados y Exportar. Las adaptaciones de estructura están en `interfaz.css`;
usan las variables originales. El tema elegido se guarda junto a las opciones existentes.
El catálogo completo y el dominio de cierres no forman parte de esta aplicación.

`app_facturas/ejecutor.py` llama a `app.reportes.descarga_facturas.ejecutar.correr` en otro
proceso, y adapta sus avisos y su espera de inicio de sesión. El motor, la lectura de PDF,
la clasificación y el ejecutor originales conservan su código. La integración de facturas
en Reportes de cierre continúa disponible. No hay migración ni borrado de datos existentes.

La aplicación guarda copias de sus entradas, parámetros, registro, resultados e historial
en `%LOCALAPPDATA%\DescargaDeFacturas\datos`. La sesión de Chrome también es propia.
Un bloqueo de archivo impide abrir dos ventanas sobre esos mismos datos. Al iniciar se
marcan como interrumpidas las ejecuciones que quedaron activas tras un cierre inesperado.
Se pueden importar sólo las opciones de conexión y destino desde el archivo de opciones
de la aplicación principal. No se copian las credenciales ni los cierres mensuales.

La cancelación es cooperativa entre avisos y durante la espera de inicio de sesión. Si el
navegador queda bloqueado, después de ocho segundos se termina únicamente el árbol del
proceso de esta descarga. Los PDF y CSV ya escritos quedan disponibles.

## Extraer y construir

`python herramientas/empaquetar_facturas.py --destino <carpeta-nueva>` crea una extracción
con una lista explícita de módulos y un ZIP. No lleva configuración, sesiones ni datos
reales. `MANIFIESTO.json` guarda los SHA-256 de los archivos copiados. El paquete funciona
fuera del proyecto original. Incluye las instrucciones y el instalador para usarlo con Python.

Para crear la distribución de Windows, instalar PyInstaller, openpyxl y las dependencias de
`requirements-facturas-escritorio.txt` en un entorno Python 3.12. La extracción incluye
`herramientas/facturas.spec`. Ejecutar:

```
python -m PyInstaller --noconfirm --distpath <salida> --workpath <trabajo> <extracción>/herramientas/facturas.spec
```

El paquete lleva una ventana sin consola y un ejecutor auxiliar con sus canales de
entrada/salida. La ventana inicia ese auxiliar oculto. Se distribuye la carpeta completa;
no requiere Python en la PC de destino, pero sí Google Chrome. No se distribuye una sesión
de usuario. La autenticación real se completa en la PC de quien usa la aplicación.

Desde la 2026.11.20.3 cada ejecutable tiene un análisis y un archivo de módulos propios.
`facturas_motor.py` no importa Qt, y su análisis excluye los componentes de la ventana.
El motor emite el primer aviso antes de cargar el lector de Excel. El proceso se inicia
con un entorno independiente del empaquetador. La interfaz distingue la preparación de
archivos, el inicio del motor, la apertura de Chrome y la carga de la biblioteca.

La entrega se prepara con `python herramientas/empaquetar_facturas.py --windows <salida>/Descarga de facturas --archivo <ZIP>`
(entrecomillar las rutas con espacios). Usa la raíz corta `Facturas` y rechaza rutas dentro del ZIP
de más de 120 caracteres. Excluye el árbol `PySide6/qml` de temas y controles no utilizados por
WebEngine Widgets y la documentación de habilidades de Playwright. Conserva las bibliotecas
QtQml, QtQuick, WebEngine, sus recursos y los componentes del motor. Se regenera el manifiesto
con los archivos efectivamente entregados. Se verifica la extracción en una ruta larga y se
prueban la ventana y el motor desde la carpeta extraída.

Pruebas: `python -m unittest tests.test_facturas_escritorio tests.test_facturas_interfaz -v`, con las dependencias de PDF
instaladas, más la suite completa del proyecto. La descarga simulada usa el ejecutor original
en un proceso real y verifica los PDF, duplicados, filas inválidas y cancelación sin SharePoint.
También se verifican la conservación del tema y del historial y el acceso protegido a la
presentación local. Las pantallas se revisan en ambos temas con datos sintéticos y se prueba
la ventana Qt y el ejecutable independiente. La sesión real se completa en Chrome con el usuario.
