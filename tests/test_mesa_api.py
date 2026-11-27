import time
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from app.dominio import Dominio
from tests.cliente import Cliente,servidor_de_prueba
from tests.fixtures import carpeta_temporal
from tests.test_exportar import ejecucion_con_tablas

class MesaApiTests(unittest.TestCase):
    def test_pendientes_analisis_copias_y_recuperacion_requieren_acceso(self):
        with carpeta_temporal() as d:
            s=servidor_de_prueba(d,puerto=7434)
            try:
                dom=s.dominio;c=dom.crear_cierre('2026-11','2026-11-30')
                e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID SGA','Motivo'],[['001','Revisar estado']],['ID SGA'],[])])
                cliente=Cliente(s);base='/api/cierres/'+c['id']
                self.assertEqual(cliente.get(base+'/pendientes',sin_token=True)[0],403)
                status,_,lista=cliente.get(base+'/pendientes');self.assertEqual(status,200)
                x=lista['filas'][0]
                self.assertEqual(cliente.patch(base+'/pendientes/'+x['id'],{'version':0,'estado':'en_analisis','nota':'Revisar el original'})[0],200)
                estado,_,filas=cliente.get('/api/ejecuciones/'+e['id']+'/seguimiento?tabla=revisar&filas=0')
                self.assertEqual(estado,200);self.assertEqual(filas['0']['estado'],'en_analisis')
                self.assertEqual(cliente.post(base+'/vaciar',{})[0],400)
                status,_,r=cliente.post(base+'/vaciar',{'confirmar':True});self.assertEqual(status,200)
                copia=r['respaldo']['id']
                self.assertEqual(cliente.get('/api/respaldos/'+copia+'/descargar',sin_token=True)[0],403)
                self.assertEqual(cliente.post('/api/respaldos/'+copia+'/restaurar',{'confirmar':True})[0],200)
                self.assertEqual(cliente.get(base+'/pendientes')[2]['filas'][0]['nota'],'Revisar el original')
            finally:s.cerrar()

    def test_generar_dos_veces_no_crea_dos_pedidos_abiertos(self):
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID SGA'],[['001']],['ID SGA'],[])])
            origen={'ejecucionId':e['id'],'tabla':'revisar','filas':[0]}
            def crear():
                try:return dom.casos.generar(origen,'analizado.xlsx',b'Archivo de prueba')
                except ValueError:return None
            with mock.patch('app.extracto_caso.preparar',return_value=None),ThreadPoolExecutor(max_workers=2) as pool:
                resultado=list(pool.map(lambda _:crear(),range(2)))
            self.assertEqual(sum(x is not None for x in resultado),1)
            self.assertEqual(len(dom.casos.listar()),1)

    def test_el_indice_se_reutiliza_y_la_pagina_no_carga_todo_en_memoria(self):
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID SGA','Motivo'],[[str(n),'Diferencia'] for n in range(25000)],['ID SGA'],[])])
            antes=time.monotonic();r=dom.mesa.listar(c['id'],cantidad=25)
            self.assertEqual(r['total'],25000);self.assertEqual(len(r['filas']),25)
            indice=dom.mesa._indice(c['id']);sello=indice.stat().st_mtime_ns
            otra=dom.mesa.listar(c['id'],desde=100,cantidad=25)
            self.assertEqual(len(otra['filas']),25);self.assertEqual(indice.stat().st_mtime_ns,sello)
            print('Mi cierre: 25.000 diferencias, página de 25, índice reutilizado, %.2f s.'%(time.monotonic()-antes))

    def test_preparar_original_lento_no_bloquea_casos_ni_mi_cierre(self):
        import threading
        with carpeta_temporal() as d:
            dom=Dominio(d);c=dom.crear_cierre('2026-11','2026-11-30')
            e=ejecucion_con_tablas(dom,c['id'],'control_cheques',[('revisar',['ID SGA'],[['001']],['ID SGA'],[])])
            origen={'ejecucionId':e['id'],'tabla':'revisar','filas':[0]}
            iniciada=threading.Event();continuar=threading.Event()
            def preparar(*args):
                iniciada.set()
                if not continuar.wait(5):raise RuntimeError('La prueba no liberó la preparación')
                return None
            with mock.patch('app.extracto_caso.preparar',side_effect=preparar),ThreadPoolExecutor(max_workers=3) as pool:
                crear=pool.submit(dom.casos.crear_seleccion,origen)
                try:
                    self.assertTrue(iniciada.wait(2))
                    casos=pool.submit(dom.casos.listar)
                    pendientes=pool.submit(dom.mesa.listar,c['id'])
                    self.assertEqual(casos.result(timeout=1),[])
                    self.assertEqual(pendientes.result(timeout=1)['total'],1)
                finally:continuar.set()
                self.assertEqual(crear.result(timeout=3)['estado'],'borrador')
            self.assertEqual(len(dom.casos.listar()),1)

    def test_extracto_lento_permite_editar_y_no_pisa_una_edicion_nueva(self):
        import threading
        from app.casos import ConflictoCaso
        with carpeta_temporal() as d:
            dom=Dominio(d);caso=dom.casos.crear({'titulo':'Caso de prueba'})
            iniciada=threading.Event();continuar=threading.Event()
            def preparar(*args):
                iniciada.set()
                if not continuar.wait(5):raise RuntimeError('La prueba no liberó la preparación')
                return {'nombre':'original.xlsx','contenido':b'Original sintetico','fuentes':[]}
            with mock.patch('app.extracto_caso.preparar',side_effect=preparar),ThreadPoolExecutor(max_workers=2) as pool:
                extraer=pool.submit(dom.casos.guardar_extracto,caso['id'],caso['version'])
                try:
                    self.assertTrue(iniciada.wait(2))
                    editar=pool.submit(dom.casos.editar,caso['id'],{'version':caso['version'],'observaciones':'Nota nueva'})
                    self.assertEqual(editar.result(timeout=1)['observaciones'],'Nota nueva')
                finally:continuar.set()
                with self.assertRaises(ConflictoCaso):extraer.result(timeout=2)
            guardado=dom.casos.obtener(caso['id'])
            self.assertEqual(guardado['observaciones'],'Nota nueva')
            self.assertFalse(guardado.get('extractoOriginal'))
