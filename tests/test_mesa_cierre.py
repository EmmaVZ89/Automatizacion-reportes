import unittest
from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas

COLS=['Tipo','Cliente','Comprobante','Resultado','Saldo SGA','Saldo ERP','Diferencia SGA menos ERP']
CLAVE=['Tipo','Cliente','Comprobante']
def fila(cliente,doc,importe,resultado='DIFERENCIA'):
    return ['FACTURA',cliente,doc,resultado,importe,'0',importe]

class MesaCierreTests(unittest.TestCase):
    def nuevo(self,d):
        dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30');return dom,c
    def correr(self,dom,c,filas):
        return ejecucion_con_tablas(dom,c['id'],'conciliacion_general',[('general',COLS,filas,CLAVE,[])])
    def test_compara_versiones_sin_cerrar_desaparecidas_y_conserva_el_analisis(self):
        with carpeta_temporal() as d:
            dom,c=self.nuevo(d);e1=self.correr(dom,c,[fila('01','FC-1','10'),fila('02','FC-2','20')])
            self.correr(dom,c,[fila('03','FC-3','30'),fila('01','FC-1','10'),fila('02','FC-2','0','COINCIDE')])
            r=dom.mesa.listar(c['id'])
            por_doc={x['comprobante']:x for x in r['filas']}
            self.assertEqual(por_doc['FC-1']['cambio'],'persiste')
            self.assertEqual(por_doc['FC-3']['cambio'],'nueva')
            self.assertEqual(por_doc['FC-2']['estado'],'pendiente_validar')
            self.assertFalse(por_doc['FC-2']['presente'])
            x=por_doc['FC-1']
            guardado=dom.mesa.editar(c['id'],x['id'],{'version':0,'estado':'en_analisis','nota':'Revisar origen','proximaAccion':'Pedir antecedente'})
            self.assertEqual(guardado['nota'],'Revisar origen')
            self.assertEqual(Dominio(d).mesa.detalle(c['id'],x['id'])['estado'],'en_analisis')
            self.correr(dom,c,[fila('01','FC-1','10')])
            self.assertEqual(dom.mesa.detalle(c['id'],por_doc['FC-2']['id'])['estado'],'pendiente_validar')
    def test_detecta_clientes_distintos_con_importes_opuestos_sin_compensar(self):
        with carpeta_temporal() as d:
            dom,c=self.nuevo(d);e=self.correr(dom,c,[fila('01','FI-1','40.01'),fila('011','FI-1','-40.01')])
            r=dom.mesa.listar(c['id'])
            self.assertEqual(r['total'],2)
            for x in r['filas']:
                self.assertTrue(any(a['tipo']=='clientes_distintos' for a in x['alertas']))
            self.assertEqual(dom.tablas(e['id']).consultar('general')['filas'][0]['valores'][4],'40.01')
    def test_caso_se_vincula_por_clave_a_la_nueva_version_y_evitar_duplicados(self):
        with carpeta_temporal() as d:
            dom,c=self.nuevo(d);e1=self.correr(dom,c,[fila('01','FC-1','10')])
            caso=dom.casos.crear({'titulo':'Revisar','origenes':[{'ejecucionId':e1['id'],'tabla':'general','filas':[0]}]})
            e2=self.correr(dom,c,[fila('02','FC-2','30'),fila('01','FC-1','10')])
            x=next(x for x in dom.mesa.listar(c['id'])['filas'] if x['comprobante']=='FC-1')
            self.assertEqual(x['casos'][0]['id'],caso['id'])
            with self.assertRaisesRegex(ValueError,'caso'):
                dom.casos.crear_seleccion({'ejecucionId':e2['id'],'tabla':'general','filas':[1]})
            self.assertEqual(len(dom.casos.listar()),1)
    def test_validar_exige_evidencia_y_controla_ediciones_simultaneas(self):
        with carpeta_temporal() as d:
            dom,c=self.nuevo(d);self.correr(dom,c,[fila('01','FC-1','10')])
            x=dom.mesa.listar(c['id'])['filas'][0]
            with self.assertRaises(ValueError):dom.mesa.editar(c['id'],x['id'],{'version':0,'estado':'validado'})
            dom.mesa.editar(c['id'],x['id'],{'version':0,'estado':'validado','validacion':'Verificado contra el original'})
            with self.assertRaises(ValueError):dom.mesa.editar(c['id'],x['id'],{'version':0,'estado':'en_analisis'})
            self.correr(dom,c,[fila('01','FC-1','11')])
            self.assertNotEqual(dom.mesa.detalle(c['id'],x['id'])['estado'],'validado')
    def test_los_fondos_no_se_mezclan_y_el_modo_clasico_es_reversible(self):
        with carpeta_temporal() as d:
            dom,c=self.nuevo(d);e=self.correr(dom,c,[fila('01','FC-1','10')])
            r=dom.mesa.listar(c['id'])
            self.assertEqual(r['total'],1)
            dom.guardar_configuracion({'mesaCierre':False})
            self.assertFalse(dom.leer_configuracion()['mesaCierre'])
            dom.guardar_configuracion({'mesaCierre':True})
            self.assertTrue(dom.leer_configuracion()['mesaCierre'])

    def test_observacion_del_resultado_muestra_analisis_sin_pisar_estados_posteriores(self):
        with carpeta_temporal() as d:
            dom,c=self.nuevo(d);e=self.correr(dom,c,[fila('01','FC-1','10')])
            t=dom.tablas(e['id']);t.marcar('general',[0],None,'Reenviar expediente a Sistemas');dom.guardar_triage(e['id'])
            x=dom.mesa.listar(c['id'])['filas'][0]
            self.assertEqual(x['estado'],'en_analisis')
            self.assertEqual(x['observacion'],'Reenviar expediente a Sistemas')
            self.assertEqual(dom.mesa.listar(c['id'],buscar='expediente')['total'],1)
            dom.mesa.editar(c['id'],x['id'],{'version':0,'estado':'validado','validacion':'Verificado','nota':'Seguimiento independiente'})
            t.marcar('general',[0],None,'Nota actualizada');dom.guardar_triage(e['id'])
            x=dom.mesa.detalle(c['id'],x['id'])
            self.assertEqual(x['estado'],'validado');self.assertEqual(x['nota'],'Seguimiento independiente')
            self.assertEqual(x['observacion'],'Nota actualizada')
