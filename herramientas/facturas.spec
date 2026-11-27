# Dos análisis independientes: el motor no lleva Qt ni ejecuta sus inicializadores.
from pathlib import Path

base = Path(SPECPATH).parent
gui = Analysis([str(base / 'facturas_escritorio.py')], pathex=[str(base)],
             binaries=[], datas=[(str(base / 'app_facturas/web'), 'app_facturas/web')],
             hiddenimports=['playwright.sync_api', 'pdfplumber', 'openpyxl'],
             hookspath=[str(base / 'herramientas/hooks')], hooksconfig={}, runtime_hooks=[], excludes=['tkinter'], noarchive=False)
motor = Analysis([str(base / 'facturas_motor.py')], pathex=[str(base)],
                 binaries=[], datas=[], hiddenimports=['playwright.sync_api', 'pdfplumber', 'openpyxl'],
                 hookspath=[], hooksconfig={}, runtime_hooks=[],
                 excludes=['PySide6', 'shiboken6', 'PyQt6', 'PyQt5', 'tkinter'], noarchive=False)
# Qt usa ICU de Windows. No incluir otra ICU encontrada en herramientas de PDF del equipo de construcción.
# Esta ventana usa WebEngine Widgets: conserva QtQml/QtQuick DLL, sin los controles QML de ejemplos.
def incluir(ruta):
    partes = str(ruta).replace('\\', '/').split('/')
    return partes[:2] != ['PySide6', 'qml'] and not (
        partes[:6] == ['playwright', 'driver', 'package', 'lib', 'tools', 'skills'])
for analisis in (gui, motor):
    analisis.binaries = [item for item in analisis.binaries if incluir(item[0]) and not (
        Path(item[0]).name.lower().startswith('icu') and
        any(parte.lower() == 'poppler' for parte in Path(item[1]).parts))]
    analisis.datas = [item for item in analisis.datas if incluir(item[0])]
pyz = PYZ(gui.pure)
pyz_motor = PYZ(motor.pure)
ventana = EXE(pyz, gui.scripts, [], exclude_binaries=True, name='Descarga de facturas',
          debug=False, strip=False, upx=False, console=False)
worker = EXE(pyz_motor, motor.scripts, [], exclude_binaries=True, name='facturas-motor',
             debug=False, strip=False, upx=False, console=True)
coll = COLLECT(ventana, worker, gui.binaries, gui.datas, motor.binaries, motor.datas,
               strip=False, upx=False, name='Descarga de facturas')
