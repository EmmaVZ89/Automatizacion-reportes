import io
import unittest

import openpyxl

from app import exportar
from app.dominio import Dominio
from tests.cliente import Cliente,servidor_de_prueba
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas


class ObservacionesEnLineaTests(unittest.TestCase):
    def test_nota_de_una_fila_persiste_sin_modificar_otra_fila_ni_la_revision(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7435)
            try:
                dom=s.dominio;c=dom.crear_cierre('2026-11','2026-11-30');cliente=Cliente(s)
                for reporte,tabla in [('conciliacion_general','general'),('controles_sga','datos_anio'),('control_cheques','revisar'),('control_mora','resultado')]:
                    with self.subTest(reporte=reporte):
                        e=ejecucion_con_tablas(dom,c['id'],reporte,[(tabla,['ID','Observaciones'],[['001','Nota original del control'],['002','Otra nota del control']],['ID'],[])])
                        t=dom.tablas(e['id']);t.marcar(tabla,[0],'omitida');dom.guardar_triage(e['id'])
                        antes=dom.resumen_revision(e['id'])
                        url=f'/api/ejecuciones/{e["id"]}/triage'
                        nota='Se revisó el comprobante.\nSe solicita corrección.'
                        self.assertEqual(cliente.post(url,{'tabla':tabla,'filas':[0],'estado':None,'obs':nota})[0],200)
                        filas=dom.tablas(e['id']).consultar(tabla)['filas']
                        self.assertEqual(filas[0]['_obs'],nota);self.assertEqual(filas[0]['_estado'],'omitida')
                        self.assertEqual(filas[1]['_obs'],'');self.assertEqual(filas[0]['valores'][1],'Nota original del control')
                        self.assertEqual(dom.resumen_revision(e['id']),antes)
                        self.assertEqual(Dominio(d).tablas(e['id']).consultar(tabla)['filas'][0]['_obs'],nota)
                        self.assertEqual(cliente.post(url,{'tabla':tabla,'filas':[0],'estado':None,'obs':''})[0],200)
                        self.assertEqual(dom.tablas(e['id']).consultar(tabla)['filas'][0]['_obs'],'')
            finally:s.cerrar()

    def test_observaciones_de_mora_informativa_salen_en_excel_y_pdf(self):
        from app.informe import vista
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_mora',[('resultado',['Concepto','Valor'],[['Diferencia',10]],['Concepto'],[])])
            dom.tablas(e['id']).marcar('resultado',[0],None,'Validar con Sistemas');dom.guardar_triage(e['id'])
            for contenido in (exportar.exportar_tabla(dom,e,'resultado')[0],exportar.exportar_vista(dom,e,'resultado',{})[0]):
                w=openpyxl.load_workbook(io.BytesIO(contenido));valores=list(w.active.values)
                self.assertTrue(any('Observaciones' in fila for fila in valores))
                self.assertTrue(any('Validar con Sistemas' in fila for fila in valores))
            informe=vista(dom,e,'resultado',{},None,False)
            self.assertIn('Validar con Sistemas',str(informe))
