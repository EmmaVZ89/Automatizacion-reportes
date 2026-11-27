import io
import json
import sqlite3
import unittest
from unittest import mock

import openpyxl

from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas


class OriginalesTests(unittest.TestCase):
    def test_casos_distintos_reutilizan_originales_sin_recorrer_el_excel(self):
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_cheques','revisar',['ID SGA','ID ERP'],[['100001','erp-1'],['100004','erp-2']])
            primero=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'revisar','filas':[0]})
            real=openpyxl.load_workbook
            def sin_original(archivo,*args,**kwargs):
                if hasattr(archivo,'name'):
                    self.assertNotIn(str(archivo.name),[str(d/'sga.xlsx'),str(d/'erp.xlsx')])
                return real(archivo,*args,**kwargs)
            with mock.patch('openpyxl.load_workbook',side_effect=sin_original):
                segundo=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'revisar','filas':[1]})
            self.assertNotEqual(primero['id'],segundo['id'])
            self.assertEqual([f['filas'] for f in segundo['extractoOriginal']['fuentes']],[[5],[3]])

    def preparar(self,d,reporte,tabla,columnas,filas):
        dom=Dominio(d/'datos');c=dom.crear_cierre('2026-11','2026-11-30')
        e=ejecucion_con_tablas(dom,c['id'],reporte,[(tabla,columnas,filas,columnas[:1],[])])
        entradas={}
        for lado,cabecera,datos in [
            ('sga',['FondoDeRiesgo','CodigoEmpresa','NumeroFactura','NumeroComprobanteImputacion','Importe','IdCheque','Estado'],[
                ['Fondo A','001','FC-1',None,100,'100001','Pendiente'],
                ['Fondo A','001','FC-1','RC-1',-60,'100002','Pendiente'],
                ['Fondo B','001','FC-1',None,999,'100003','Pendiente'],
                ['Fondo A','001','FC-2',None,20,'100004','Pendiente']]),
            ('erp',['Id de Transacción','Estado','Pagado a','Importe'],[['erp-1','Depositado',None,40],['erp-2','Depositado',None,20]])]:
            p=d/(lado+'.xlsx');w=openpyxl.Workbook();w.active.title=lado.upper();w.active.append(cabecera)
            for fila in datos:w.active.append(fila)
            w.save(p);w.close();entradas[lado]=[{'ruta':str(p),'nombre':p.name}]
        dom.rutas(e['id'])['entradas'].write_text(json.dumps(entradas),encoding='utf-8')
        return dom,e

    def test_conciliacion_expande_factura_sin_mezclar_empresa_fondo_y_agrega_erp(self):
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'conciliacion_general','general',['Tipo','Cliente','Comprobante'],[['FACTURA','001','FC-1']])
            p=dom.rutas(e['id'])['salidas']/'Respaldo_tecnico'/'trazabilidad.sqlite';p.parent.mkdir(parents=True,exist_ok=True)
            with sqlite3.connect(p) as con:
                con.execute('CREATE TABLE filas(sistema,archivo,fila,tipo,cliente,comprobante)')
                con.executemany('INSERT INTO filas VALUES(?,?,?,?,?,?)',[
                    ('SGA','sga.xlsx [SGA]',2,'FACTURA','001','FC-1'),('ERP','erp.xlsx [ERP]',2,'FACTURA','001','FC-1')])
            from app.extracto_caso import preparar
            r=preparar(dom,[{'ejecucionId':e['id'],'filas':[{'valores':dom.tablas(e['id']).fila('general',0)}]}])
            self.assertIsNotNone(r)
            self.assertEqual([(f['sistema'],f['filas']) for f in r['fuentes']],[('SGA',[2,3]),('ERP',[2])])
            caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'general','filas':[0]})
            self.assertIn('extractoOriginal',caso)

    def test_cheques_conserva_solo_ids_elegidos_en_ambos_sistemas(self):
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_cheques','revisar',['ID SGA','ID ERP'],[['100001','erp-1']])
            from app.extracto_caso import preparar
            r=preparar(dom,[{'ejecucionId':e['id'],'filas':[{'valores':dom.tablas(e['id']).fila('revisar',0)}]}])
            self.assertIsNotNone(r)
            self.assertEqual([(f['sistema'],f['filas']) for f in r['fuentes']],[('SGA',[2]),('ERP',[2])])

    def test_mora_respaldo_sga_recupera_factura_con_imputaciones(self):
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_mora','respaldo_sga',['ArchivoOrigen','HojaOrigen','FilaOrigen'],[['sga.xlsx','SGA',2]])
            from app.extracto_caso import preparar
            r=preparar(dom,[{'ejecucionId':e['id'],'tabla':'respaldo_sga','filas':[{'valores':dom.tablas(e['id']).fila('respaldo_sga',0)}]}])
            self.assertEqual(r['fuentes'][0]['filas'],[2,3])

    def test_vista_paginada_y_descarga_privada(self):
        from tests.cliente import Cliente,servidor_de_prueba
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_cheques','revisar',['ID SGA','ID ERP'],[['100001','erp-1']])
            s=servidor_de_prueba(dom.dir,puerto=7436)
            try:
                c=Cliente(s);url=f'/api/ejecuciones/{e["id"]}/detalle-original'
                datos={'tabla':'revisar','filas':[0]}
                self.assertEqual(c.post(url,datos,sin_token=True)[0],403)
                estado,_,r=c.post(url,datos)
                self.assertEqual(estado,200)
                self.assertEqual(r['bloques'][0]['total'],1)
                self.assertEqual(c.get(url+'/'+r['clave']+'/descargar',sin_token=True)[0],403)
                status,_,contenido=c.get(url+'/'+r['clave']+'/descargar')
                self.assertEqual(status,200)
                w=openpyxl.load_workbook(io.BytesIO(contenido))
                self.assertGreaterEqual(len(w.worksheets),2)
                self.assertEqual(c.post(url,{'tabla':'revisar','filas':[]})[0],400)
            finally:s.cerrar()

    def test_la_vista_y_el_caso_comparten_el_mismo_respaldo_y_pagina(self):
        from app.originales import preparar_vista,vista,rutas_vista
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_cheques','revisar',['ID SGA','ID ERP'],[['100001','erp-1']])
            p=d/'sga.xlsx';w=openpyxl.load_workbook(p)
            for n in range(205):w.active.append(['Fondo A','001','FC-1',None,n,'100001','Pendiente'])
            w.save(p);w.close()
            clave=preparar_vista(dom,e,'revisar',[0]);pagina=vista(dom,e,clave,0,100)
            self.assertEqual(pagina['total'],206)
            self.assertEqual(len(pagina['filas']),100)
            self.assertEqual(pagina['filas'][0]['filaOriginal'],105)
            ruta,_=rutas_vista(dom,e,clave);contenido=ruta.read_bytes()
            p.unlink();(d/'erp.xlsx').unlink()
            caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'revisar','filas':[0]})
            respaldo,_=dom.casos.adjunto(caso['id'],caso['extractoOriginal']['archivoId'])
            self.assertEqual(respaldo.read_bytes(),contenido)

    def test_conciliacion_real_con_trazabilidad_del_motor_sin_cambiar_saldos(self):
        from tests.test_vistas_y_origen import _conciliacion_corrida
        from app.originales import preparar_vista,vista
        with carpeta_temporal() as d:
            dom,e=_conciliacion_corrida(d)
            resultado=dom.tablas(e['id']).consultar('general',requiere=True)
            elegida=resultado['filas'][0]['_fila']
            antes=dom.tablas(e['id']).fila('general',elegida)
            clave=preparar_vista(dom,e,'general',[elegida])
            self.assertGreater(vista(dom,e,clave)['total'],0)
            self.assertEqual(dom.tablas(e['id']).fila('general',elegida),antes)

    def test_erp_solo_no_fabrica_factura_sga(self):
        from app.extracto_caso import preparar
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'conciliacion_general','general',['Tipo','Cliente','Comprobante'],[['FACTURA','001','FC-ERP']])
            p=dom.rutas(e['id'])['salidas']/'Respaldo_tecnico'/'trazabilidad.sqlite';p.parent.mkdir(parents=True,exist_ok=True)
            with sqlite3.connect(p) as con:
                con.execute('CREATE TABLE filas(sistema,archivo,fila,tipo,cliente,comprobante)')
                con.execute('INSERT INTO filas VALUES(?,?,?,?,?,?)',('ERP','erp.xlsx [ERP]',2,'FACTURA','001','FC-ERP'))
            r=preparar(dom,[{'ejecucionId':e['id'],'filas':[{'valores':dom.tablas(e['id']).fila('general',0)}]}])
            self.assertEqual([f['sistema'] for f in r['fuentes']],['ERP'])

    def test_sin_original_no_hay_vista_parcial_ni_caso(self):
        from app.originales import preparar_vista
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_cheques','revisar',['ID SGA','ID ERP'],[['100001','erp-1']])
            (d/'erp.xlsx').unlink()
            with self.assertRaisesRegex(ValueError,'archivo original'):preparar_vista(dom,e,'revisar',[0])
            self.assertEqual(dom.casos.listar(),[])

    def test_mora_total_muestra_el_respaldo_del_saldo_completo(self):
        from app.originales import preparar_vista,vista
        from app.reportes._comun import protocolo
        from app.reportes._comun.salidas import Volcador
        with carpeta_temporal() as d:
            dom,e=self.preparar(d,'control_mora','resultado',['Concepto','Valor'],[['Diferencia ERP menos SGA','40']])
            with mock.patch.object(protocolo,'ACTIVO',False),Volcador(dom.rutas(e['id'])['sqlite']) as v:
                v.tabla('resultado',['Concepto','Valor'],[['Diferencia ERP menos SGA','40']],clave=['Concepto'])
                v.tabla('respaldo_sga',['ArchivoOrigen','HojaOrigen','FilaOrigen'],[['sga.xlsx','SGA',2]],clave=['FilaOrigen'])
            clave=preparar_vista(dom,e,'resultado',[0])
            r=vista(dom,e,clave)
            self.assertEqual(r['total'],2)
            self.assertTrue(r['aviso'])
