import io
import unittest
import openpyxl
from app.dominio import Dominio
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas
from tests.cliente import Cliente,servidor_de_prueba

class HistorialCasosTests(unittest.TestCase):
    def test_historial_expone_identidad_sin_enviar_filas_ni_historial_completos(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7436)
            try:
                dom=s.dominio;c=dom.crear_cierre('2026-11','2026-11-30')
                e=ejecucion_con_tablas(dom,c['id'],'controles_sga',[('datos_anio',['CodigoEmpresa','NumeroFactura','CUIT','RazonSocial'],[['01','FC-001','003012345678','Socio de prueba']],['CodigoEmpresa','NumeroFactura'],[])])
                caso=dom.casos.crear({'titulo':'Revisar','origenes':[{'ejecucionId':e['id'],'tabla':'datos_anio','filas':[0]}]})
                estado,_,lista=Cliente(s).get('/api/casos')
                self.assertEqual(estado,200)
                self.assertEqual(lista[0]['identificaciones'],[{'comprobante':'FC-001','cuit':'003012345678','razonSocial':'Socio de prueba'}])
                self.assertNotIn('historial',lista[0]);self.assertNotIn('filas',lista[0]['origenes'][0])
                self.assertIn('filas',dom.casos.obtener(caso['id'])['origenes'][0])
            finally:s.cerrar()

    def test_caso_manual_recupera_identidad_del_excel_adjunto(self):
        with carpeta_temporal() as d:
            dom=Dominio(d);w=openpyxl.Workbook();h=w.active
            h.append(['Comprobante','CUIT','Razon social']);h.append(['FC-002','20123456789','Socio dos'])
            h.append(['FC-002','20123456789','Socio dos'])
            f=io.BytesIO();w.save(f);w.close()
            c=dom.casos.crear({'titulo':'Pedido manual'},archivo=('analizado.xlsx',f.getvalue()))
            self.assertEqual(dom.casos.identificaciones(c),[{'comprobante':'FC-002','cuit':'20123456789','razonSocial':'Socio dos'}])
            self.assertEqual(dom.casos.identificaciones(c),dom.casos.identificaciones(c))
