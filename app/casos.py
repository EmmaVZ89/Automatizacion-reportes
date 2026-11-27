"""Casos para seguimiento manual de correcciones, independientes de los cierres y ejecuciones."""
import copy
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from .almacen import Almacen
from .seguridad import nombre_seguro

ESTADOS = ('borrador', 'enviado', 'en_analisis', 'pendiente_validar', 'cerrado', 'no_corresponde')
CAMPOS = {'titulo': 200, 'numero': 100, 'url': 2000, 'fechaEnvio': 10, 'detalle': 30000,
          'respuesta': 30000, 'observaciones': 30000, 'validacion': 10000, 'motivoCierre': 10000}
MAX_ADJUNTO = 10 * 1024 * 1024
MENSAJE_NETOS = ('Buenos días\n\n'
                 'Adjunto archivo para modificar los netos.\n'
                 'En las celdas pintadas de naranja, en la columna "ImporteNetoGravado", '
                 'puse los saldos que irían (actualmente están en cero y no debería)')


class ConflictoCaso(ValueError):
    pass


class CasoExistente(ValueError):
    def __init__(self,casos):
        super().__init__('Uno de los comprobantes ya tiene un caso abierto. Abrí ese caso para continuar el seguimiento o vincular otro resultado.')
        self.casos=casos


class Casos:
    def __init__(self, dominio):
        self.dominio = dominio
        self.almacen = Almacen(dominio.dir / 'casos.json', ahora=dominio.ahora)
        self.lock = threading.RLock()
        self._identificaciones_cache = {}

    def _fecha(self):
        return datetime.fromtimestamp(self.dominio.ahora()).isoformat(timespec='seconds')

    def listar(self):
        with self.lock:
            return copy.deepcopy(sorted(self.almacen.entradas, key=lambda c: (c['actualizado'], c['id']), reverse=True))

    def identificaciones(self, caso):
        """Resumen descriptivo de las copias guardadas; nunca consulta resultados actuales.
        Un caso manual sin selección usa su Excel adjunto, fuera del candado de casos.
        """
        import unicodedata
        def normalizar(v):
            return ''.join(c for c in unicodedata.normalize('NFD',str(v or '')).casefold() if c.isalnum())
        aliases = {'comprobante':('comprobante','numerofactura','factura','numerocomprobanteimputacion','subrecibo','numeroderecibo','asiento','idsga','iderp'),
                   'cuit':('cuit','cuitcliente','cuitempresa'),
                   'razonSocial':('razonsocial','nombredelsocio','nombresocio','socio','empresa')}
        salida = {}; adjuntos = []
        def agregar(valores):
            valores = {normalizar(k):v for k,v in valores.items()}
            def texto(v):
                return str(int(v)) if isinstance(v,float) and v.is_integer() else str(v).strip() if v is not None else ''
            registro = {k:next((texto(valores[n]) for n in nombres if n in valores and texto(valores[n])), '') for k,nombres in aliases.items()}
            if any(registro.values()):salida[tuple(registro.values())]=registro
        for origen in caso.get('origenes',[]):
            for fila in origen.get('filas',[]):agregar(fila.get('valores',{}))
        if salida:return list(salida.values())
        for a in caso.get('adjuntos',[]):
            if Path(a.get('nombre','')).suffix.lower() not in ('.xlsx','.xlsm'):continue
            ruta = self.dominio.dir/'casos'/caso['id']/a['id']
            if ruta.is_file():adjuntos.append((ruta,ruta.stat().st_mtime_ns,ruta.stat().st_size))
        clave = (caso['id'],tuple((str(p),t,n) for p,t,n in adjuntos))
        if clave in self._identificaciones_cache:return copy.deepcopy(self._identificaciones_cache[clave])
        import openpyxl
        from zipfile import BadZipFile
        from xml.etree.ElementTree import ParseError
        for ruta,_,_ in adjuntos:
            try:
                with ruta.open('rb') as archivo:
                    libro = openpyxl.load_workbook(archivo,read_only=True,data_only=True)
                    try:
                        for hoja in libro:
                            filas = iter(hoja.iter_rows(values_only=True)); columnas = None
                            for _ in range(20):
                                fila = next(filas,None)
                                if fila is None:break
                                cab = [normalizar(v) for v in fila]
                                if any(n in cab for n in aliases['comprobante']):columnas=cab;break
                            if columnas:
                                for fila in filas:agregar(dict(zip(columnas,fila)))
                    finally:libro.close()
            except (OSError,ValueError,KeyError,BadZipFile,ParseError):
                continue
        if len(self._identificaciones_cache)>128:self._identificaciones_cache.clear()
        self._identificaciones_cache[clave]=list(salida.values())
        return copy.deepcopy(list(salida.values()))

    def _buscar(self, identificador):
        caso = next((c for c in self.almacen.entradas if c['id'] == identificador), None)
        if caso is None:
            raise ValueError('No existe ese caso.')
        return caso

    def obtener(self, identificador):
        with self.lock:
            return copy.deepcopy(self._buscar(identificador))

    def _guardar(self, entradas):
        anterior = self.almacen.datos
        self.almacen.datos = {**anterior, 'entradas': entradas}
        try:
            self.almacen.guardar()
        except Exception:
            self.almacen.datos = anterior
            raise

    def _validar(self, caso):
        if not caso['titulo']:
            raise ValueError('Completá el título del caso.')
        if caso['estado'] not in ESTADOS:
            raise ValueError('Elegí un estado válido.')
        if caso['url']:
            u = urlsplit(caso['url'])
            if u.scheme not in ('https', 'http') or not u.hostname or u.username or u.password:
                raise ValueError('El enlace del ticket debe comenzar con https:// o http:// y no incluir claves.')
        if caso['fechaEnvio']:
            try:
                if date.fromisoformat(caso['fechaEnvio']).isoformat() != caso['fechaEnvio']:
                    raise ValueError()
            except ValueError:
                raise ValueError('La fecha de envío no es válida.') from None
        if caso['estado'] not in ('borrador', 'no_corresponde') and (not caso['numero'] or not caso['fechaEnvio']):
            raise ValueError('Para registrar un caso enviado, completá el N.º de InvGate y la fecha de envío.')
        if caso['estado'] == 'cerrado' and not caso['validacion']:
            raise ValueError('Antes de cerrar, registrá cómo validaste la corrección.')
        if caso['estado'] == 'no_corresponde' and not caso['motivoCierre']:
            raise ValueError('Indicá por qué no corresponde solicitar una corrección.')
        if caso['estado'] == 'pendiente_validar' and not caso['respuesta']:
            raise ValueError('Registrá la respuesta de Sistemas que tenés que validar.')
        numero = caso['numero'].lstrip('#').strip().casefold()
        if numero and any(c['id'] != caso['id'] and c['numero'].lstrip('#').strip().casefold() == numero for c in self.almacen.entradas):
            raise ValueError('Ese N.º de InvGate ya está registrado en otro caso.')

    def _campos(self, datos, caso):
        if not isinstance(datos, dict):
            raise ValueError('Los datos del caso no son válidos.')
        for campo, limite in CAMPOS.items():
            if campo in datos:
                if not isinstance(datos[campo], str) or len(datos[campo]) > limite:
                    raise ValueError(f'El campo {campo} no es válido o es demasiado largo.')
                caso[campo] = datos[campo].strip()
        if 'estado' in datos:
            caso['estado'] = datos['estado']
        self._validar(caso)

    def _origenes(self, entradas):
        if not isinstance(entradas, list) or len(entradas) > 100:
            raise ValueError('Los resultados relacionados no son válidos.')
        salida = []
        for origen in entradas:
            if not isinstance(origen, dict):
                raise ValueError('El resultado relacionado no es válido.')
            e = self.dominio.obtener_ejecucion(origen.get('ejecucionId'))
            if not e:
                raise ValueError('No existe la ejecución que querés vincular.')
            tabla = origen.get('tabla')
            tablas = self.dominio.tablas(e['id'])
            info = next((t for t in tablas.listar() if t['tabla'] == tabla), None)
            if not info:
                raise ValueError('No existe la tabla que querés vincular.')
            filas = origen.get('filas', [])
            if not isinstance(filas, list) or len(filas) > 500 or any(type(n) is not int or n < 0 for n in filas):
                raise ValueError('Podés guardar hasta 500 filas seleccionadas por resultado. Para más filas, adjuntá el Excel.')
            c = self.dominio.obtener_cierre(e['cierreId']) or {}
            from contextlib import closing
            with closing(tablas._con()) as con:
                snapshot = [{'numero': n, 'valores': tablas.fila(tabla, n),
                             'claveOriginal':con.execute('SELECT _clave FROM t_'+tabla+' WHERE _fila=?',(n,)).fetchone()[0]} for n in dict.fromkeys(filas)]
            salida.append({'id': uuid.uuid4().hex, 'ejecucionId': e['id'], 'cierreId': e['cierreId'],
                           'periodo': c.get('periodo') or '', 'reporte': e['reporte'], 'version': e['version'],
                           'tabla': tabla, 'titulo': info['titulo'], 'filas': snapshot, 'fecha': self._fecha(), 'variante':self.dominio.variante_de(e)})
        return salida

    def generar_mora(self, origen, nombre, contenido):
        if not isinstance(origen, dict):
            raise ValueError('Elegí el resultado de Mora del que querés generar el caso.')
        e = self.dominio.obtener_ejecucion(origen.get('ejecucionId'))
        if not e or e['reporte'] != 'controles_sga' or origen.get('tabla') != 'netos_mora':
            raise ValueError('La plantilla Agregar Importes Netos corresponde al resultado de netos de Mora.')
        return self.generar(origen, nombre, contenido)

    def crear_seleccion(self, origen):
        # Preparar archivos puede tardar: las consultas de casos siguen disponibles.
        # crear() serializa la comprobación final de duplicados y el guardado.
        return self._crear_seleccion(origen)

    def _crear_seleccion(self, origen):
        import io
        import tempfile
        import zipfile
        from .reportes._comun.xlsx_escritura import escribir_libro
        if not isinstance(origen, dict):
            raise ValueError('Elegí las filas del resultado para crear el caso.')
        filas = origen.get('filas')
        if not isinstance(filas, list) or not filas or len(filas) > 500 or any(type(n) is not int or n < 0 for n in filas):
            raise ValueError('Tildá entre 1 y 500 filas del resultado para crear el caso.')
        origen = {**origen, 'filas': list(dict.fromkeys(filas))}
        e = self.dominio.obtener_ejecucion(origen.get('ejecucionId'))
        if not e:
            raise ValueError('No existe la ejecución de origen.')
        tablas = self.dominio.tablas(e['id'])
        info = next((t for t in tablas.listar() if t['tabla'] == origen.get('tabla')), None)
        if not info:
            raise ValueError('No existe el resultado seleccionado.')
        registros = [tablas.fila(info['tabla'], n) for n in origen['filas']]
        existentes=self.dominio.mesa.casos_que_ya_existen(e,info['tabla'],origen['filas'])
        if existentes:raise CasoExistente(existentes)
        if e['reporte'] == 'controles_sga' and info['tabla'] in ('netos_mora', 'netos_mes', 'netos_historico'):
            from .reportes.controles_sga.pedido import paquete
            datos = paquete(self.dominio, e, filas=origen['filas'], tabla=info['tabla'])
            with zipfile.ZipFile(io.BytesIO(datos)) as z:
                contenido = z.read('Diferencias_Mora.xlsx')
        else:
            columnas = info['columnas']
            resaltadas = {(n, columnas.index(col)) for n,r in enumerate(registros) for col in r.get('_marcas', []) if col in columnas}
            hoja = {'nombre': 'Seleccionados', 'titulo': info['titulo'], 'columnas': columnas,
                    'tipos': info['tipos'], 'filas': [[r.get(col) for col in columnas] for r in registros],
                    'resaltadas': resaltadas, 'nota': 'Sólo las filas tildadas para este caso. Valores del resultado sin modificar.'}
            with tempfile.TemporaryDirectory() as carpeta:
                ruta = Path(carpeta) / 'seleccion.xlsx'
                escribir_libro(ruta, [hoja])
                contenido = ruta.read_bytes()
        return self.generar(origen, 'Comprobantes_seleccionados.xlsx', contenido, solo_seleccion=True)

    def generar(self, origen, nombre, contenido, solo_seleccion=False):
        return self._generar(origen,nombre,contenido,solo_seleccion)

    def _generar(self, origen, nombre, contenido, solo_seleccion=False):
        from . import catalogo
        if not isinstance(origen, dict):
            raise ValueError('Elegí el resultado del que querés generar el caso.')
        e = self.dominio.obtener_ejecucion(origen.get('ejecucionId'))
        if not e:
            raise ValueError('No existe la ejecución de origen del caso.')
        info = next((t for t in self.dominio.tablas(e['id']).listar() if t['tabla'] == origen.get('tabla')), None)
        if info is None:
            raise ValueError('No existe el resultado del que querés generar el caso.')
        if origen.get('filas'):
            self._origenes([origen])
            existentes=self.dominio.mesa.casos_que_ya_existen(e,info['tabla'],origen['filas'])
            if existentes:raise CasoExistente(existentes)
        reporte = catalogo.obtener(e['reporte'])
        salidas = reporte['salidas'] + reporte.get('salidas_anteriores', [])
        salida = next((s for s in salidas if s['tabla'] == origen['tabla']), {})
        titulo_control = salida.get('titulo') or info['titulo']
        titulo = titulo_control if e['reporte'] == 'controles_sga' or reporte['nombre'].casefold() in titulo_control.casefold() else reporte['nombre'] + ' · ' + titulo_control
        mensaje = MENSAJE_NETOS if e['reporte'] == 'controles_sga' and origen['tabla'] == 'netos_mora' else (
            f'Buenos días\n\nAdjunto el archivo analizado del control "{titulo}".\n'
            'Solicito revisar las diferencias y observaciones indicadas en el archivo y corregir '
            'la información que corresponda.\n\nPor favor, informar la resolución para volver a ejecutar el control y validar los resultados.')
        if solo_seleccion:
            mensaje = (f'Buenos días\n\nAdjunto el archivo con las diferencias seleccionadas del control "{titulo}".\n'
                       'Solicito revisar y corregir la información que corresponda a los comprobantes indicados. '
                       'Los valores del resultado se conservan sin modificar y las celdas observadas se resaltan en naranja.\n\n'
                       'Por favor, informar la resolución para volver a ejecutar el control y validar los resultados.')
        if not nombre or not contenido or len(contenido) > MAX_ADJUNTO:
            raise ValueError('Elegí el Excel analizado y modificado, de hasta 10 MB.')
        if Path(nombre).suffix.lower() not in ('.xlsx', '.xlsm'):
            raise ValueError('Elegí el archivo de Excel analizado (.xlsx o .xlsm).')
        from .extracto_caso import preparar
        extracto = preparar(self.dominio, self._origenes([origen])) if origen.get('filas') else None
        return self.crear({'titulo': titulo, 'detalle': mensaje,
                           'origenes': [origen]}, archivo=(nombre, contenido),
                          seleccion={'tabla': origen['tabla'], 'filas': origen['filas']} if solo_seleccion else None,
                          extracto=extracto)

    def registrar_pedido(self, datos, nombre, contenido):
        if not isinstance(datos.get('detalle'), str) or not datos['detalle'].strip():
            raise ValueError('Pegá el mensaje que enviaste a Sistemas.')
        if not nombre or not contenido or len(contenido) > MAX_ADJUNTO:
            raise ValueError('Adjuntá el archivo que enviaste a Sistemas, de hasta 10 MB.')
        return self.crear({**datos, 'estado': 'enviado'}, archivo=(nombre, contenido), enviado=True)

    def crear(self, datos, archivo=None, enviado=False, seleccion=None, extracto=None):
        with self.lock:
            ahora = self._fecha()
            caso = {**dict.fromkeys(CAMPOS, ''), 'id': uuid.uuid4().hex, 'estado': 'borrador', 'version': 1,
                    'creado': ahora, 'actualizado': ahora, 'fechaValidacion': '', 'adjuntos': [], 'origenes': [], 'historial': []}
            self._campos(datos, caso)
            if seleccion is not None:
                caso['seleccion'] = copy.deepcopy(seleccion)
            caso['origenes'] = self._origenes(datos.get('origenes', []))
            for origen in caso['origenes']:
                if not origen['filas']:continue
                ejecucion=self.dominio.obtener_ejecucion(origen['ejecucionId'])
                existentes=self.dominio.mesa.casos_que_ya_existen(ejecucion,origen['tabla'],[f['numero'] for f in origen['filas']])
                if existentes:raise CasoExistente(existentes)
            if caso['estado'] == 'cerrado':
                caso['fechaValidacion'] = ahora
            caso['historial'] = [{'fecha': ahora, 'accion': 'Caso creado', 'cambios': {k: caso[k] for k in (*CAMPOS, 'estado') if caso[k]}}]
            ruta_archivo = None
            if archivo is not None:
                nombre, contenido = archivo
                adjunto = {'id': uuid.uuid4().hex, 'nombre': nombre_seguro(nombre), 'bytes': len(contenido), 'fecha': ahora}
                carpeta = self.dominio.dir / 'casos' / caso['id']
                carpeta.mkdir(parents=True, exist_ok=True)
                ruta_archivo = carpeta / adjunto['id']
                ruta_archivo.write_bytes(contenido)
                caso['adjuntos'] = [adjunto]
                if enviado:
                    caso['pedidoEnviado'] = {'numero': caso['numero'], 'titulo': caso['titulo'],
                                              'fechaEnvio': caso['fechaEnvio'], 'mensaje': datos['detalle'],
                                              'archivoId': adjunto['id'], 'nombreArchivo': adjunto['nombre'], 'registrado': ahora}
                    caso['historial'][0]['accion'] = 'Pedido enviado registrado'
                else:
                    caso['archivoAnalizado'] = {'archivoId': adjunto['id'], 'nombre': adjunto['nombre'], 'fecha': ahora}
                    caso['historial'][0]['accion'] = 'Caso generado con archivo analizado'
                caso['historial'][0]['cambios']['archivo'] = adjunto['nombre']
            try:
                ruta_extracto = self._anexar_extracto(caso, extracto) if extracto else None
                self._guardar([*self.almacen.entradas, caso])
            except Exception:
                if ruta_archivo is not None:
                    ruta_archivo.unlink(missing_ok=True)
                if 'ruta_extracto' in locals() and ruta_extracto is not None:
                    ruta_extracto.unlink(missing_ok=True)
                raise
            return copy.deepcopy(caso)

    def _anexar_extracto(self, caso, extracto):
        contenido = extracto['contenido']
        if not contenido or len(contenido) > MAX_ADJUNTO:
            raise ValueError('El extracto original supera los 10 MB. Creá casos con menos comprobantes.')
        adjunto = {'id': uuid.uuid4().hex, 'nombre': extracto['nombre'], 'bytes': len(contenido), 'fecha': self._fecha()}
        carpeta = self.dominio.dir / 'casos' / caso['id']
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / adjunto['id']
        ruta.write_bytes(contenido)
        caso['adjuntos'].append(adjunto)
        caso['extractoOriginal'] = {'archivoId': adjunto['id'], 'nombre': adjunto['nombre'], 'fecha': adjunto['fecha'],
                                   'fuentes': copy.deepcopy(extracto['fuentes'])}
        caso['historial'].append({'fecha': adjunto['fecha'], 'accion': 'Extracto original guardado', 'cambios': {'archivo': adjunto['nombre']}})
        return ruta

    def guardar_extracto(self, identificador, version):
        from .extracto_caso import preparar
        with self.lock:
            caso = copy.deepcopy(self._buscar(identificador))
            if type(version) is not int or caso['version'] != version:
                raise ConflictoCaso('El caso cambió. Volvé a abrirlo antes de guardar el extracto original.')
            if caso.get('extractoOriginal'):
                return caso
        extracto = preparar(self.dominio, caso['origenes'])
        if extracto is None:
            raise ValueError('Este caso no tiene comprobantes seleccionados con referencia a los archivos originales. Seleccionalos en el control y creá el caso desde allí.')
        with self.lock:
            actual = self._buscar(identificador)
            if actual['version'] != version:
                raise ConflictoCaso('El caso cambió mientras se preparaba el extracto. Volvé a abrirlo antes de guardar.')
            caso = copy.deepcopy(actual)
            ruta = self._anexar_extracto(caso, extracto)
            caso['version'] += 1
            caso['actualizado'] = self._fecha()
            try:
                self._guardar([caso if c['id'] == identificador else c for c in self.almacen.entradas])
            except Exception:
                ruta.unlink(missing_ok=True)
                raise
            return copy.deepcopy(caso)

    def editar(self, identificador, datos):
        with self.lock:
            anterior = self._buscar(identificador)
            if type(datos.get('version')) is not int or datos['version'] != anterior['version']:
                raise ConflictoCaso('El caso cambió desde que lo abriste. Volvé a abrirlo para ver la última versión antes de guardar.')
            if 'origenes' in datos:
                raise ValueError('Los resultados guardados se conservan como respaldo. Usá Vincular a un caso para agregar otro resultado.')
            caso = copy.deepcopy(anterior)
            self._campos(datos, caso)
            cambios = {k: caso[k] for k in (*CAMPOS, 'estado') if caso[k] != anterior[k]}
            if not cambios:
                return caso
            if caso['estado'] == 'cerrado' and anterior['estado'] != 'cerrado':
                caso['fechaValidacion'] = self._fecha()
            caso['version'] += 1
            caso['actualizado'] = self._fecha()
            caso['historial'].append({'fecha': caso['actualizado'], 'accion': 'Caso actualizado', 'cambios': cambios})
            self._guardar([caso if c['id'] == identificador else c for c in self.almacen.entradas])
            return copy.deepcopy(caso)

    def vincular(self, identificador, datos):
        with self.lock:
            caso = copy.deepcopy(self._buscar(identificador))
            if datos.get('version') != caso['version']:
                raise ConflictoCaso('El caso cambió. Volvé a abrirlo antes de vincular el resultado.')
            origenes = self._origenes(datos.get('origenes', []))
            if not origenes:
                raise ValueError('Elegí el resultado a vincular.')
            caso['origenes'].extend(origenes)
            caso['version'] += 1
            caso['actualizado'] = self._fecha()
            caso['historial'].append({'fecha': caso['actualizado'], 'accion': 'Resultados vinculados',
                                      'cambios': {'resultados': [o['titulo'] for o in origenes]}})
            self._guardar([caso if c['id'] == identificador else c for c in self.almacen.entradas])
            return copy.deepcopy(caso)

    def adjuntar(self, identificador, nombre, contenido):
        if not contenido or len(contenido) > MAX_ADJUNTO:
            raise ValueError('Elegí un archivo de hasta 10 MB.')
        with self.lock:
            caso = copy.deepcopy(self._buscar(identificador))
            adjunto = {'id': uuid.uuid4().hex, 'nombre': nombre_seguro(nombre), 'bytes': len(contenido), 'fecha': self._fecha()}
            carpeta = self.dominio.dir / 'casos' / caso['id']
            carpeta.mkdir(parents=True, exist_ok=True)
            ruta = carpeta / adjunto['id']
            ruta.write_bytes(contenido)
            caso['adjuntos'].append(adjunto)
            caso['version'] += 1
            caso['actualizado'] = self._fecha()
            caso['historial'].append({'fecha': caso['actualizado'], 'accion': 'Respaldo adjuntado', 'cambios': {'archivo': adjunto['nombre']}})
            try:
                self._guardar([caso if c['id'] == identificador else c for c in self.almacen.entradas])
            except Exception:
                ruta.unlink(missing_ok=True)
                raise
            return adjunto

    def adjunto(self, identificador, adjunto_id):
        with self.lock:
            caso = self._buscar(identificador)
            a = next((a for a in caso['adjuntos'] if a['id'] == adjunto_id), None)
            if not a:
                raise ValueError('No existe ese respaldo en el caso.')
            ruta = self.dominio.dir / 'casos' / caso['id'] / a['id']
            if not ruta.is_file():
                raise ValueError('Ya no está el archivo de respaldo.')
            return ruta, a['nombre']
