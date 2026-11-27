"""Operaciones simples y ejecutor independiente de los componentes de escritorio."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from datetime import date

from app.reportes.descarga_facturas import sharepoint
from tests.fixtures import carpeta_temporal, xlsx_openpyxl
from tests.test_descarga_facturas import _pdf_minimo, HAY_PDFPLUMBER
from herramientas import regresion_facturas

RAIZ=Path(__file__).resolve().parents[1]


def factura_simple(cierre='SubTotal:'):
    lineas=[(50,740,'Fecha de Emisión: 15/10/2026'),(50,700,'FC-A000100000001'),
            (50,650,'Concepto'),(400,650,'Operación'),
            (50,620,'Servicio administrativo'),(400,620,'25'),
            (50,600,'Segundo concepto'),(400,600,'4/2026')]
    if cierre:
        lineas.append((300,550,cierre))
    return _pdf_minimo(lineas)


@unittest.skipUnless(HAY_PDFPLUMBER,'Requiere lectura de PDF')
class OperacionesTests(unittest.TestCase):
    def test_operaciones_simples_y_con_barra_en_el_mismo_pdf(self):
        for cierre in ('SubTotal:','TOTAL:'):
            with self.subTest(cierre=cierre):
                fecha,conceptos=sharepoint.read_pdf(factura_simple(cierre))
                self.assertEqual(fecha,date(2026,10,15))
                self.assertEqual(conceptos,['Segundo concepto','Servicio administrativo'])

    def test_operacion_simple_sin_cierre_sigue_para_revisar(self):
        self.assertEqual(sharepoint.read_pdf(factura_simple(''))[1],[])

    def test_regresion_explica_el_formato_nuevo_sin_ocultar_otros_errores(self):
        forma=regresion_facturas.forma(factura_simple())
        self.assertTrue(forma['operacion_simple'])
        viejo=(date(2026,10,15),[])
        nuevo=(date(2026,10,15),['Servicio administrativo'])
        self.assertTrue(regresion_facturas.explicar(viejo,nuevo,forma)[1])
        self.assertFalse(regresion_facturas.explicar(viejo,(date(2026,10,16),nuevo[1]),forma)[1])
        self.assertFalse(regresion_facturas.explicar((viejo[0],['Perdido']),nuevo,forma)[1])


class MotorLigeroTests(unittest.TestCase):
    def test_entrada_del_motor_atiende_cli_y_no_necesita_la_ventana(self):
        r=subprocess.run([sys.executable,'-I',str(RAIZ/'facturas_motor.py'),'--help'],
                         capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('--ejecutar',r.stdout)

    @unittest.skipUnless(HAY_PDFPLUMBER,'Requiere lectura de PDF')
    def test_motor_independiente_emite_inicio_y_descarga_el_concepto_simple(self):
        with carpeta_temporal() as d:
            listado=xlsx_openpyxl(d/'Listado.xlsx',[('Hoja',[['CUIT','NumeroFactura'],['20123456789','FC-A000100000001']])])
            pdfs=d/'pdfs'/'20123456789';pdfs.mkdir(parents=True)
            (pdfs/'FC-A000100000001.pdf').write_bytes(factura_simple())
            trabajo=d/'trabajo';trabajo.mkdir()
            (trabajo/'entradas.json').write_text(json.dumps({'listado':[{'ruta':str(listado),'nombre':listado.name}]}),encoding='utf-8')
            (trabajo/'parametros.json').write_text(json.dumps({'origen':'https://ejemplo.sharepoint.com','sitio':'/sites/Prueba',
                'biblioteca':'/sites/Prueba/Comprobantes','destino':str(d)}),encoding='utf-8')
            p=subprocess.Popen([sys.executable,'-I',str(RAIZ/'facturas_motor.py'),'--ejecutar',str(trabajo),'--simular',str(pdfs.parent)],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',
                env={**os.environ,'REPORTES_PROTOCOLO':'1'})
            limite=threading.Timer(25,p.kill)
            limite.start()
            try:
                eventos=[]
                for linea in p.stdout:
                    e=json.loads(linea);eventos.append(e)
                    if e['t']=='esperar':
                        p.stdin.write('{"t":"continuar","id":"login"}\n');p.stdin.flush()
                self.assertEqual(p.wait(timeout=5),0,eventos)
                self.assertIn('Iniciando la descarga',eventos[0]['m'])
                self.assertTrue(any(e['t']=='resumen' for e in eventos))
                self.assertEqual((d/'Varios conceptos/FC-A000100000001.pdf').read_bytes(),factura_simple())
            finally:
                limite.cancel()
                if p.poll() is None:p.kill();p.wait()
                p.stdin.close();p.stdout.close()
