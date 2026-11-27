import unittest
from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas
from tests.cliente import Cliente,servidor_de_prueba

class MesaTrabajoTests(unittest.TestCase):
    def test_tabla_y_exportacion_respetan_estado_del_analisis(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7436)
            try:
                dom=s.dominio;c=dom.crear_cierre('2026-11','2026-11-30')
                e=ejecucion_con_tablas(dom,c['id'],'conciliacion_general',[('general',['Tipo','Cliente','Comprobante','Resultado','Saldo SGA','Saldo ERP'],[['FC','01','FC-1','DIFERENCIA',10,0],['FC','02','FC-2','DIFERENCIA',20,0],['FC','03','FC-3','COINCIDE',0,0]],['Tipo','Cliente','Comprobante'],[])])
                dom.tablas(e['id']).marcar('general',[0],None,'Revisado por mí');dom.guardar_triage(e['id'])
                cli=Cliente(s);q='?mesa=1&mesaEstado=en_analisis'
                estado,_,r=cli.get('/api/ejecuciones/'+e['id']+'/tablas/general'+q)
                self.assertEqual(estado,200);self.assertEqual(r['total'],1);self.assertEqual(r['filas'][0]['valores'][2],'FC-1')
                estado,_,r=cli.get('/api/cierres/'+c['id']+'/pendientes?estado=en_analisis')
                self.assertEqual(r['grupos'][0]['ejecucionId'],e['id']);self.assertEqual(r['grupos'][0]['cantidad'],1)
                estado,_,r=cli.get('/api/ejecuciones/'+e['id']+'/tablas/general/distintos'+q+'&valoresDe=Comprobante')
                self.assertEqual([v['valor'] for v in r['valores']],['FC-1'])
                self.assertEqual(dom.mesa.filas_para_resultado(e,'general','sin_analizar'),[1])
                import io,openpyxl
                estado,_,contenido=cli.get('/api/ejecuciones/'+e['id']+'/exportar-vista'+q+'&tabla=general')
                self.assertEqual(estado,200)
                libro=openpyxl.load_workbook(io.BytesIO(contenido));texto=str(list(libro.active.values));libro.close()
                self.assertIn('FC-1',texto);self.assertNotIn('FC-2',texto)
                estado,_,html=cli.get('/api/ejecuciones/'+e['id']+'/exportar-vista'+q+'&tabla=general&formato=pdf')
                self.assertEqual(estado,200);self.assertIn(b'FC-1',html);self.assertNotIn(b'FC-2',html)

            finally:s.cerrar()

    def test_diferencia_desaparecida_se_trabaja_en_su_version_original(self):
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            cols=['Tipo','Cliente','Comprobante','Resultado','Saldo SGA','Saldo ERP']
            viejo=ejecucion_con_tablas(dom,c['id'],'conciliacion_general',[('general',cols,[['FC','01','FC-1','DIFERENCIA',10,0]],cols[:3],[])])
            ejecucion_con_tablas(dom,c['id'],'conciliacion_general',[('general',cols,[['FC','01','FC-1','COINCIDE',0,0]],cols[:3],[])])
            r=dom.mesa.listar(c['id'],estado='pendiente_validar')
            self.assertTrue(r['grupos'][0]['historico']);self.assertEqual(r['grupos'][0]['ejecucionId'],viejo['id'])
            self.assertEqual(dom.mesa.filas_para_resultado(viejo,'general','pendiente_validar'),[0])
