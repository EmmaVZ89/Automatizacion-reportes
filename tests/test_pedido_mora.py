import io
import json
import zipfile
import unittest
from pathlib import Path
from unittest import mock

import openpyxl

from app.reportes._comun import protocolo
from app.reportes._comun.salidas import Volcador
from app.dominio import Dominio
from tests.fixtures import carpeta_temporal


class PedidoMoraTests(unittest.TestCase):
    def preparar(self, d, dom=None):
        dom = dom or Dominio(d)
        cierre = dom.crear_cierre('2026-11', '2026-11-30')
        e = dom.crear_ejecucion(cierre['id'], 'controles_sga')
        cols = ['FondoDeRiesgo', 'CodigoEmpresa', 'NumeroFactura', 'Fila SGA', 'ImporteNetoGravado', 'Saldo IVA', 'Saldo neto']
        with mock.patch.object(protocolo, 'ACTIVO', False), Volcador(dom.rutas(e['id'])['sqlite']) as v:
            v.tabla('netos_mora', cols, [['Fondo A', '001', 'FC-1', 3, None, 4, 60]], clave=['NumeroFactura'], marcas=[(0, 'ImporteNetoGravado'), (0, 'Saldo IVA'), (0, 'Saldo neto')])
        headers = ['CodigoEmpresa', 'CUIT', 'RazonSocial', 'NumeroFactura', 'GrupoConceptoFacturacion', 'NumeroComprobanteImputacion', 'Importe', 'ImporteNetoGravado', 'ImporteIVA', 'FondoDeRiesgo', 'EntidadFinanciera']
        rows = [headers, ['001','001234','Ejemplo','FC-1','Mora',None,100,100,0,'Fondo A','=texto'], ['001','001234','Ejemplo','FC-1','Mora','RC-1',-60,None,-4,'Fondo A','Banco'], ['001','001234','Ejemplo','FC-1','Mora','RC-2',-40,-40,0,'Fondo A','Banco'], ['001','001234','Ejemplo','FC-1','Mora',None,999,999,0,'Fondo B','Banco'], ['002','003456','Otro','FC-2','Mora',None,20,20,0,'Fondo A','Banco']]
        src=Path(d)/'historico.xlsx'; w=openpyxl.Workbook();s=w.active
        for row in rows:s.append(row)
        s['K2'].data_type='s';w.save(src)
        dom.rutas(e['id'])['entradas'].write_text(json.dumps({'sga':[{'ruta':str(src),'nombre':'historico.xlsx'}]}),encoding='utf-8')
        return dom,e,headers

    def test_paquete_conserva_todas_las_lineas_y_valores_y_resalta(self):
        from app.reportes.controles_sga.pedido import paquete
        with carpeta_temporal() as d:
            dom,e,headers=self.preparar(d)
            data=paquete(dom,e)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                w=openpyxl.load_workbook(io.BytesIO(z.read('Diferencias_Mora.xlsx')))
                s=w.active
                self.assertEqual(list(next(s.values)),headers)
                self.assertEqual(s.max_row,4)
                self.assertIsNone(s['H3'].value)
                self.assertEqual(s['H3'].fill.fgColor.rgb,'FFF4B183')
                self.assertEqual(s['I2'].fill.fgColor.rgb,'FFF4B183')
                self.assertEqual(s['H2'].fill.patternType,None)
                self.assertEqual(s['K2'].value,'=texto')
                self.assertEqual(s['K2'].data_type,'s')
                self.assertEqual(s['B2'].value,'001234')
                text=z.read('Pedido_de_correccion.txt').decode('utf-8-sig')
                self.assertIn('1 comprobante',text)
                self.assertIn('3 filas',text)
                self.assertIn('2026-11',text)
                self.assertNotIn('999',text)

    def test_falta_origen_no_produce_pedido_incompleto(self):
        from app.reportes.controles_sga.pedido import paquete
        with carpeta_temporal() as d:
            dom,e,_=self.preparar(d)
            dom.rutas(e['id'])['entradas'].unlink()
            with self.assertRaisesRegex(ValueError,'origen'):paquete(dom,e)

    def test_rechaza_otro_reporte(self):
        from app.reportes.controles_sga.pedido import paquete
        with self.assertRaises(ValueError):paquete(None,{'reporte':'control_mora'})

    def test_descarga_autorizada_y_respuesta_sin_cache(self):
        from tests.cliente import Cliente, servidor_de_prueba
        with carpeta_temporal() as d:
            servidor=servidor_de_prueba(d,puerto=7428)
            try:
                dom,e,_=self.preparar(d,servidor.dominio)
                c=Cliente(servidor)
                ruta=f'/api/ejecuciones/{e["id"]}/pedido-mora'
                self.assertEqual(c.get(ruta,sin_token=True)[0],403)
                estado,cab,datos=c.get(ruta)
                self.assertEqual(estado,200)
                self.assertEqual(cab['Content-Type'],'application/zip')
                self.assertEqual(cab['Cache-Control'],'no-store')
                self.assertTrue(zipfile.is_zipfile(io.BytesIO(datos)))
            finally:servidor.cerrar()

    def test_tramos_reune_factura_e_imputaciones_y_marca_archivo_correcto(self):
        from app.reportes.controles_sga.pedido import paquete
        with carpeta_temporal() as d:
            dom,e,headers=self.preparar(d)
            primero=Path(d)/'historico.xlsx'
            w=openpyxl.load_workbook(primero)
            filas=list(w.active.values);w.close()
            entradas=[]
            for nombre,datos in [('emision.xlsx',filas[:2]),('imputaciones.xlsx',[filas[0]]+filas[2:4])]:
                w=openpyxl.Workbook()
                for fila in datos:w.active.append(fila)
                w.active['K2'].data_type='s'
                p=Path(d)/nombre;w.save(p)
                entradas.append({'ruta':str(p),'nombre':nombre})
            dom.rutas(e['id'])['entradas'].write_text(json.dumps({'sga':entradas}),encoding='utf-8')
            with mock.patch.object(protocolo,'ACTIVO',False),Volcador(dom.rutas(e['id'])['sqlite']) as v:
                v.tabla('netos_mora',['FondoDeRiesgo','CodigoEmpresa','NumeroFactura','Fila SGA','Archivo','ImporteNetoGravado'],
                        [['Fondo A','001','FC-1',2,'imputaciones.xlsx',None]],clave=['NumeroFactura'],marcas=[(0,'ImporteNetoGravado')])
            with zipfile.ZipFile(io.BytesIO(paquete(dom,e))) as z:
                w=openpyxl.load_workbook(io.BytesIO(z.read('Diferencias_Mora.xlsx')))
                s=w.active
                self.assertEqual(s.max_row,4)
                self.assertIsNone(s['H3'].value)
                self.assertEqual(s['H3'].fill.fgColor.rgb,'FFF4B183')
                self.assertEqual(s['H2'].fill.patternType,None)
    def test_seleccion_incluye_solo_el_comprobante_y_sus_imputaciones(self):
        from app.reportes.controles_sga.pedido import paquete
        with carpeta_temporal() as d:
            dom,e,headers=self.preparar(d)
            with mock.patch.object(protocolo,'ACTIVO',False),Volcador(dom.rutas(e['id'])['sqlite']) as v:
                v.tabla('netos_mora',['FondoDeRiesgo','CodigoEmpresa','NumeroFactura','Fila SGA','ImporteNetoGravado'],
                        [['Fondo A','001','FC-1',3,None],['Fondo A','002','FC-2',6,20]],clave=['NumeroFactura'],marcas=[(0,'ImporteNetoGravado'),(1,'ImporteNetoGravado')])
            with zipfile.ZipFile(io.BytesIO(paquete(dom,e,filas=[0]))) as z:
                w=openpyxl.load_workbook(io.BytesIO(z.read('Diferencias_Mora.xlsx')))
                self.assertEqual(w.active.max_row,4)
                self.assertEqual({r[3] for r in list(w.active.values)[1:]},{'FC-1'})
                self.assertEqual({r[9] for r in list(w.active.values)[1:]},{'Fondo A'})
            caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]})
            ruta,_=dom.casos.adjunto(caso['id'],caso['archivoAnalizado']['archivoId'])
            w=openpyxl.load_workbook(io.BytesIO(ruta.read_bytes()))
            self.assertEqual(w.active.max_row,4)
            self.assertNotIn('actualmente están en cero',caso['detalle'])

    def test_caso_guarda_extracto_original_con_estilos_y_sobrevive_al_origen(self):
        from openpyxl.styles import PatternFill, Font
        with carpeta_temporal() as d:
            dom,e,headers=self.preparar(d)
            src=Path(d)/'historico.xlsx'
            w=openpyxl.load_workbook(src)
            w.active['H3'].fill=PatternFill('solid',fgColor='FF00AA33')
            w.active['B2'].font=Font(name='Calibri',bold=True)
            w.active['G2'].number_format='#,##0.00'
            w.save(src);w.close()
            caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]})
            original=caso['extractoOriginal']
            ruta,_=dom.casos.adjunto(caso['id'],original['archivoId'])
            src.unlink()
            w=openpyxl.load_workbook(io.BytesIO(ruta.read_bytes()))
            s=w.worksheets[0]
            self.assertEqual(list(next(s.values)),headers)
            self.assertEqual(s.max_row,4)
            self.assertEqual({r[3] for r in list(s.values)[1:]},{'FC-1'})
            self.assertEqual({r[9] for r in list(s.values)[1:]},{'Fondo A'})
            self.assertIsNone(s['H3'].value)
            self.assertEqual(s['H3'].fill.fgColor.rgb,'FF00AA33')
            self.assertTrue(s['B2'].font.bold)
            self.assertEqual(s['B2'].value,'001234')
            self.assertEqual(s['G2'].number_format,'#,##0.00')
            self.assertEqual(s['K2'].data_type,'s')
            self.assertEqual(original['fuentes'][0]['filas'],[2,3,4])
            self.assertEqual(Dominio(d).casos.obtener(caso['id'])['extractoOriginal'],original)

    def test_extracto_en_datos_obligatorios_y_caso_ya_creado(self):
        with carpeta_temporal() as d:
            dom,e,_=self.preparar(d)
            with mock.patch.object(protocolo,'ACTIVO',False),Volcador(dom.rutas(e['id'])['sqlite']) as v:
                v.tabla('datos_anio',['FondoDeRiesgo','CodigoEmpresa','NumeroFactura'],
                        [['Fondo A','001','FC-1']],clave=['NumeroFactura'])
            caso=dom.casos.crear({'titulo':'Datos obligatorios','origenes':[{'ejecucionId':e['id'],'tabla':'datos_anio','filas':[0]}]})
            actualizado=dom.casos.guardar_extracto(caso['id'],caso['version'])
            self.assertEqual(len(actualizado['adjuntos']),1)
            self.assertEqual(actualizado['extractoOriginal']['fuentes'][0]['filas'],[2,3,4])
            otra=dom.casos.guardar_extracto(caso['id'],actualizado['version'])
            self.assertEqual(len(otra['adjuntos']),1)
            with self.assertRaisesRegex(ValueError,'caso abierto'):
                dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'datos_anio','filas':[0]})
            self.assertIn('extractoOriginal',dom.casos.obtener(caso['id']))

    def test_extracto_faltante_no_guarda_caso_ni_respaldo_parcial(self):
        with carpeta_temporal() as d:
            dom,e,_=self.preparar(d)
            with mock.patch.object(protocolo,'ACTIVO',False),Volcador(dom.rutas(e['id'])['sqlite']) as v:
                v.tabla('datos_anio',['FondoDeRiesgo','CodigoEmpresa','NumeroFactura'],
                        [['Fondo A','001','FC-1'],['Fondo A','001','FC-inexistente']],clave=['NumeroFactura'])
            with self.assertRaisesRegex(ValueError,'todos los comprobantes'):
                dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'datos_anio','filas':[0,1]})
            self.assertEqual(dom.casos.listar(),[])

    def test_extracto_de_tramos_no_incluye_otra_factura(self):
        with carpeta_temporal() as d:
            dom,e,_=self.preparar(d)
            src=Path(d)/'historico.xlsx';w=openpyxl.load_workbook(src)
            filas=list(w.active.values);w.close();entradas=[]
            for nombre,datos in [('emision.xlsx',filas[:2]+filas[4:]),('imputaciones.xlsx',[filas[0]]+filas[2:4])]:
                w=openpyxl.Workbook()
                for fila in datos:w.active.append(fila)
                w.active['K2'].data_type='s'
                p=Path(d)/nombre;w.save(p);w.close();entradas.append({'ruta':str(p),'nombre':nombre})
            dom.rutas(e['id'])['entradas'].write_text(json.dumps({'sga':entradas}),encoding='utf-8')
            caso=dom.casos.crear({'titulo':'Prueba','origenes':[{'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]}]})
            caso=dom.casos.guardar_extracto(caso['id'],caso['version'])
            ruta,_=dom.casos.adjunto(caso['id'],caso['extractoOriginal']['archivoId'])
            w=openpyxl.load_workbook(io.BytesIO(ruta.read_bytes()))
            self.assertEqual([s.max_row for s in w.worksheets[:2]],[2,3])
            for s in w.worksheets[:2]:
                self.assertEqual({r[3] for r in list(s.values)[1:]},{'FC-1'})
                self.assertEqual({r[9] for r in list(s.values)[1:]},{'Fondo A'})

    def test_api_extracto_requiere_acceso_y_version_actual(self):
        from tests.cliente import Cliente,servidor_de_prueba
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7428)
            try:
                dom,e,_=self.preparar(d,s.dominio)
                caso=dom.casos.crear({'titulo':'Prueba','origenes':[{'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]}]})
                c=Cliente(s);url=f'/api/casos/{caso["id"]}/extracto'
                self.assertEqual(c.post(url,{'version':caso['version']},sin_token=True)[0],403)
                self.assertEqual(c.post(url,{'version':999})[0],409)
                estado,_,guardado=c.post(url,{'version':caso['version']})
                self.assertEqual(estado,200)
                self.assertIn('extractoOriginal',guardado)
            finally:s.cerrar()

