import json
import unittest
import zipfile
from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas

class RespaldosCierreTests(unittest.TestCase):
    def preparar(self,d):
        dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
        a=dom.agregar_archivo(c['id'],'entrada.xlsx',bytes_iter=[b'Entrada original'],reconocer=False)
        e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID SGA'],[['001']],['ID SGA'],[])])
        dom.asignar_entradas(e['id'],{'sga':[a['id']]})
        dom.tablas(e['id']).marcar('revisar',[0],None,'Analizado antes de actualizar');dom.guardar_triage(e['id'])
        caso=dom.casos.crear({'titulo':'Pedido guardado','origenes':[{'ejecucionId':e['id'],'tabla':'revisar','filas':[0]}]},archivo=('analisis.xlsx',b'Archivo analizado'))
        return dom,c,e,caso
    def test_vaciar_conserva_casos_y_permite_restaurar_archivos_y_revision(self):
        with carpeta_temporal() as d:
            dom,c,e,caso=self.preparar(d)
            r=dom.respaldos.vaciar(c['id'])
            self.assertFalse(dom.archivos_de(c['id']));self.assertFalse(dom.listar_ejecuciones(c['id']))
            self.assertEqual(dom.casos.obtener(caso['id']),caso)
            restaurado=dom.respaldos.restaurar(r['respaldo']['id'])
            self.assertEqual(restaurado['cierreId'],c['id'])
            self.assertEqual(len(dom.archivos_de(c['id'])),1)
            self.assertEqual(dom.tablas(e['id']).consultar('revisar')['filas'][0]['_obs'],'Analizado antes de actualizar')
            self.assertEqual(dom.casos.obtener(caso['id']),caso)
            self.assertEqual(len(Dominio(d).listar_ejecuciones(c['id'])),1)
    def test_no_vacia_si_falla_el_respaldo_y_no_borra_reporte_activo(self):
        from unittest import mock
        with carpeta_temporal() as d:
            dom,c,e,_=self.preparar(d)
            with mock.patch.object(dom.respaldos,'crear',side_effect=OSError('Disco ocupado')):
                with self.assertRaises(OSError):dom.respaldos.vaciar(c['id'])
            self.assertEqual(len(dom.archivos_de(c['id'])),1)
            dom.actualizar_estado(e['id'],'corriendo')
            with self.assertRaises(ValueError):dom.respaldos.vaciar(c['id'])
            self.assertEqual(len(dom.listar_ejecuciones(c['id'])),1)
    def test_rechaza_respaldo_alterado_y_no_toca_otro_cierre(self):
        with carpeta_temporal() as d:
            dom,c,e,_=self.preparar(d);otro=dom.crear_cierre('2026-10','2026-10-31')
            copia=dom.respaldos.crear(c['id'],'Prueba')
            ruta=dom.respaldos.archivo(copia['id'])
            with zipfile.ZipFile(ruta,'a') as z:z.writestr('../casos.json','{}')
            with self.assertRaises(ValueError):dom.respaldos.restaurar(copia['id'])
            self.assertIsNotNone(dom.obtener_cierre(otro['id']))
            self.assertIsNotNone(dom.obtener_ejecucion(e['id']))
