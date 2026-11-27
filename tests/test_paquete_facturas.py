"""El paquete de escritorio debe poder extraerse en Windows con rutas habituales."""
import unittest
import zipfile
from pathlib import Path

from herramientas.empaquetar_facturas import incluir_en_windows, empaquetar_windows
from tests.fixtures import carpeta_temporal


class PaqueteFacturasTests(unittest.TestCase):
    def test_omite_temas_qml_y_documentacion_ajenos_a_la_ventana(self):
        self.assertFalse(incluir_en_windows('_internal/PySide6/qml/QtQuick/Controls/FluentWinUI3/light/images/editablecombobox-popup-background-hovered-open@2x.png'))
        self.assertFalse(incluir_en_windows('_internal/playwright/driver/package/lib/tools/skills/playwright-component-testing/references/gallery-spec.md'))
        for archivo in ('_internal/PySide6/QtQml.pyd', '_internal/Qt6Qml.dll',
                        '_internal/PySide6/plugins/platforms/qwindows.dll',
                        '_internal/PySide6/resources/qtwebengine_resources.pak',
                        '_internal/playwright/driver/node.exe',
                        '_internal/app_facturas/web/estilos.css'):
            self.assertTrue(incluir_en_windows(archivo), archivo)

    def test_zip_raiz_corta_manifiesto_y_limite_de_rutas(self):
        with carpeta_temporal() as d:
            fuente=d/'aplicacion'
            fuente.mkdir()
            (fuente/'Descarga de facturas.exe').write_bytes(b'ejecutable de prueba')
            largo=fuente/'_internal/PySide6/qml/QtQuick/Controls/FluentWinUI3/light/images/imagen.png'
            largo.parent.mkdir(parents=True)
            largo.write_bytes(b'no necesario')
            salida=empaquetar_windows(fuente,d/'Facturas.zip')
            with zipfile.ZipFile(salida) as z:
                self.assertIn('Facturas/Descarga de facturas.exe',z.namelist())
                self.assertIn('Facturas/MANIFIESTO.json',z.namelist())
                self.assertFalse(any('/qml/' in n for n in z.namelist()))
                self.assertLessEqual(max(map(len,z.namelist())),120)
            malo=fuente/('archivo'+'x'*121+'.txt')
            malo.write_text('contenido',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'ruta'):
                empaquetar_windows(fuente,d/'No-publicar.zip')
