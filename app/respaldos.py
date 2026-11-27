"""Copias recuperables de un cierre. Los casos y sus adjuntos se conservan por separado."""
import copy
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import threading
import uuid
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path,PurePosixPath

from .almacen import escribir_json_atomico,leer_json
from .version import VERSION

def sha256(ruta):
    h=hashlib.sha256()
    with Path(ruta).open('rb') as archivo:
        for bloque in iter(lambda:archivo.read(1024*1024),b''):h.update(bloque)
    return h.hexdigest()

class RespaldosCierre:
    def __init__(self,dominio):
        self.dominio=dominio;self.dir=dominio.dir/'respaldos';self.lock=threading.RLock()

    def _estado(self,cierre):
        c=self.dominio.obtener_cierre(cierre)
        if c is None:raise ValueError('No existe ese cierre.')
        ejecuciones=self.dominio.listar_ejecuciones(cierre)
        if any(e['estado'] in ('corriendo','esperando') for e in ejecuciones):raise ValueError('Hay un reporte en ejecución. Esperá a que termine antes de modificar los archivos del cierre.')
        with self.dominio.mesa.lock:seguimiento=[copy.deepcopy(x) for x in self.dominio.mesa.almacen.entradas if x.get('cierreId')==cierre]
        return copy.deepcopy({'cierre':c,'ejecuciones':ejecuciones,'seguimiento':seguimiento})

    def _archivos(self,estado):
        raices=[self.dominio.dir_cierre(estado['cierre']['id'])]+[self.dominio.rutas(e['id'])['carpeta'] for e in estado['ejecuciones']]
        archivos=[]
        for raiz in raices:
            self._dentro(raiz)
            if raiz.exists():archivos.extend(p for p in raiz.rglob('*') if p.is_file() and not p.name.endswith(('.tmp','-wal','-shm','-journal')) and not p.name.startswith('filas-'))
        return sorted(set(archivos))

    def _dentro(self,ruta):
        ruta=Path(ruta).resolve()
        if not ruta.is_relative_to(self.dominio.dir.resolve()):raise ValueError('Una ruta de la copia está fuera de la carpeta de datos.')
        return ruta

    def crear(self,cierre,motivo='Copia manual'):
        with self.lock:
            estado=self._estado(cierre);archivos=self._archivos(estado)
            sellos={str(p):[p.stat().st_mtime_ns,p.stat().st_size] for p in archivos}
            self.dir.mkdir(parents=True,exist_ok=True);identificador=uuid.uuid4().hex
            ruta=self.dir/(identificador+'.zip');parcial=ruta.with_suffix('.tmp')
            try:
                with tempfile.TemporaryDirectory(dir=self.dir) as temporal,zipfile.ZipFile(parcial,'w',zipfile.ZIP_DEFLATED) as z:
                    z.writestr('estado.json',json.dumps(estado,ensure_ascii=False))
                    z.writestr('manifest.json',json.dumps({'formato':1,'versionPrograma':VERSION,'raizDatos':str(self.dominio.dir.resolve()),'cierreId':cierre}))
                    for p in archivos:
                        rel=self._dentro(p).relative_to(self.dominio.dir.resolve()).as_posix()
                        if p.suffix=='.sqlite':
                            copia=Path(temporal)/'consulta.sqlite'
                            with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)) as origen,closing(sqlite3.connect(copia)) as destino:origen.backup(destino)
                            z.write(copia,rel);copia.unlink()
                        else:z.write(p,rel,compress_type=zipfile.ZIP_STORED if p.suffix in ('.xlsx','.xlsm','.zip','.pdf') else zipfile.ZIP_DEFLATED)
                if self._estado(cierre)!=estado or any(not Path(p).exists() or [Path(p).stat().st_mtime_ns,Path(p).stat().st_size]!=s for p,s in sellos.items()):
                    raise ValueError('El cierre cambió durante la copia. Guardá los cambios y volvé a intentarlo.')
                with zipfile.ZipFile(parcial) as z:
                    if z.testzip() is not None:raise ValueError('No se pudo verificar la copia. No se modificó el cierre.')
                parcial.replace(ruta)
                meta={'id':identificador,'cierreId':cierre,'periodo':estado['cierre']['periodo'],'fecha':datetime.fromtimestamp(self.dominio.ahora()).isoformat(timespec='seconds'),
                      'motivo':str(motivo)[:200],'bytes':ruta.stat().st_size,'sha256':sha256(ruta),'versionPrograma':VERSION}
                escribir_json_atomico(self.dir/(identificador+'.json'),meta)
                return meta
            except Exception:parcial.unlink(missing_ok=True);raise

    def listar(self,cierre=None):
        if not self.dir.exists():return []
        lista=[]
        for ruta in self.dir.glob('*.json'):
            meta=leer_json(ruta,{}) or {}
            if meta.get('id')==ruta.stem and (not cierre or meta.get('cierreId')==cierre) and ruta.with_suffix('.zip').is_file():lista.append(meta)
        return sorted(lista,key=lambda x:x['fecha'],reverse=True)

    def archivo(self,identificador):
        if not re.fullmatch('[a-f0-9]{32}',identificador):raise ValueError('No existe esa copia de recuperación.')
        ruta=self.dir/(identificador+'.zip');meta=leer_json(ruta.with_suffix('.json'),{}) or {}
        if not ruta.is_file() or meta.get('id')!=identificador:raise ValueError('No existe esa copia de recuperación.')
        if sha256(ruta)!=meta.get('sha256'):raise ValueError('La copia fue modificada o está incompleta. No se restaura ningún dato.')
        return ruta

    def vaciar(self,cierre):
        with self.lock:
            estado=self._estado(cierre)
            respaldo=self.crear(cierre,'Antes de vaciar el cierre')
            with self.dominio._lock:
                if self._estado(cierre)!=estado:raise ValueError('El cierre cambió. Actualizá la pantalla y volvé a intentarlo.')
                for e in estado['ejecuciones']:self.dominio.borrar_ejecucion(e['id'],forzar=True)
                for a in estado['cierre']['archivos']:self.dominio.quitar_archivo(cierre,a['id'])
            return {'cierreId':cierre,'respaldo':respaldo,'archivos':len(estado['cierre']['archivos']),'versiones':len(estado['ejecuciones'])}

    def restaurar(self,identificador):
        with self.lock:
            ruta=self.archivo(identificador)
            with zipfile.ZipFile(ruta) as z:
                estado=json.loads(z.read('estado.json'));manifest=json.loads(z.read('manifest.json'));cierre=manifest['cierreId']
                if manifest.get('formato')!=1 or estado['cierre']['id']!=cierre:raise ValueError('La copia no corresponde a un cierre válido.')
                if not re.fullmatch(r'c_[a-zA-Z0-9_]+',cierre):raise ValueError('La copia contiene una referencia de cierre inválida.')
                eids={e['id'] for e in estado['ejecuciones']}
                if any(e['cierreId']!=cierre or not re.fullmatch(r'e_[a-zA-Z0-9_]+',e['id']) for e in estado['ejecuciones']):raise ValueError('La copia contiene versiones que no pertenecen al cierre.')
                for info in z.infolist():
                    if info.filename in ('estado.json','manifest.json'):continue
                    p=PurePosixPath(info.filename)
                    if p.is_absolute() or '\\' in info.filename or '..' in p.parts or len(p.parts)<3 or not ((p.parts[0]=='cierres' and p.parts[1]==cierre) or (p.parts[0]=='ejecuciones' and p.parts[1] in eids)) or (info.external_attr>>16)&0o170000==0o120000:
                        raise ValueError('La copia contiene rutas que no pertenecen al cierre.')
                actual=self.dominio.obtener_cierre(cierre)
                previo=self._estado(cierre) if actual else None
                copia_actual=self.crear(cierre,'Antes de restaurar una copia') if actual else None
                # Los archivos de entrada se remapean si la carpeta de datos fue trasladada.
                vieja=Path(manifest['raizDatos'])
                for a in estado['cierre'].get('archivos',[]):
                    p=Path(a['ruta'])
                    if not p.is_relative_to(vieja):raise ValueError('La copia referencia un archivo externo al cierre.')
                    a['ruta']=str(self._dentro(self.dominio.dir/p.relative_to(vieja)))
                self.dominio.dir.mkdir(parents=True,exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='restaurar-',dir=self.dominio.dir) as temporal:
                    temporal=Path(temporal)
                    for info in z.infolist():
                        if info.filename in ('estado.json','manifest.json') or info.is_dir():continue
                        destino=temporal.joinpath(*PurePosixPath(info.filename).parts)
                        destino.parent.mkdir(parents=True,exist_ok=True)
                        with z.open(info) as origen,destino.open('wb') as archivo:shutil.copyfileobj(origen,archivo)
                    objetivos=[('cierres',cierre)]+[('ejecuciones',e) for e in sorted(eids|{e['id'] for e in (previo or {}).get('ejecuciones',[])})]
                    desplazados=self.dir/'desplazados'/uuid.uuid4().hex;movidos=[];colocados=[]
                    with self.dominio._lock,self.dominio.mesa.lock:
                        if previo is not None and self._estado(cierre)!=previo:raise ValueError('El cierre cambió antes de restaurar. Actualizá la pantalla y volvé a intentarlo.')
                        almacenes=[self.dominio._cierres,self.dominio._ejecuciones,self.dominio.mesa.almacen]
                        anteriores=[copy.deepcopy(a.datos) for a in almacenes]
                        try:
                            for tipo,ident in objetivos:
                                destino=self._dentro(self.dominio.dir/tipo/ident);reserva=self._dentro(desplazados/tipo/ident)
                                if destino.exists():
                                    reserva.parent.mkdir(parents=True,exist_ok=True);destino.rename(reserva);movidos.append((destino,reserva))
                                preparado=temporal/tipo/ident
                                if preparado.exists():destino.parent.mkdir(parents=True,exist_ok=True);preparado.rename(destino);colocados.append(destino)
                            self.dominio._cierres.datos['entradas']=[c for c in self.dominio._cierres.entradas if c['id']!=cierre]+[estado['cierre']]
                            self.dominio._ejecuciones.datos['entradas']=[e for e in self.dominio._ejecuciones.entradas if e['cierreId']!=cierre]+estado['ejecuciones']
                            self.dominio.mesa.almacen.datos['entradas']=[x for x in self.dominio.mesa.almacen.entradas if x.get('cierreId')!=cierre]+estado.get('seguimiento',[])
                            for almacen in almacenes:almacen.guardar()
                        except Exception:
                            for i,p in enumerate(colocados):
                                if p.exists():p.rename(temporal/('retirado-'+str(i)))
                            for destino,reserva in reversed(movidos):
                                if reserva.exists():reserva.rename(destino)
                            for almacen,anterior in zip(almacenes,anteriores):almacen.datos=anterior;almacen.guardar()
                            raise
                return {'cierreId':cierre,'respaldoAnterior':copia_actual,'restaurado':True}
