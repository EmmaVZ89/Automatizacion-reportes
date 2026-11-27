import unittest
from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas

class AnalisisCierreTests(unittest.TestCase):
    def test_historial_conserva_preanalisis_antes_de_cambiar_notas(self):
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID SGA','Motivo'],[['01','Diferencia']],['ID SGA'],[])])
            dom.tablas(e['id']).marcar('revisar',[0],None,'Observación del preanálisis');dom.guardar_triage(e['id'])
            caso=dom.casos.crear({'titulo':'Revisar cheque','origenes':[{'ejecucionId':e['id'],'tabla':'revisar','filas':[0]}]})
            a=dom.analisis.guardar(c['id'],{'nombre':'Preanálisis del viernes','etapa':'preanalisis'})
            dom.tablas(e['id']).marcar('revisar',[0],'revisada','Corregido el lunes');dom.guardar_triage(e['id'])
            b=dom.analisis.guardar(c['id'],{'nombre':'Cierre del lunes','etapa':'cierre'})
            primero=dom.analisis.obtener(a['id']);segundo=dom.analisis.obtener(b['id'])
            self.assertEqual(primero['observaciones'][0]['observacion'],'Observación del preanálisis')
            self.assertEqual(segundo['observaciones'][0]['observacion'],'Corregido el lunes')
            self.assertEqual(primero['casos'][0]['id'],caso['id'])
            self.assertEqual(len(Dominio(d).analisis.listar(c['id'])),2)
            self.assertTrue(dom.respaldos.archivo(a['respaldoId']).is_file())
            self.assertEqual(dom.tablas(e['id']).consultar('revisar')['filas'][0]['_obs'],'Corregido el lunes')

    def test_guardado_exige_respaldo_y_exporta_sin_cambiar_el_cierre(self):
        import io,openpyxl
        from unittest import mock
        from tests.cliente import Cliente,servidor_de_prueba
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7436)
            try:
                dom=s.dominio;c=dom.crear_cierre('2026-11','2026-11-30')
                cli=Cliente(s)
                self.assertEqual(cli.get('/api/analisis',sin_token=True)[0],403)
                with mock.patch.object(dom.respaldos,'crear',side_effect=OSError('Disco ocupado')):
                    self.assertEqual(cli.post('/api/cierres/'+c['id']+'/analisis',{'nombre':'Preanálisis'})[0],409)
                self.assertEqual(dom.analisis.listar(c['id']),[])
                estado,_,a=cli.post('/api/cierres/'+c['id']+'/analisis',{'nombre':'Etapa sin corridas','etapa':'preanalisis'})
                self.assertEqual(estado,201)
                estado,_,r=cli.get('/api/analisis/'+a['id']);self.assertEqual(estado,200);self.assertEqual(r['observaciones'],[])
                self.assertEqual(cli.get('/api/analisis/'+a['id']+'/exportar',sin_token=True)[0],403)
                estado,_,contenido=cli.get('/api/analisis/'+a['id']+'/exportar');self.assertEqual(estado,200)
                libro=openpyxl.load_workbook(io.BytesIO(contenido));self.assertIn('Resumen',libro.sheetnames);libro.close()
            finally:s.cerrar()
