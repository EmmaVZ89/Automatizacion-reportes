import unittest,zipfile
from pathlib import Path
from tests.fixtures import carpeta_temporal

class RestaurarProgramaTests(unittest.TestCase):
    def test_previsualiza_y_restaura_sin_modificar_datos(self):
        from herramientas.restaurar_programa import restaurar,sha256
        with carpeta_temporal() as d:
            destino=d/'programa';(destino/'app').mkdir(parents=True)
            (destino/'app/version.py').write_text('VERSION="nueva"',encoding='utf-8')
            datos=d/'datos';datos.mkdir();(datos/'casos.json').write_text('casos actuales',encoding='utf-8')
            copia=d/'anterior.zip'
            with zipfile.ZipFile(copia,'w') as z:z.writestr('app/version.py','VERSION="anterior"')
            esperado=sha256(copia)
            restaurar(copia,destino,esperado,aplicar=False)
            self.assertIn('nueva',(destino/'app/version.py').read_text())
            r=restaurar(copia,destino,esperado,aplicar=True)
            self.assertIn('anterior',(destino/'app/version.py').read_text())
            self.assertTrue(Path(r['copiaActual']).is_file())
            self.assertEqual((datos/'casos.json').read_text(),'casos actuales')
    def test_no_extrae_rutas_fuera_del_programa(self):
        from herramientas.restaurar_programa import restaurar,sha256
        with carpeta_temporal() as d:
            destino=d/'programa';(destino/'app').mkdir(parents=True);(destino/'app/version.py').write_text('vigente')
            copia=d/'alterada.zip'
            with zipfile.ZipFile(copia,'w') as z:z.writestr('../casos.json','{}')
            with self.assertRaises(ValueError):restaurar(copia,destino,sha256(copia),aplicar=True)
            self.assertFalse((d/'casos.json').exists())
