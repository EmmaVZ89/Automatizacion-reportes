"""Configuración e historial propios, separados de los cierres mensuales."""
import csv
import json
import os
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.almacen import escribir_json_atomico

PERSISTIR = ('origen', 'sitio', 'biblioteca', 'destino')
TABLAS = {'descarga': 'descarga.csv', 'entrada_a_revisar': 'entrada_a_revisar.csv'}
ESTADOS_ACTIVOS = ('preparando', 'corriendo', 'esperando', 'cancelando')


def carpeta_datos():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home())
    return base / 'DescargaDeFacturas' / 'datos'


def leer(ruta, defecto=None):
    try:
        return json.loads(Path(ruta).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return defecto


def validar(archivos, opciones):
    if not 1 <= len(archivos) <= 10:
        raise ValueError('Elegí entre uno y diez listados Excel.')
    for archivo in archivos:
        p = Path(archivo)
        if not p.is_file() or p.suffix.lower() not in ('.xlsx', '.xlsm'):
            raise ValueError(f'No se puede leer {p.name}. Elegí un listado .xlsx o .xlsm.')
    valores = {k: str(v).strip() for k, v in opciones.items()}
    origen = urlsplit(valores.get('origen', ''))
    if (origen.scheme != 'https' or not origen.hostname or origen.username or origen.password
            or origen.path not in ('', '/') or origen.query or origen.fragment):
        raise ValueError('Ingresá la dirección de SharePoint con https y sólo el dominio, sin la ruta del sitio.')
    valores['origen'] = valores['origen'].rstrip('/')
    for clave in ('sitio', 'biblioteca'):
        ruta = valores.get(clave, '')
        if not ruta.startswith('/') or '\\' in ruta or '?' in ruta or '#' in ruta or '..' in ruta.split('/'):
            raise ValueError('La ruta del sitio y la biblioteca deben empezar con / y pertenecer a SharePoint.')
    if not Path(valores.get('destino', '')).is_dir() or not valores.get('destino'):
        raise ValueError('Elegí una carpeta destino existente.')
    for clave in ('desde', 'hasta'):
        valor = valores.get(clave, '')
        if valor:
            try:
                formato = '%d/%m/%Y' if '/' in valor else '%Y-%m-%d'
                valores[clave] = datetime.strptime(valor, formato).date().isoformat()
            except ValueError:
                raise ValueError('Escribí las fechas como día/mes/año, por ejemplo 31/10/2026.') from None
    if valores.get('desde') and valores.get('hasta') and valores['desde'] > valores['hasta']:
        raise ValueError('La fecha Desde debe ser anterior o igual a Hasta.')
    return valores


class Datos:
    def __init__(self, raiz=None):
        self._lock = threading.RLock()
        self.raiz = Path(raiz) if raiz is not None else carpeta_datos()
        self.raiz.mkdir(parents=True, exist_ok=True)
        (self.raiz / 'historial').mkdir(exist_ok=True)

    def configuracion(self):
        with self._lock:
            return leer(self.raiz / 'configuracion.json', {})

    def guardar_configuracion(self, cambios):
        with self._lock:
            valores = {**self.configuracion(), **cambios}
            escribir_json_atomico(self.raiz / 'configuracion.json', valores)
            return valores

    def importar_opciones(self, ruta):
        opciones = leer(ruta, {})
        valores = opciones.get('reportes', {}).get('descarga_facturas', {}).get('parametros', {})
        if not valores:
            raise ValueError('El archivo elegido no tiene opciones de Descarga de facturas.')
        return {k: str(valores.get(k) or '') for k in PERSISTIR}

    def carpeta(self, trabajo):
        identificador = trabajo['id'] if isinstance(trabajo, dict) else trabajo
        if not isinstance(identificador, str) or Path(identificador).name != identificador or not identificador.startswith('d-'):
            raise ValueError('No se encontró esa descarga en el historial.')
        return self.raiz / 'historial' / identificador

    def leer(self, identificador):
        with self._lock:
            return leer(self.carpeta(identificador) / 'estado.json')

    def guardar(self, trabajo):
        with self._lock:
            escribir_json_atomico(self.carpeta(trabajo) / 'estado.json', trabajo)

    def crear(self, archivos, opciones):
        ahora = datetime.now().astimezone().isoformat(timespec='seconds')
        trabajo = {'id': 'd-' + uuid.uuid4().hex, 'creado': ahora, 'fin': None,
                   'estado': 'preparando', 'archivos': [Path(a).name for a in archivos],
                   'destino': opciones['destino'], 'resumen': None, 'error': ''}
        carpeta = self.carpeta(trabajo)
        carpeta.mkdir()
        self.guardar(trabajo)
        try:
            lista = []
            for i, archivo in enumerate(archivos):
                nombre = Path(archivo).name
                copia = carpeta / 'entradas' / str(i) / nombre
                copia.parent.mkdir(parents=True)
                shutil.copyfile(archivo, copia)
                lista.append({'ruta': str(copia.resolve()), 'nombre': nombre})
            parametros = {**opciones, 'sesion_chrome': str((self.raiz / 'sesion_chrome').resolve())}
            escribir_json_atomico(carpeta / 'parametros.json', parametros)
            escribir_json_atomico(carpeta / 'entradas.json', {'listado': lista})
            self.guardar_configuracion({k: opciones.get(k, '') for k in PERSISTIR})
        except Exception:
            trabajo.update(estado='error', error='No se pudieron preparar los archivos. Revisá el espacio y los permisos de la carpeta.')
            self.guardar(trabajo)
            raise
        return trabajo

    def historial(self):
        trabajos = []
        for carpeta in (self.raiz / 'historial').iterdir():
            if carpeta.is_dir():
                try:
                    trabajo = self.leer(carpeta.name)
                except (ValueError, OSError):
                    continue
                if isinstance(trabajo, dict):
                    trabajos.append(trabajo)
        return sorted(trabajos, key=lambda t: t.get('creado', ''), reverse=True)

    def recuperar(self):
        for trabajo in self.historial():
            if trabajo['estado'] in ESTADOS_ACTIVOS:
                trabajo.update(estado='interrumpida', error='La aplicación se cerró antes de terminar. Podés iniciar una descarga nueva.')
                self.guardar(trabajo)

    def resultados(self, trabajo, tabla, desde=0, buscar='', cantidad=250):
        ruta = self.carpeta(trabajo) / 'salidas' / TABLAS[tabla]
        if not ruta.is_file():
            return [], [], 0
        with ruta.open(encoding='utf-8-sig', newline='') as f:
            lector = csv.reader(f, delimiter=';')
            columnas = next(lector, [])
            filas = []
            total = 0
            for fila in lector:
                if buscar and buscar.casefold() not in ' '.join(fila).casefold():
                    continue
                if desde <= total < desde + cantidad:
                    filas.append(fila)
                total += 1
        return columnas, filas, total
