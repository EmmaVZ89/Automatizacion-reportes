import unittest
from app.tablas import Tablas
from tests.test_tablas import volcar_ejemplo
from tests.fixtures import carpeta_temporal

class MisObservacionesTests(unittest.TestCase):
    def test_filtrar_buscar_ordenar_y_exportar_mis_notas(self):
        with carpeta_temporal() as d:
            p=d/'r.sqlite';volcar_ejemplo(p);t=Tablas(p)
            t.marcar('general',[0],None,'Reenviar a Sistemas')
            t.marcar('general',[1],None,'Revisar expediente')
            self.assertEqual(t.consultar('general',filtros={'_obs':['']})['total'],2)
            self.assertEqual(t.consultar('general',filtros={'_obs':{'excluir':['']}})['total'],2)
            self.assertEqual(t.consultar('general',filtro='expediente',columna_filtro='_obs')['total'],1)
            r=t.distintos('general','_obs',buscar='Revisar')
            self.assertEqual(r['valores'],[{'valor':'Revisar expediente','cantidad':1}])
            self.assertEqual(len(list(t.filas_vista('general',filtros={'_obs':['Revisar expediente']}))),1)
