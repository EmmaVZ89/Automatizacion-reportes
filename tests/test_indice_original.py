import datetime
import time
import unittest
from unittest import mock
import openpyxl
from openpyxl.styles import PatternFill, Font
from tests.fixtures import carpeta_temporal


class IndiceOriginalTests(unittest.TestCase):
    def test_volumen_consulta_otras_facturas_sin_releer_25000_movimientos(self):
        from app.indice_original import abrir
        with carpeta_temporal() as d:
            p=d/'grande.xlsx';w=openpyxl.Workbook(write_only=True);h=w.create_sheet('SGA')
            h.append(['FondoDeRiesgo','CodigoEmpresa','NumeroFactura','NumeroComprobanteImputacion','Importe'])
            for n in range(25000):h.append(['Fondo A','001','FC-'+str(n//2),'RC-'+str(n) if n%2 else None,-40 if n%2 else 100])
            w.save(p);w.close();cabeceras=[{'FondoDeRiesgo','CodigoEmpresa','NumeroFactura','Importe'}]
            inicio=time.perf_counter()
            with abrir(p,'',cabeceras) as i:self.assertEqual([n for n,_ in i.filas(pedidos=[('FONDO A','001','FC-0','')])],[2,3])
            primera=time.perf_counter()-inicio;inicio=time.perf_counter()
            with mock.patch('app.indice_original._construir',side_effect=AssertionError('Releyó todos los movimientos')):
                with abrir(p,'',cabeceras) as i:
                    self.assertEqual([n for n,_ in i.filas(claves=[('FONDO A','001','FC-12499')])],[25000,25001])
            print(f'Originales: 25.000 movimientos, primera preparación {primera:.2f} s, otra factura {time.perf_counter()-inicio:.3f} s.')

    def test_reutiliza_lectura_y_preserva_filas_estilos_fechas_e_identificacion(self):
        from app.indice_original import abrir
        with carpeta_temporal() as d:
            p=d/'entrada.xlsx';w=openpyxl.Workbook();h=w.active;h.title='SGA'
            h.append(['FondoDeRiesgo','CodigoEmpresa','NumeroFactura','NumeroComprobanteImputacion','NumeroDeAporte','Importe','Fecha'])
            h.append(['Fondo A','001','FC-1',None,11,100,datetime.datetime(2026,11,27)])
            h.append(['Fondo A','001','FC-1','RC-1',11,-60,None])
            h.append(['Fondo B','001','FC-1',None,11,999,None])
            h.append(['Fondo A','002','FC-1',None,11,888,None])
            h.append(['Fondo A','001','FC-2',None,12,30,None])
            h['F2'].number_format='#,##0.00';h['F2'].fill=PatternFill('solid',fgColor='FFAA00');h['A2'].font=Font(bold=True)
            w.save(p);w.close();headers=[{'FondoDeRiesgo','CodigoEmpresa','NumeroFactura','Importe'}]
            with abrir(p,'',headers) as indice:
                filas=list(indice.filas(pedidos=[('FONDO A','001','FC-1','')]))
                self.assertEqual([n for n,_ in filas],[2,3])
                self.assertEqual(filas[0][1][5].number_format,'#,##0.00')
                self.assertEqual(filas[0][1][5].fill.fgColor.rgb,'00FFAA00')
                self.assertTrue(filas[0][1][0].font.bold)
                self.assertEqual(filas[0][1][6].value,datetime.datetime(2026,11,27))
            real=openpyxl.load_workbook
            def solo_plantilla(archivo,*a,**kw):
                self.assertFalse(hasattr(archivo,'name') and str(archivo.name).endswith('entrada.xlsx'),'Releyó el Excel original')
                return real(archivo,*a,**kw)
            with mock.patch('openpyxl.load_workbook',side_effect=solo_plantilla):
                with abrir(p,'',headers) as indice:
                    self.assertEqual([n for n,_ in indice.filas(claves=[('FONDO A','001','FC-1')])],[2,3])
                    self.assertEqual([n for n,_ in indice.filas(pedidos=[('FONDO A','001','RC-1','')])],[3])
                    self.assertEqual([n for n,_ in indice.filas(numeros=[6])],[6])
                    self.assertEqual(list(indice.filas()),[])

    def test_entrada_modificada_invalida_copia_y_hoja_ambigua_se_rechaza(self):
        from app.indice_original import abrir
        with carpeta_temporal() as d:
            p=d/'entrada.xlsx';w=openpyxl.Workbook();w.active.append(['IdCheque','Estado']);w.active.append(['01','Pendiente']);w.save(p)
            with abrir(p,'',[{'IdCheque','Estado'}]) as i:self.assertEqual(len(list(i.filas(ids=['01']))),1)
            w.active.append(['02','Pendiente']);w.save(p)
            with abrir(p,'',[{'IdCheque','Estado'}]) as i:self.assertEqual([n for n,_ in i.filas(ids=['02'])],[3])
            w.copy_worksheet(w.active);w.save(p);w.close()
            with self.assertRaisesRegex(ValueError,'única hoja'):abrir(p,'',[{'IdCheque','Estado'}])
