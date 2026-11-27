"""Presentación local para la ventana de escritorio; conserva los datos y el ejecutor."""
import hmac
import json
import os
import queue
import secrets
import threading
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.reportes.descarga_facturas.reporte import REPORTE
from . import VERSION
from .datos import TABLAS, validar
from .proceso import Proceso

WEB = Path(__file__).with_name('web')


class Controlador:
    def __init__(self, datos, elegir=None, simular=None):
        self.datos, self.elegir, self.simular = datos, elegir, simular
        self.proceso = Proceso(datos)
        self.listados = []
        self.seleccionado = None
        self.preparando = False
        self.cerrar = threading.Event()
        self.lock = threading.RLock()
        self.registro, self.mensaje, self.error = [], '', ''
        self.avance, self.espera = 0, None

    @property
    def activo(self):
        return self.preparando or self.proceso.proceso is not None

    def procesar_eventos(self):
        with self.lock:
            for _ in range(500):
                try:
                    e = self.proceso.eventos.get_nowait()
                except queue.Empty:
                    break
                tipo = e.get('t')
                if tipo in ('log', 'paso', 'error'):
                    self.registro = (self.registro + [e.get('m', '')])[-300:]
                    if tipo != 'log':
                        self.mensaje = e.get('m', '')
                    if tipo == 'error':
                        self.error = e.get('m', '')
                elif tipo == 'progreso':
                    self.avance = e.get('v', 0)
                    self.mensaje = e.get('m') or self.mensaje
                elif tipo == 'esperar':
                    self.espera, self.mensaje = e['id'], e.get('m', '')
                elif tipo == 'fin':
                    self.espera = None
                    if e['trabajo']['estado'] == 'terminada':
                        self.avance = 1

    def trabajo(self, consulta=None):
        identificador = (consulta or {}).get('id', [self.seleccionado])[0]
        if not identificador:
            return None
        trabajo = self.datos.leer(identificador)
        if not isinstance(trabajo, dict):
            raise ValueError('No se encontró esa descarga en el historial.')
        return trabajo

    def estado(self):
        with self.lock:
            self.procesar_eventos()
            opciones = {p['clave']: p.get('default', '') for p in REPORTE['parametros']}
            opciones.update(self.datos.configuracion())
            return dict(version=VERSION, activo=self.activo, preparando=self.preparando,
                        esperando=bool(self.espera), mensaje=self.mensaje, error=self.error,
                        avance=self.avance, registro=list(self.registro), opciones=opciones,
                        listados=[Path(p).name for p in self.listados], trabajo=self.trabajo())

    def iniciar(self, cuerpo):
        if self.activo or self.cerrar.is_set():
            raise ValueError('Ya hay una descarga en curso. Esperá a que termine.')
        if not isinstance(cuerpo, dict) or any(not isinstance(v, str) for v in cuerpo.values()):
            raise ValueError('Revisá las opciones de la descarga.')
        opciones = validar(self.listados, {k: cuerpo.get(k, '') for k in ('origen','sitio','biblioteca','destino','desde','hasta','concepto')})
        archivos = list(self.listados)
        self.preparando = True
        self.registro, self.error, self.espera, self.avance = [], '', None, 0
        self.mensaje = 'Preparando una copia de los listados…'

        def preparar():
            try:
                trabajo = self.datos.crear(archivos, opciones)
                with self.lock:
                    self.seleccionado = trabajo['id']
                    if self.cerrar.is_set():
                        trabajo['estado'] = 'cancelada'
                        self.datos.guardar(trabajo)
                    else:
                        self.proceso.iniciar(trabajo, simular=self.simular)
                        self.mensaje = 'Iniciando la descarga…'
            except Exception:
                (self.datos.raiz/'error.log').write_text(traceback.format_exc(), encoding='utf-8')
                with self.lock:
                    self.error = 'No se pudo preparar la descarga. Revisá los archivos, el espacio y los permisos de la carpeta.'
            finally:
                with self.lock:
                    self.preparando = False
        threading.Thread(target=preparar, daemon=True).start()

    def accion(self, ruta, cuerpo):
        if ruta == '/api/elegir':
            if self.activo:
                raise ValueError('Esperá a que termine la descarga para cambiar los archivos.')
            tipo = cuerpo.get('tipo')
            if tipo not in ('listados', 'destino', 'configuracion') or not self.elegir:
                raise ValueError('Abrí la aplicación para elegir archivos.')
            valor = self.elegir(tipo)
            with self.lock:
                if self.activo:
                    raise ValueError('Esperá a que termine la descarga.')
                if tipo == 'listados' and valor:
                    nuevos = list(dict.fromkeys(self.listados + list(valor)))
                    if len(nuevos) > 10:
                        raise ValueError('Elegí hasta diez listados por descarga.')
                    self.listados = nuevos
                if tipo == 'configuracion' and valor:
                    return dict(opciones=self.datos.importar_opciones(valor))
            return dict(valor=valor if tipo == 'destino' else '')
        with self.lock:
            self.procesar_eventos()
            if ruta == '/api/iniciar':
                self.iniciar(cuerpo)
            elif ruta == '/api/continuar':
                if self.espera:
                    self.proceso.continuar(self.espera)
                    self.espera = None
            elif ruta == '/api/cancelar':
                self.proceso.cancelar()
                self.espera = None
            elif ruta == '/api/quitar':
                if self.activo:
                    raise ValueError('Esperá a que termine la descarga.')
                indice = int(cuerpo['indice'])
                if not 0 <= indice < len(self.listados):
                    raise ValueError('Elegí un listado de la lista.')
                self.listados.pop(indice)
            elif ruta == '/api/seleccionar':
                if self.activo:
                    raise ValueError('Esperá a que termine la descarga para abrir una anterior.')
                trabajo = self.trabajo({'id':[cuerpo['id']]})
                self.seleccionado = trabajo['id']
                self.error, self.mensaje, self.registro = '', '', []
            elif ruta == '/api/tema':
                tema = cuerpo.get('tema')
                if tema not in ('claro', 'oscuro'):
                    raise ValueError('Elegí un tema válido.')
                self.datos.guardar_configuracion({'tema':tema})
            elif ruta == '/api/abrir':
                trabajo = self.trabajo({'id':[cuerpo.get('id') or self.seleccionado]})
                ruta = Path(trabajo['destino']) if trabajo else Path(self.datos.configuracion().get('destino') or '')
                if not ruta.is_dir() or (not trabajo and not self.datos.configuracion().get('destino')):
                    raise ValueError('Elegí primero una carpeta destino existente.')
                os.startfile(str(ruta))
            elif ruta == '/api/salir':
                self.cerrar.set()
                self.proceso.cancelar()
            else:
                raise KeyError(ruta)
        return dict(ok=True)

    def tabla(self, consulta):
        with self.lock:
            trabajo = self.trabajo(consulta)
            if not trabajo:
                return dict(columnas=[], filas=[], total=0)
            tabla = consulta.get('tabla', ['descarga'])[0]
            if tabla not in TABLAS:
                raise ValueError('Elegí una tabla de resultados.')
            desde = max(0, int(consulta.get('desde', ['0'])[0]))
            columnas, filas, total = self.datos.resultados(trabajo, tabla, desde, consulta.get('buscar', [''])[0][:200])
            return dict(columnas=columnas, filas=filas, total=total)

    def archivo(self, consulta):
        with self.lock:
            trabajo = self.trabajo(consulta)
            if not trabajo:
                raise ValueError('Elegí una descarga del historial.')
            tipo = consulta.get('tipo', ['descarga'])[0]
            if tipo == 'registro':
                ruta = self.datos.carpeta(trabajo)/'registro.log'
            elif tipo in TABLAS:
                ruta = self.datos.carpeta(trabajo)/'salidas'/TABLAS[tipo]
            else:
                raise ValueError('Elegí un archivo de esta descarga.')
            if not ruta.is_file():
                raise ValueError('Todavía no se generó ese archivo.')
            return ruta


def crear_servidor(controlador):
    clave, proteccion = secrets.token_urlsafe(32), secrets.token_urlsafe(32)

    class Servidor(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def responder(self, estado, contenido, mime='application/json; charset=utf-8', cookie=None, nombre=None):
            datos = json.dumps(contenido, ensure_ascii=False).encode('utf-8') if mime.startswith('application/json') else contenido
            self.send_response(estado)
            for k, v in {'Content-Type':mime, 'Content-Length':str(len(datos)), 'Cache-Control':'no-store',
                         'X-Content-Type-Options':'nosniff', 'Referrer-Policy':'no-referrer',
                         'Content-Security-Policy':"default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}.items():
                self.send_header(k, v)
            if cookie:
                self.send_header('Set-Cookie', cookie)
            if nombre:
                self.send_header('Content-Disposition', f'attachment; filename="{nombre}"')
            self.end_headers()
            try:
                self.wfile.write(datos)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass

        def origen_valido(self, obligatorio=False):
            host = f'127.0.0.1:{self.server.server_port}'
            origen = self.headers.get('Origin')
            return self.headers.get('Host') == host and (origen == 'http://'+host or (not obligatorio and not origen))

        def autorizado(self):
            try:
                cookie = SimpleCookie(self.headers.get('Cookie', ''))
                return hmac.compare_digest(cookie[f'facturas_{self.server.server_port}'].value, clave)
            except (KeyError, ValueError):
                return False

        def do_GET(self):
            if not self.origen_valido():
                return self.responder(403, dict(error='Abrí esta ventana desde la aplicación.'))
            url = urlsplit(self.path)
            recursos = {'/':('index.html','text/html; charset=utf-8'), '/estilos.css':('estilos.css','text/css; charset=utf-8'),
                        '/interfaz.css':('interfaz.css','text/css; charset=utf-8'), '/interfaz.js':('interfaz.js','text/javascript; charset=utf-8'),
                        '/roboto-latin.woff2':('roboto-latin.woff2','font/woff2'), '/favicon.svg':('favicon.svg','image/svg+xml')}
            if url.path in recursos:
                nombre, mime = recursos[url.path]
                return self.responder(200, (WEB/nombre).read_bytes(), mime)
            if not self.autorizado():
                return self.responder(401, dict(error='Volvé a abrir la aplicación para continuar.'))
            try:
                consulta = parse_qs(url.query)
                if url.path == '/api/estado':
                    return self.responder(200, {**controlador.estado(), 'proteccion':proteccion})
                if url.path == '/api/historial':
                    return self.responder(200, controlador.datos.historial())
                if url.path == '/api/tabla':
                    return self.responder(200, controlador.tabla(consulta))
                if url.path == '/api/archivo':
                    ruta = controlador.archivo(consulta)
                    return self.responder(200, ruta.read_bytes(), 'application/octet-stream', nombre=ruta.name)
            except (ValueError, KeyError, OSError):
                return self.responder(404, dict(error='No se pudo leer ese resultado. Elegí una descarga del historial.'))
            self.responder(404, dict(error='No se encontró ese archivo.'))

        def do_POST(self):
            if not self.origen_valido(obligatorio=True):
                return self.responder(403, dict(error='Abrí esta ventana desde la aplicación.'))
            ruta = urlsplit(self.path).path
            if ruta != '/sesion' and (not self.autorizado() or not hmac.compare_digest(self.headers.get('X-Proteccion',''), proteccion)):
                return self.responder(403, dict(error='Volvé a abrir la aplicación para continuar.'))
            try:
                largo = int(self.headers.get('Content-Length','0'))
                if not 0 < largo <= 65536:
                    raise ValueError('Revisá las opciones de esta acción.')
                cuerpo = json.loads(self.rfile.read(largo))
                if not isinstance(cuerpo, dict):
                    raise ValueError('Revisá las opciones de esta acción.')
                if ruta == '/sesion':
                    valor = cuerpo.get('clave','')
                    if not isinstance(valor, str) or not hmac.compare_digest(valor, clave):
                        return self.responder(403, dict(error='Volvé a abrir la aplicación para continuar.'))
                    cookie = f'facturas_{self.server.server_port}={clave}; HttpOnly; SameSite=Strict; Path=/'
                    return self.responder(200, dict(ok=True), cookie=cookie)
                return self.responder(200, controlador.accion(ruta, cuerpo))
            except (json.JSONDecodeError, KeyError, TypeError):
                self.responder(400, dict(error='Revisá los archivos y las opciones de esta acción.'))
            except ValueError as exc:
                self.responder(400, dict(error=str(exc)))
            except OSError:
                self.responder(400, dict(error='No se pudo completar la acción. Revisá la carpeta elegida y sus permisos.'))

    servidor = Servidor(('127.0.0.1', 0), Handler)
    return servidor, f'http://127.0.0.1:{servidor.server_port}', clave
