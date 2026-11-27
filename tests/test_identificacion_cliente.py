import csv
import sqlite3
import unittest
from tests.fixtures import carpeta_temporal
from app.reportes.conciliacion_general import excel

class IdentificacionTests(unittest.TestCase):
    def test_identidad_unica_por_cliente_y_fondo_sin_cambiar_saldos(self):
        with carpeta_temporal() as d:
            p=d/'datos.csv'
            cab=['Tipo','Cliente','Comprobante','CUIT','Razon social','Fondo','Resultado','Saldo SGA','Saldo ERP','Observaciones']
            rows=[['FACTURA','001','FC1','201','Socio','F1','COINCIDE','5','5',''],
                  ['SR','001','SR1','','','F1','SOLO ERP','','8','Original'],
                  ['SR','001','SR2','','','F2','SOLO ERP','','9',''],
                  ['SR','01','SR3','','','F1','SOLO ERP','','10',''],
                  ['FACTURA','002','FC2','202','Nombre A','F1','COINCIDE','1','1',''],
                  ['FACTURA','002','FC3','203','Nombre B','F1','COINCIDE','2','2',''],
                  ['SR','002','SR4','','','F1','SOLO ERP','','11','']]
            with p.open('w',newline='',encoding='utf-8') as f:
                w=csv.writer(f,delimiter=';');w.writerow(cab);w.writerows(rows)
            result=list(excel.filas_detalle(p))[1:]
            self.assertEqual(result[1][3:5],['201','Socio'])
            self.assertIn('Original',result[1][-1])
            for i in [2,3,6]: self.assertEqual(result[i][3:5],['',''])
            for before,after in zip(rows,result):
                self.assertEqual(before[:3],after[:3]);self.assertEqual(before[5:9],after[5:9])
            with p.open(encoding='utf-8') as original:
                self.assertEqual(list(csv.reader(original,delimiter=';'))[1:],rows)

    def test_conflicto_en_movimientos_originales_impide_completar(self):
        with carpeta_temporal() as d:
            p=d/'datos.csv'
            p.write_text('Tipo;Cliente;Comprobante;CUIT;Razon social;Fondo;Resultado;Observaciones\nSR;1;SR1;;;F;SOLO ERP;\n',encoding='utf-8')
            with sqlite3.connect(d/'trazabilidad.sqlite') as con:
                con.execute('CREATE TABLE filas(sistema,cliente,cuit,razon)')
                con.executemany('INSERT INTO filas VALUES(?,?,?,?)',[('SGA','1','201','A'),('SGA','1','202','B')])
            self.assertEqual(list(excel.filas_detalle(p))[1][3:5],['',''])

    def test_resultado_guardado_conserva_clave_revision_y_observacion_personal(self):
        from unittest.mock import patch
        from app.reportes._comun import protocolo
        from app.reportes._comun.salidas import Volcador
        from app.reportes.conciliacion_general.identificacion import completar_guardado
        from app.tablas import Tablas
        with carpeta_temporal() as d:
            ruta=d/'resultados.sqlite'
            with patch.object(protocolo,'ACTIVO',False), Volcador(ruta) as v:
                v.tabla('general',['Cliente','Comprobante','CUIT','Razon social','Fondo','Observaciones','Saldo ERP'],
                        [['1','FC1','201','Socio','F','','0'],['1','SR1','','','F','Del sistema','7']],['Cliente','Comprobante'])
            t=Tablas(ruta);t.marcar('general',[1],'omitida','Nota personal')
            antes=t.consultar('general')['filas'][1]
            from app.mesa_cierre import huella
            con=sqlite3.connect(ruta)
            cab=[r[0] for r in con.execute("SELECT nombre FROM _columnas WHERE tabla='general' ORDER BY posicion")]
            con.close()
            firma_original=huella(dict(zip(cab,antes['valores'])))
            completar_guardado(ruta,d/'ausente.sqlite')
            completar_guardado(ruta,d/'ausente.sqlite')
            despues=t.consultar('general')['filas'][1]
            self.assertEqual(despues['valores'][2:4],['201','Socio'])
            for c in ['_fila','_estado','_obs']:self.assertEqual(antes[c],despues[c])
            self.assertEqual(despues['valores'][-1],'7')
            with sqlite3.connect(ruta) as con:
                self.assertEqual(con.execute('SELECT firma FROM _identificacion_firmas WHERE fila=1').fetchone()[0],firma_original)

    def test_completar_nombre_no_reinicia_el_estado_del_analisis_guardado(self):
        from unittest.mock import patch
        from app.dominio import Dominio
        from tests.test_exportar import ejecucion_con_tablas
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            columnas=['Tipo','Cliente','Comprobante','CUIT','Razon social','Fondo','Saldo SGA','Saldo ERP','Resultado','Observaciones']
            with patch('app.reportes.conciliacion_general.identificacion.completar_guardado'):
                e=ejecucion_con_tablas(dom,c['id'],'conciliacion_general',[('general',columnas,
                    [['FACTURA','01','FC1','201','Socio','F',0,0,'COINCIDE',''],['SR','01','SR1','','','F','',7,'SOLO ERP','']],['Tipo','Cliente','Comprobante'],[])])
                x=dom.mesa.listar(c['id'])['filas'][0]
                dom.mesa.editar(c['id'],x['id'],{'version':0,'estado':'en_analisis','nota':'Nota previa'})
            despues=dom.mesa.detalle(c['id'],x['id'])
            self.assertEqual(despues['estado'],'en_analisis')
            self.assertEqual(despues['nota'],'Nota previa')
            self.assertEqual(despues['datos']['Razon social'],'Socio')
