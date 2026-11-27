"""Mismo diseño que cierre, datos anteriores y ejecución aislada desde escritorio."""
import http.cookiejar
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPCookieProcessor

from app.almacen import escribir_json_atomico
from app_facturas.datos import Datos
from app_facturas.web import Controlador, crear_servidor
from tests.fixtures import carpeta_temporal, xlsx_openpyxl
from tests.test_descarga_facturas import _factura, HAY_PDFPLUMBER

RAIZ = Path(__file__).resolve().parents[1]


class InterfazFacturasTests(unittest.TestCase):
    def test_conserva_tema_y_destino_si_se_guardan_al_mismo_tiempo(self):
        with carpeta_temporal() as d:
            datos=Datos(d/'datos')
            with ThreadPoolExecutor(max_workers=2) as hilos:
                tareas=[hilos.submit(datos.guardar_configuracion,{'tema':'oscuro'}),
                        hilos.submit(datos.guardar_configuracion,{'destino':str(d)})]
                for tarea in tareas:tarea.result(timeout=5)
            self.assertEqual(datos.configuracion(),{'tema':'oscuro','destino':str(d)})

    def test_comparte_estilos_fuente_e_iconos_con_cierre(self):
        web = RAIZ / 'app_facturas/web'
        self.assertEqual((web/'estilos.css').read_bytes(), (RAIZ/'app/web/estilos.css').read_bytes())
        self.assertEqual((web/'roboto-latin.woff2').read_bytes(), (RAIZ/'app/web/roboto-latin.woff2').read_bytes())
        html = (web/'index.html').read_text(encoding='utf-8')
        for paso in ('Archivos', 'Opciones', 'Ejecución', 'Resultados', 'Exportar'):
            self.assertIn(paso, html)
        self.assertIn('data-tema="claro"', html)
        self.assertIn('id="i-factura"', html)
        self.assertNotIn('innerHTML', (web/'interfaz.js').read_text(encoding='utf-8'))

    def test_ventana_local_protegida_y_tablas_del_historial(self):
        with carpeta_temporal() as d:
            c = Controlador(Datos(d/'datos'))
            servidor, url, clave = crear_servidor(c)
            hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
            hilo.start()
            cliente = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def pedir(ruta, datos=None, **cabeceras):
                contenido = json.dumps(datos).encode() if datos is not None else None
                req = Request(url+ruta, data=contenido, headers={'Origin': url, 'Content-Type':'application/json', **cabeceras})
                return cliente.open(req, timeout=5)
            try:
                with self.assertRaises(HTTPError) as error:
                    pedir('/api/estado')
                self.assertEqual(error.exception.code, 401)
                error.exception.close()
                pedir('/sesion', {'clave':clave}).close()
                with pedir('/api/estado') as respuesta:
                    estado = json.load(respuesta)
                with self.assertRaises(HTTPError) as error:
                    pedir('/api/tema', {'tema':'oscuro'})
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                pedir('/api/tema', {'tema':'oscuro'}, **{'X-Proteccion':estado['proteccion']}).close()
                self.assertEqual(c.datos.configuracion()['tema'], 'oscuro')
                with self.assertRaises(HTTPError) as error:
                    pedir('/api/tabla?id=../../otro&tabla=descarga')
                error.exception.close()
                with self.assertRaises(HTTPError) as error:
                    pedir('/../datos/configuracion.json')
                error.exception.close()
                with self.assertRaises(HTTPError) as error:
                    pedir('/api/estado', Origin='https://otro.ejemplo')
                error.exception.close()
            finally:
                servidor.shutdown()
                servidor.server_close()
                hilo.join(timeout=5)

    @unittest.skipUnless(HAY_PDFPLUMBER, 'Requiere lectura de PDF')
    def test_mantiene_historial_tema_importacion_y_descarga_original(self):
        with carpeta_temporal() as d:
            datos = Datos(d/'datos')
            escribir_json_atomico(datos.raiz/'configuracion.json', {'tema':'oscuro'})
            archivo = xlsx_openpyxl(d/'Listado.xlsx', [('Hoja', [['CUIT','NumeroFactura'],
                ['20123456789','FC-A000100000001'], ['incorrecto','sin numero']])])
            pdfs = d/'pdfs'/'20123456789'
            pdfs.mkdir(parents=True)
            pdf = _factura('FC-A000100000001', '05/10/2026', ['SERVICIO'])
            (pdfs/'FC-A000100000001.pdf').write_bytes(pdf)
            c = Controlador(datos, elegir=lambda tipo: [str(archivo)], simular=pdfs.parent)
            c.accion('/api/elegir', {'tipo':'listados'})
            c.accion('/api/iniciar', {'origen':'https://ejemplo.sharepoint.com','sitio':'/sites/Prueba',
                'biblioteca':'/sites/Prueba/Comprobantes','destino':str(d)})
            limite = time.monotonic()+20
            while time.monotonic() < limite:
                estado = c.estado()
                if estado['esperando']:
                    c.accion('/api/continuar', {})
                if not estado['activo']:
                    break
                time.sleep(.05)
            self.assertEqual(c.estado()['trabajo']['estado'], 'terminada')
            self.assertEqual(datos.configuracion()['tema'], 'oscuro')
            self.assertEqual((d/'SERVICIO/FC-A000100000001.pdf').read_bytes(), pdf)
            anterior = datos.historial()[0]['id']
            c.accion('/api/seleccionar', {'id':anterior})
            self.assertEqual(c.tabla({'tabla':['descarga'],'buscar':['Copiada']})['total'], 1)
            self.assertEqual(c.tabla({'tabla':['entrada_a_revisar']})['total'], 1)
            self.assertTrue(c.archivo({'id':[anterior],'tipo':['registro']}).is_file())
