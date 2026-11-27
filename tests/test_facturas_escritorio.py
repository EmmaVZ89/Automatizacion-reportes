"""Aislamiento de datos, compatibilidad del ejecutor y salida de escritorio."""
import json
import unittest
from unittest.mock import patch
from pathlib import Path

from tests.fixtures import carpeta_temporal, xlsx_openpyxl
from tests.test_descarga_facturas import _factura, HAY_PDFPLUMBER
from app_facturas.datos import Datos, validar
from app_facturas.proceso import Proceso
from herramientas.empaquetar_facturas import extraer

RAIZ = Path(__file__).resolve().parent.parent
OPCIONES = {'origen': 'https://ejemplo.sharepoint.com', 'sitio': '/sites/Prueba',
            'biblioteca': '/sites/Prueba/Comprobantes'}


class EscritorioTests(unittest.TestCase):
    def test_extraccion_solo_incluye_la_aplicacion_y_conserva_motor(self):
        with carpeta_temporal() as d:
            carpeta = extraer(d / 'Aplicacion independiente')
            self.assertTrue((carpeta / 'facturas_escritorio.py').is_file())
            self.assertTrue((carpeta / 'app_facturas/ventana.py').is_file())
            self.assertFalse((carpeta / 'app/web').exists())
            self.assertFalse((carpeta / 'app/dominio.py').exists())
            self.assertFalse((carpeta / 'datos').exists())
            self.assertFalse((carpeta / '.venv').exists())
            for nombre in ('motor.py', 'ejecutar.py', 'sharepoint.py'):
                relativa = Path('app/reportes/descarga_facturas') / nombre
                self.assertEqual((carpeta / relativa).read_bytes(), (RAIZ / relativa).read_bytes())

    def test_auxiliar_empaquetado_y_python_sin_consola(self):
        with carpeta_temporal() as d:
            datos = Datos(d / 'datos')
            archivo = xlsx_openpyxl(d / 'Listado.xlsx', [('Hoja', [['CUIT', 'NumeroFactura']])])
            for congelado, ejecutable, esperado in ((True, 'C:/Programa/Descarga de facturas.exe', 'facturas-motor.exe'),
                                                    (False, 'C:/Python/pythonw.exe', 'python.exe')):
                trabajo = datos.crear([archivo], validar([archivo], {**OPCIONES, 'destino': str(d)}))
                proceso = Proceso(datos)
                with patch('sys.frozen', congelado, create=True), patch('sys.executable', ejecutable), \
                        patch('app_facturas.proceso.subprocess.Popen', side_effect=OSError) as iniciar:
                    with self.assertRaises(OSError):
                        proceso.iniciar(trabajo)
                    self.assertEqual(Path(iniciar.call_args.args[0][0]).name, esperado)

    def test_validacion_antes_de_crear_trabajo(self):
        with carpeta_temporal() as d:
            archivo = xlsx_openpyxl(d / 'Listado.xlsx', [('Hoja', [['CUIT', 'NumeroFactura']])])
            opciones = {**OPCIONES, 'destino': str(d), 'desde': '31/10/2026'}
            self.assertEqual(validar([archivo], opciones)['desde'], '2026-10-31')
            with self.assertRaises(ValueError):
                validar([archivo], {**opciones, 'hasta': '01/10/2026'})
            with self.assertRaises(ValueError):
                validar([archivo], {**opciones, 'origen': 'https://ejemplo.sharepoint.com/sites/otro'})
            with self.assertRaises(ValueError):
                validar([archivo] * 11, opciones)

    def test_historial_y_configuracion_independientes(self):
        with carpeta_temporal() as d:
            datos = Datos(d / 'independiente')
            archivo = xlsx_openpyxl(d / 'Listado.xlsx', [('Hoja', [['CUIT', 'NumeroFactura']])])
            opciones = {**OPCIONES, 'destino': str(d), 'desde': '2026-10-01'}
            trabajo = datos.crear([archivo], validar([archivo], opciones))
            self.assertEqual(datos.historial()[0]['id'], trabajo['id'])
            guardadas = datos.configuracion()
            self.assertNotIn('desde', guardadas)
            self.assertEqual(guardadas['origen'], OPCIONES['origen'])
            entradas = json.loads((datos.carpeta(trabajo) / 'entradas.json').read_text(encoding='utf-8'))
            self.assertNotEqual(entradas['listado'][0]['ruta'], str(archivo))
            self.assertTrue(Path(entradas['listado'][0]['ruta']).is_file())
            datos.recuperar()
            self.assertEqual(datos.historial()[0]['estado'], 'interrumpida')

    @unittest.skipUnless(HAY_PDFPLUMBER, 'Requiere lectura de PDF')
    def test_ejecutor_real_con_pdf_simulado_y_cancelacion(self):
        with carpeta_temporal() as d:
            datos = Datos(d / 'datos')
            archivo = xlsx_openpyxl(d / 'Listado.xlsx', [('Hoja', [
                ['CUIT', 'NumeroFactura'], ['20123456789', 'FC-A000100000001'],
                ['20123456789', 'FC-A000100000001'], ['incorrecto', 'sin numero'],
            ])])
            pdfs = d / 'pdfs' / '20123456789'
            pdfs.mkdir(parents=True)
            pdf = pdfs / 'FC-A000100000001.pdf'
            pdf.write_bytes(_factura('FC-A000100000001', '05/10/2026', ['SERVICIO']))
            opciones = validar([archivo], {**OPCIONES, 'destino': str(d)})
            trabajo = datos.crear([archivo], opciones)
            proceso = Proceso(datos)
            proceso.iniciar(trabajo, simular=pdfs.parent)
            for evento in proceso.eventos_hasta_fin(timeout=20):
                if evento['t'] == 'esperar':
                    proceso.continuar(evento['id'])
            self.assertEqual(datos.leer(trabajo['id'])['estado'], 'terminada')
            filas = datos.resultados(trabajo, 'descarga')[1]
            self.assertEqual(filas[0][4], 'Copiada')
            self.assertEqual((d / 'SERVICIO' / pdf.name).read_bytes(), pdf.read_bytes())
            self.assertEqual(datos.leer(trabajo['id'])['resumen']['repeticiones_omitidas'], 1)
            self.assertEqual(len(datos.resultados(trabajo, 'entrada_a_revisar')[1]), 1)
            segundo = datos.crear([archivo], opciones)
            proceso.iniciar(segundo, simular=pdfs.parent)
            for evento in proceso.eventos_hasta_fin(timeout=20):
                if evento['t'] == 'esperar':
                    proceso.cancelar()
            self.assertEqual(datos.leer(segundo['id'])['estado'], 'cancelada')
            self.assertTrue((datos.carpeta(segundo) / 'salidas' / 'descarga.csv').is_file())
            self.assertIsNone(proceso.proceso)
