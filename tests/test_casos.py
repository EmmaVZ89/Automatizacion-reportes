import base64
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas
from tests.cliente import Cliente, servidor_de_prueba


class CasosTests(unittest.TestCase):
    def nuevo(self, d):
        dom=Dominio(d)
        c=dom.crear_cierre('2026-11','2026-11-30')
        e=ejecucion_con_tablas(dom,c['id'],'controles_sga',[
            ('netos_mora',['CodigoEmpresa','NumeroFactura','ImporteNetoGravado'],[['001','FC-1',0]],['NumeroFactura'],[(0,'ImporteNetoGravado')])])
        return dom,e

    def test_borrador_persiste_y_conserva_filas_aunque_se_borre_ejecucion(self):
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            caso=dom.casos.crear({'titulo':'Revisar imputaciones','detalle':'Faltan netos','origenes':[{'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]}]})
            self.assertEqual(caso['estado'],'borrador')
            self.assertEqual(caso['origenes'][0]['filas'][0]['valores']['NumeroFactura'],'FC-1')
            dom.borrar_ejecucion(e['id'])
            guardado=Dominio(d).casos.obtener(caso['id'])
            self.assertEqual(guardado['origenes'],caso['origenes'])
            guardado['titulo']='No debe cambiar lo guardado'
            self.assertEqual(dom.casos.obtener(caso['id'])['titulo'],'Revisar imputaciones')

    def test_envio_requiere_numero_y_fecha_y_numero_es_unico(self):
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d)
            with self.assertRaises(ValueError):dom.casos.crear({'titulo':'Caso','estado':'enviado'})
            a=dom.casos.crear({'titulo':'Caso','numero':'00123','fechaEnvio':'2026-11-25','estado':'enviado'})
            self.assertEqual(a['numero'],'00123')
            with self.assertRaisesRegex(ValueError,'registrado'):dom.casos.crear({'titulo':'Duplicado','numero':'#00123'})
            with self.assertRaises(ValueError):dom.casos.crear({'titulo':'Caso','fechaEnvio':'2026-02-30'})
            self.assertEqual(len(dom.casos.listar()),1)

    def test_cierre_exige_validacion_y_no_corresponde_exige_motivo(self):
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d)
            c=dom.casos.crear({'titulo':'Caso','numero':'123','fechaEnvio':'2026-11-25','estado':'enviado'})
            with self.assertRaises(ValueError):dom.casos.editar(c['id'],{'version':1,'estado':'cerrado'})
            c=dom.casos.editar(c['id'],{'version':1,'estado':'pendiente_validar','respuesta':'Sistemas informó la corrección'})
            self.assertEqual(c['estado'],'pendiente_validar')
            c=dom.casos.editar(c['id'],{'version':c['version'],'estado':'cerrado','validacion':'Volví a correr el control y ya no aparece la diferencia'})
            self.assertTrue(c['fechaValidacion'])
            self.assertEqual(len(c['historial']),3)
            with self.assertRaises(ValueError):dom.casos.crear({'titulo':'Caso sin corrección','estado':'no_corresponde'})
            c=dom.casos.crear({'titulo':'Caso sin corrección','estado':'no_corresponde','motivoCierre':'La imputación era válida'})
            self.assertFalse(c['numero'])

    def test_edicion_concurrente_no_pisa_cambios(self):
        from app.casos import ConflictoCaso
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d);c=dom.casos.crear({'titulo':'Caso'})
            dom.casos.editar(c['id'],{'version':c['version'],'observaciones':'Primera revisión'})
            with self.assertRaises(ConflictoCaso):dom.casos.editar(c['id'],{'version':c['version'],'observaciones':'Cambio viejo'})
            self.assertEqual(dom.casos.obtener(c['id'])['observaciones'],'Primera revisión')

    def test_multiples_resultados_y_periodos_y_origenes_inexistentes(self):
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            c2=dom.crear_cierre('2026-10','2026-10-31')
            e2=ejecucion_con_tablas(dom,c2['id'],'control_cheques',[('revisar',['ID'],[['CH-1']],['ID'],[])])
            c=dom.casos.crear({'titulo':'Caso conjunto','origenes':[{'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]},{'ejecucionId':e2['id'],'tabla':'revisar','filas':[0]}]})
            self.assertEqual({o['periodo'] for o in c['origenes']},{'2026-10','2026-11'})
            with self.assertRaises(ValueError):dom.casos.crear({'titulo':'Caso','origenes':[{'ejecucionId':e['id'],'tabla':'no_existe','filas':[]}]})
            with self.assertRaises(ValueError):dom.casos.editar(c['id'],{'version':c['version'],'origenes':[]})

    def test_adjuntos_y_rutas_son_seguros_y_persisten(self):
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d);c=dom.casos.crear({'titulo':'Caso'})
            a=dom.casos.adjuntar(c['id'],'../../respaldo.txt',b'Respaldo de prueba')
            self.assertEqual(a['nombre'],'respaldo.txt')
            ruta,nombre=Dominio(d).casos.adjunto(c['id'],a['id'])
            self.assertEqual(ruta.read_bytes(),b'Respaldo de prueba')
            self.assertTrue(ruta.resolve().is_relative_to(Path(d).resolve()))
            with self.assertRaises(ValueError):dom.casos.adjunto(c['id'],'../../afuera')
            with self.assertRaises(ValueError):dom.casos.crear({'titulo':'Caso','url':'javascript:alert(1)'})

    def test_historial_no_se_modifica_si_falla_la_escritura(self):
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d);c=dom.casos.crear({'titulo':'Caso'})
            with mock.patch.object(dom.casos.almacen,'guardar',side_effect=OSError('sin espacio')):
                with self.assertRaises(OSError):dom.casos.editar(c['id'],{'version':1,'titulo':'Cambio'})
            self.assertEqual(dom.casos.obtener(c['id']),c)

    def test_api_protegida_guarda_y_descarga_adjuntos(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7425)
            try:
                c=Cliente(s)
                self.assertEqual(c.get('/api/casos',sin_token=True)[0],403)
                status,_,caso=c.post('/api/casos',{'titulo':'Caso API'})
                self.assertEqual(status,201)
                ruta='/api/casos/'+caso['id']
                self.assertEqual(c.patch(ruta,{'version':1,'url':'javascript:alert(1)'})[0],400)
                self.assertEqual(c.patch(ruta,{'version':0,'detalle':'Viejo'})[0],409)
                status,_,a=c.post(ruta+'/adjuntos',{'nombre':'caso.txt','contenido':base64.b64encode(b'prueba').decode()})
                self.assertEqual(status,201)
                self.assertEqual(c.get(ruta+'/adjuntos/'+a['id'],sin_token=True)[0],403)
                status,cab,datos=c.get(ruta+'/adjuntos/'+a['id'])
                self.assertEqual(status,200);self.assertEqual(datos,b'prueba');self.assertEqual(cab['Cache-Control'],'no-store')
                self.assertEqual(len(c.get('/api/casos')[2]),1)
            finally:s.cerrar()
    def test_agregar_resultado_a_caso_existente_conserva_el_anterior(self):
        from app.casos import ConflictoCaso
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            caso=dom.casos.crear({'titulo':'Caso con varios resultados','origenes':[{'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]}]})
            c=dom.crear_cierre('2026-10','2026-10-31')
            e2=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID'],[['CH-1']],['ID'],[])])
            agregado=dom.casos.vincular(caso['id'],{'version':caso['version'],'origenes':[{'ejecucionId':e2['id'],'tabla':'revisar','filas':[0]}]})
            self.assertEqual(agregado['origenes'][0],caso['origenes'][0])
            self.assertEqual(len(agregado['origenes']),2)
            self.assertEqual(agregado['historial'][-1]['accion'],'Resultados vinculados')
            with self.assertRaises(ConflictoCaso):dom.casos.vincular(caso['id'],{'version':caso['version'],'origenes':[{'ejecucionId':e2['id'],'tabla':'revisar'}]})
    def test_registrar_pedido_exige_mensaje_archivo_y_ticket_y_guarda_juntos(self):
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d)
            datos={'titulo':'Completar netos','numero':'456','fechaEnvio':'2026-11-25','detalle':'Hola,\n\nSolicito completar netos.\nGracias.\n'}
            with self.assertRaises(ValueError):dom.casos.registrar_pedido({**datos,'detalle':'  '},'analizado.xlsx',b'contenido')
            with self.assertRaises(ValueError):dom.casos.registrar_pedido(datos,'analizado.xlsx',b'')
            with self.assertRaises(ValueError):dom.casos.registrar_pedido({**datos,'numero':''},'analizado.xlsx',b'contenido')
            self.assertEqual(dom.casos.listar(),[])
            caso=dom.casos.registrar_pedido(datos,'analizado.xlsx',b'contenido original')
            self.assertEqual(caso['estado'],'enviado')
            self.assertEqual(caso['pedidoEnviado']['mensaje'],datos['detalle'])
            self.assertEqual(caso['pedidoEnviado']['numero'],'456')
            self.assertEqual(caso['adjuntos'][0]['nombre'],'analizado.xlsx')
            ruta,_=dom.casos.adjunto(caso['id'],caso['adjuntos'][0]['id'])
            self.assertEqual(ruta.read_bytes(),b'contenido original')
            dom.casos.editar(caso['id'],{'version':caso['version'],'detalle':'Detalle actualizado'})
            self.assertEqual(Dominio(d).casos.obtener(caso['id'])['pedidoEnviado']['mensaje'],datos['detalle'])

    def test_pedido_no_queda_incompleto_si_falla_el_guardado(self):
        with carpeta_temporal() as d:
            dom,_=self.nuevo(d)
            datos={'titulo':'Pedido','numero':'789','fechaEnvio':'2026-11-25','detalle':'Mensaje enviado'}
            with mock.patch.object(dom.casos.almacen,'guardar',side_effect=OSError('sin espacio')):
                with self.assertRaises(OSError):dom.casos.registrar_pedido(datos,'pedido.txt',b'archivo')
            self.assertEqual(dom.casos.listar(),[])
            self.assertFalse(any(p.is_file() for p in (Path(d)/'casos').rglob('*')))
    def test_api_registro_pedido_guarda_archivo_y_mensaje_y_exige_autorizacion(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7426)
            try:
                c=Cliente(s)
                datos={'titulo':'Pedido enviado','numero':'999','fechaEnvio':'2026-11-25','detalle':'Mensaje enviado\n',
                       'archivo':{'nombre':'revisado.xlsx','contenido':base64.b64encode(b'archivo revisado').decode()}}
                self.assertEqual(c.post('/api/casos/pedido',datos,sin_token=True)[0],403)
                self.assertEqual(c.post('/api/casos/pedido',{**datos,'archivo':None})[0],400)
                status,_,caso=c.post('/api/casos/pedido',datos)
                self.assertEqual(status,201)
                self.assertEqual(caso['pedidoEnviado']['mensaje'],datos['detalle'])
                self.assertEqual(caso['numero'],'999')
                status,_,contenido=c.get('/api/casos/'+caso['id']+'/adjuntos/'+caso['adjuntos'][0]['id'])
                self.assertEqual(status,200)
                self.assertEqual(contenido,b'archivo revisado')
            finally:s.cerrar()
    def test_generar_caso_desde_mora_guarda_defaults_archivo_y_ticket_vacio(self):
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            caso=dom.casos.generar_mora({'ejecucionId':e['id'],'tabla':'netos_mora','filas':[0]},'analizado.xlsx',b'archivo analizado')
            self.assertEqual(caso['titulo'],'Netos e impuestos · MORA')
            self.assertEqual(caso['estado'],'borrador')
            self.assertEqual(caso['numero'],'')
            self.assertEqual(caso['fechaEnvio'],'')
            self.assertIn('Buenos días',caso['detalle'])
            self.assertIn('"ImporteNetoGravado"',caso['detalle'])
            self.assertIn('puse los saldos que irían',caso['detalle'])
            self.assertNotIn('pedidoEnviado',caso)
            self.assertEqual(caso['archivoAnalizado']['nombre'],'analizado.xlsx')
            ruta,_=dom.casos.adjunto(caso['id'],caso['archivoAnalizado']['archivoId'])
            self.assertEqual(ruta.read_bytes(),b'archivo analizado')
            self.assertEqual(caso['origenes'][0]['ejecucionId'],e['id'])
            self.assertEqual(len(Dominio(d).casos.listar()),1)
            caso=dom.casos.editar(caso['id'],{'version':caso['version'],'numero':'1234'})
            self.assertEqual(caso['numero'],'1234')

    def test_generar_mora_no_guarda_caso_sin_archivo_o_con_otro_resultado(self):
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            with self.assertRaises(ValueError):dom.casos.generar_mora({'ejecucionId':e['id'],'tabla':'netos_mora'},'analizado.xlsx',b'')
            with self.assertRaises(ValueError):dom.casos.generar_mora({'ejecucionId':e['id'],'tabla':'datos_anio'},'analizado.xlsx',b'contenido')
            self.assertEqual(dom.casos.listar(),[])
    def test_api_generar_mora_es_privada_y_guarda_plantilla_y_archivo(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7426)
            try:
                cierre=s.dominio.crear_cierre('2026-11','2026-11-25')
                e=ejecucion_con_tablas(s.dominio,cierre['id'],'controles_sga',[('netos_mora',['NumeroFactura'],[['FC-1']],['NumeroFactura'],[])])
                c=Cliente(s)
                cuerpo={'origen':{'ejecucionId':e['id'],'tabla':'netos_mora'},'archivo':{'nombre':'analizado.xlsx','contenido':base64.b64encode(b'Excel analizado').decode()}}
                self.assertEqual(c.post('/api/casos/generar-mora',cuerpo,sin_token=True)[0],403)
                status,_,caso=c.post('/api/casos/generar-mora',cuerpo)
                self.assertEqual(status,201)
                self.assertEqual(caso['titulo'],'Netos e impuestos · MORA')
                self.assertEqual(caso['numero'],'')
                self.assertEqual(len(c.get('/api/casos')[2]),1)
                ruta='/api/casos/'+caso['id']+'/adjuntos/'+caso['archivoAnalizado']['archivoId']
                self.assertEqual(c.get(ruta)[2],b'Excel analizado')
            finally:s.cerrar()
    def test_generar_en_todas_las_salidas_sga_y_controles_del_cierre(self):
        from app import catalogo
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            for codigo in ('controles_sga','conciliacion_general','control_mora','control_cheques'):
                reporte=catalogo.obtener(codigo)
                for salida in reporte['salidas']:
                    with self.subTest(reporte=codigo,tabla=salida['tabla']):
                        e=ejecucion_con_tablas(dom,c['id'],codigo,[(salida['tabla'],['ID'],[['001']],['ID'],[])])
                        caso=dom.casos.generar({'ejecucionId':e['id'],'tabla':salida['tabla'],'filas':[0]},'analizado.xlsx',b'archivo analizado')
                        if codigo=='controles_sga':self.assertEqual(caso['titulo'],salida['titulo'])
                        else:self.assertIn(reporte['nombre'],caso['titulo'])
                        self.assertEqual(caso['numero'],'')
                        self.assertEqual(caso['estado'],'borrador')
                        self.assertEqual(caso['origenes'][0]['tabla'],salida['tabla'])
                        if codigo!='controles_sga' or salida['tabla']!='netos_mora':
                            self.assertNotIn('puse los saldos que irían',caso['detalle'])
                            self.assertIn('archivo analizado',caso['detalle'])

    def test_generar_rechaza_tabla_inexistente_sin_crear_caso(self):
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            with self.assertRaises(ValueError):dom.casos.generar({'ejecucionId':e['id'],'tabla':'no_existe'},'analizado.xlsx',b'archivo')
            self.assertEqual(dom.casos.listar(),[])
    def test_api_generar_otro_control_asigna_titulo_y_archivo(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7427)
            try:
                cierre=s.dominio.crear_cierre('2026-11','2026-11-26')
                e=ejecucion_con_tablas(s.dominio,cierre['id'],'controles_sga',[('datos_anio',['NumeroFactura'],[['FC-1']],['NumeroFactura'],[])])
                c=Cliente(s)
                cuerpo={'origen':{'ejecucionId':e['id'],'tabla':'datos_anio'},'archivo':{'nombre':'datos_analizados.xlsx','contenido':base64.b64encode(b'Datos analizados').decode()}}
                self.assertEqual(c.post('/api/casos/generar',cuerpo,sin_token=True)[0],403)
                status,_,caso=c.post('/api/casos/generar',cuerpo)
                self.assertEqual(status,201)
                self.assertEqual(caso['titulo'],'Datos obligatorios · Año en curso')
                self.assertNotIn('modificar los netos',caso['detalle'])
                self.assertEqual(caso['archivoAnalizado']['nombre'],'datos_analizados.xlsx')
            finally:s.cerrar()
    def test_crear_caso_seleccionado_adjunta_solo_filas_elegidas(self):
        import io
        import openpyxl
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID','Motivo'],[['CH-1','Diferencia elegida'],['CH-2','No incluir']],['ID'],[(0,'Motivo')])])
            caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'revisar','filas':[0,0]})
            self.assertEqual(caso['seleccion']['filas'],[0])
            self.assertEqual(len(caso['origenes'][0]['filas']),1)
            ruta,_=dom.casos.adjunto(caso['id'],caso['archivoAnalizado']['archivoId'])
            w=openpyxl.load_workbook(io.BytesIO(ruta.read_bytes()))
            valores=list(w.active.values)
            self.assertIn(('CH-1','Diferencia elegida'),valores)
            self.assertNotIn(('CH-2','No incluir'),valores)
            self.assertEqual(w.active['B5'].fill.fgColor.rgb,'FFF4B183')
            self.assertNotIn('puse los saldos que irían',caso['detalle'])
            self.assertIn('seleccionad',caso['detalle'])
            self.assertEqual(caso['numero'],'')

    def test_seleccion_vacia_invalida_o_filas_de_otro_resultado_no_crean_caso(self):
        with carpeta_temporal() as d:
            dom,e=self.nuevo(d)
            for filas in ([],[999],[-1],[True],['0']):
                with self.subTest(filas=filas),self.assertRaises(ValueError):
                    dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'netos_mora','filas':filas})
            self.assertEqual(dom.casos.listar(),[])
    def test_api_crear_seleccion_es_privada_y_rechaza_lote_vacio(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7427)
            try:
                c=s.dominio.crear_cierre('2026-11','2026-11-30')
                e=ejecucion_con_tablas(s.dominio,c['id'],'control_cheques',[('revisar',['ID'],[['CH-1'],['CH-2']],['ID'],[])])
                cliente=Cliente(s)
                cuerpo={'origen':{'ejecucionId':e['id'],'tabla':'revisar','filas':[1]}}
                self.assertEqual(cliente.post('/api/casos/seleccion',cuerpo,sin_token=True)[0],403)
                self.assertEqual(cliente.post('/api/casos/seleccion',{'origen':{**cuerpo['origen'],'filas':[]}})[0],400)
                status,_,caso=cliente.post('/api/casos/seleccion',cuerpo)
                self.assertEqual(status,201)
                self.assertEqual(caso['origenes'][0]['filas'][0]['valores']['ID'],'CH-2')
                self.assertEqual(len(caso['origenes'][0]['filas']),1)
            finally:s.cerrar()

    def test_selecciones_de_distintas_paginas_se_conservan_sin_incluir_el_resto(self):
        import io
        import openpyxl
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID'],[[f'CH-{i}'] for i in range(350)],['ID'],[])])
            caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':'revisar','filas':[0,104,256]})
            ruta,_=dom.casos.adjunto(caso['id'],caso['archivoAnalizado']['archivoId'])
            w=openpyxl.load_workbook(io.BytesIO(ruta.read_bytes()))
            self.assertEqual([r[0] for r in list(w.active.values)[4:]],['CH-0','CH-104','CH-256'])

    def test_crear_seleccion_en_los_demases_controles_del_cierre(self):
        from app import catalogo
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            for codigo in ('controles_sga','conciliacion_general','control_mora','control_cheques'):
                for salida in catalogo.obtener(codigo)['salidas']:
                    if codigo=='controles_sga' and salida['tabla'].startswith('netos_'):continue
                    with self.subTest(reporte=codigo,tabla=salida['tabla']):
                        e=ejecucion_con_tablas(dom,c['id'],codigo,[(salida['tabla'],['ID'],[['001'],['002']],['ID'],[])])
                        caso=dom.casos.crear_seleccion({'ejecucionId':e['id'],'tabla':salida['tabla'],'filas':[1]})
                        self.assertEqual(caso['seleccion']['filas'],[1])
                        self.assertEqual(len(caso['origenes'][0]['filas']),1)
