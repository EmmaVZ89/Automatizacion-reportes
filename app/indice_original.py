"""Índice reutilizable de originales: una lectura por archivo, consultas por factura o fila.

La copia conserva valores, tipos y estilos de celda; nunca escribe en el Excel original.
Se publica completa, con sello de tamaño/fecha, y se reconstruye si cambia la entrada.
"""
import datetime
import hashlib
import io
import json
import sqlite3
import threading
import uuid
import zlib
import zipfile
from contextlib import closing
from pathlib import Path

from .reportes.controles_sga.motor import norm, ident

VERSION=1
_GUARDIA=threading.Lock()
_CANDADOS={}


def _texto(v):
    return str(int(v)) if isinstance(v,float) and v.is_integer() else str(v).strip() if v is not None else ''


def _guardar_fila(fila):
    datos=[]
    for c in fila:
        valor=c.value
        if valor is None and not getattr(c,'has_style',False):continue
        tipo=c.data_type
        if isinstance(valor,(datetime.datetime,datetime.date,datetime.time)):
            tipo=type(valor).__name__;valor=valor.isoformat()
        elif isinstance(valor,datetime.timedelta):tipo='timedelta';valor=valor.total_seconds()
        datos.append([c.column,valor,tipo,c._style_id])
    return zlib.compress(json.dumps(datos,ensure_ascii=False,separators=(',',':')).encode())


def _sello(ruta):
    s=ruta.stat()
    return [VERSION,s.st_size,s.st_mtime_ns]


def abrir(ruta,hoja,cabeceras):
    """Abre una copia válida; sólo la primera consulta recorre la hoja completa."""
    ruta=Path(ruta)
    clave=hashlib.sha256(json.dumps([ruta.name,hoja,[sorted(c) for c in cabeceras]],ensure_ascii=False).encode()).hexdigest()[:20]
    destino=ruta.parent/('filas-originales-'+clave+'.sqlite')
    with _GUARDIA:candado=_CANDADOS.setdefault(str(destino),threading.Lock())
    with candado:
        sello=_sello(ruta)
        valida=False
        if destino.is_file():
            try:
                with closing(sqlite3.connect(destino)) as con:
                    v=con.execute("SELECT valor FROM meta WHERE clave='sello'").fetchone()
                    valida=v is not None and json.loads(v[0])==sello
            except (sqlite3.Error,ValueError):pass
        if not valida:_construir(ruta,destino,hoja,cabeceras,sello)
    return IndiceOriginal(destino)


def _construir(ruta,destino,hoja,cabeceras,sello):
    import openpyxl
    temporal=destino.with_name(destino.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with ruta.open('rb') as archivo:
            libro=openpyxl.load_workbook(archivo,read_only=True,data_only=True)
            try:
                candidatas=[]
                for h in libro:
                    if hoja and h.title!=hoja:continue
                    for fila in h.iter_rows(max_row=20):
                        nombres=[str(c.value).strip() if c.value is not None else '' for c in fila]
                        if any(c<=set(nombres) for c in cabeceras):
                            candidatas.append((h,fila[0].row,nombres,fila));break
                if len(candidatas)!=1:raise ValueError('No se pudo identificar una única hoja original. Volvé a ejecutar el control con los archivos completos.')
                h,inicio,nombres,cabecera=candidatas[0]
                # Una plantilla sin movimientos permite recuperar también estilos personalizados.
                plantilla=openpyxl.Workbook()
                plantilla.loaded_theme=libro.loaded_theme;plantilla.epoch=libro.epoch
                base=io.BytesIO();plantilla.save(base);plantilla.close();buffer=io.BytesIO()
                with zipfile.ZipFile(base) as vacia,zipfile.ZipFile(ruta) as original,zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as salida:
                    for nombre in vacia.namelist():
                        salida.writestr(nombre,original.read(nombre) if nombre=='xl/styles.xml' and nombre in original.namelist() else vacia.read(nombre))
                with closing(sqlite3.connect(temporal)) as con:
                    con.execute('CREATE TABLE meta(clave TEXT PRIMARY KEY,valor)')
                    con.execute('CREATE TABLE filas(numero INTEGER PRIMARY KEY,fondo TEXT,empresa TEXT,factura TEXT,imputacion TEXT,aporte TEXT,id_sga TEXT,id_erp TEXT,datos BLOB)')
                    con.executemany('INSERT INTO meta VALUES(?,?)',[
                        ('sello',json.dumps(sello)),('hoja',h.title),('inicio',str(inicio)),('nombres',json.dumps(nombres)),
                        ('cabecera',_guardar_fila(cabecera)),('plantilla',buffer.getvalue())])
                    lote=[]
                    for n,fila in enumerate(h.iter_rows(min_row=inicio+1),inicio+1):
                        r=dict(zip(nombres,[c.value for c in fila]))
                        lote.append((n,norm(r.get('FondoDeRiesgo')),ident(r.get('CodigoEmpresa')),norm(r.get('NumeroFactura')),
                                     norm(r.get('NumeroComprobanteImputacion')),ident(r.get('NumeroDeAporte')),
                                     _texto(r.get('IdCheque')),_texto(r.get('Id de Transacción')),_guardar_fila(fila)))
                        if len(lote)>=512:
                            con.executemany('INSERT INTO filas VALUES(?,?,?,?,?,?,?,?,?)',lote);lote.clear()
                    if lote:con.executemany('INSERT INTO filas VALUES(?,?,?,?,?,?,?,?,?)',lote)
                    for columna in ('factura','imputacion','aporte'):
                        con.execute(f'CREATE INDEX por_{columna} ON filas(fondo,empresa,{columna})')
                    con.execute('CREATE INDEX por_id_sga ON filas(id_sga)');con.execute('CREATE INDEX por_id_erp ON filas(id_erp)')
                    con.commit()
            finally:libro.close()
        if _sello(ruta)!=sello:raise ValueError('El archivo original cambió mientras se preparaba. Volvé a intentar crear el caso.')
        temporal.replace(destino)
    finally:temporal.unlink(missing_ok=True)


class IndiceOriginal:
    def __init__(self,ruta):
        import openpyxl
        self.con=sqlite3.connect(f'file:{Path(ruta).as_posix()}?mode=ro',uri=True)
        try:
            meta=dict(self.con.execute('SELECT clave,valor FROM meta'))
            self.libro=openpyxl.load_workbook(io.BytesIO(meta['plantilla']),read_only=True,data_only=True)
            self.hoja=meta['hoja'];self.inicio=int(meta['inicio']);self.nombres=json.loads(meta['nombres'])
            self.cabecera=self._leer(self.inicio,meta['cabecera'])
        except Exception:self.con.close();raise

    def __enter__(self):return self
    def __exit__(self,*_):self.libro.close();self.con.close()

    def _leer(self,n,datos):
        from openpyxl.cell.read_only import ReadOnlyCell,EmptyCell
        fila=[EmptyCell() for _ in self.nombres]
        for columna,valor,tipo,estilo in json.loads(zlib.decompress(datos)):
            if tipo in ('datetime','date','time'):valor=getattr(datetime,tipo).fromisoformat(valor);tipo='d'
            elif tipo=='timedelta':valor=datetime.timedelta(seconds=valor);tipo='d'
            while len(fila)<columna:fila.append(EmptyCell())
            fila[columna-1]=ReadOnlyCell(self.libro.active,n,columna,valor,tipo,estilo)
        return fila

    def filas(self,numeros=(),claves=(),pedidos=(),ids=(),lado='SGA'):
        consultas=[];params=[]
        if numeros:
            consultas.append('SELECT numero FROM filas WHERE numero IN (SELECT value FROM json_each(?))');params.append(json.dumps(sorted(numeros)))
        if claves:
            consultas.append("SELECT numero FROM filas WHERE (fondo,empresa,factura) IN (SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]') FROM json_each(?))")
            params.append(json.dumps(sorted(claves)))
        if pedidos:
            for columna,indice in [('factura',2),('imputacion',2),('aporte',3)]:
                lista=[(p[0],p[1],p[indice]) for p in pedidos if p[indice] and (indice==2 or not p[2])]
                if lista:
                    consultas.append(f"SELECT numero FROM filas WHERE (fondo,empresa,{columna}) IN (SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]') FROM json_each(?))")
                    params.append(json.dumps(lista))
        if ids:
            columna='id_sga' if lado=='SGA' else 'id_erp'
            consultas.append(f'SELECT numero FROM filas WHERE {columna} IN (SELECT value FROM json_each(?))');params.append(json.dumps(sorted(ids)))
        if not consultas:return
        sql='SELECT numero,datos FROM filas WHERE numero IN ('+' UNION '.join(consultas)+') ORDER BY numero'
        for n,datos in self.con.execute(sql,params):yield n,self._leer(n,datos)
