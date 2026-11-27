"""Restaura una copia verificada del programa. No restaura ni elimina los datos del cierre."""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path,PurePosixPath
from urllib.request import Request,urlopen

DIRECTORIOS={'app','app_facturas','escritorio_facturas','vendor','herramientas','tests','docs','legado','.agent','.agents','.claude'}

def sha256(ruta):
    h=hashlib.sha256()
    with Path(ruta).open('rb') as archivo:
        for bloque in iter(lambda:archivo.read(1024*1024),b''):h.update(bloque)
    return h.hexdigest()

def restaurar(copia,destino,esperado,aplicar=False):
    copia=Path(copia).resolve();destino=Path(destino).resolve()
    if not (destino/'app/version.py').is_file():raise ValueError('Elegí la carpeta del programa, donde está app/version.py.')
    if sha256(copia)!=esperado:raise ValueError('La copia cambió o está incompleta. No se modifica el programa.')
    with zipfile.ZipFile(copia) as z:
        nombres=[]
        for info in z.infolist():
            if info.is_dir():continue
            p=PurePosixPath(info.filename)
            if p.is_absolute() or '\\' in info.filename or '..' in p.parts or ':' in info.filename or not p.parts or (len(p.parts)>1 and p.parts[0] not in DIRECTORIOS) or (len(p.parts)==1 and p.suffix not in ('.py','.md','.txt','.bat','.vbs','.gitignore') and p.name!='.gitignore') or (info.external_attr>>16)&0o170000==0o120000:
                raise ValueError('La copia contiene una ruta ajena al programa.')
            objetivo=destino.joinpath(*p.parts).resolve()
            if not objetivo.is_relative_to(destino):raise ValueError('La copia contiene una ruta fuera del programa.')
            nombres.append(info.filename)
        if 'app/version.py' not in nombres or z.testzip() is not None:raise ValueError('La copia del programa no es válida.')
        if not aplicar:return {'archivos':len(nombres),'aplicado':False}
        copia_actual=copia.parent/('Programa antes de restaurar '+datetime.now().strftime('%Y-%m-%d %H-%M-%S-%f')+'.zip')
        with zipfile.ZipFile(copia_actual,'w',zipfile.ZIP_DEFLATED) as respaldo:
            for nombre in nombres:
                p=destino.joinpath(*PurePosixPath(nombre).parts)
                if p.is_file():respaldo.write(p,nombre)
        with tempfile.TemporaryDirectory(dir=copia.parent) as temporal:
            temporal=Path(temporal)
            for nombre in nombres:
                p=temporal.joinpath(*PurePosixPath(nombre).parts);p.parent.mkdir(parents=True,exist_ok=True)
                with z.open(nombre) as origen,p.open('wb') as archivo:shutil.copyfileobj(origen,archivo)
            for nombre in nombres:
                objetivo=destino.joinpath(*PurePosixPath(nombre).parts);objetivo.parent.mkdir(parents=True,exist_ok=True)
                temporal.joinpath(*PurePosixPath(nombre).parts).replace(objetivo)
    return {'archivos':len(nombres),'aplicado':True,'copiaActual':str(copia_actual)}

def comprobar_cerrada(datos):
    ruta=Path(datos)/'.servidor.json'
    if not ruta.is_file():return
    try:
        sesion=json.loads(ruta.read_text(encoding='utf-8'))
        req=Request('http://127.0.0.1:'+str(int(sesion['puerto']))+'/api/estado',headers={'Cookie':'reportes_token='+sesion['token']})
        with urlopen(req,timeout=2) as r:viva=r.status==200
    except Exception:return
    if viva:raise ValueError('Cerrá la herramienta desde su menú antes de restaurar el programa anterior.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--copia',type=Path,required=True);p.add_argument('--destino',type=Path)
    p.add_argument('--aplicar',action='store_true');args=p.parse_args()
    manifest=json.loads((args.copia.parent/'Verificacion.json').read_text(encoding='utf-8'))
    esperado=manifest['sha256'].get(args.copia.name)
    if not esperado:raise ValueError('La copia no figura en la verificación guardada.')
    if args.aplicar:comprobar_cerrada(manifest['datos'])
    resultado=restaurar(args.copia,args.destino or Path(manifest['programa']),esperado,args.aplicar)
    print('Programa anterior restaurado. Los datos, los casos y los adjuntos no se modificaron.' if resultado['aplicado'] else 'Copia verificada. Agregá --aplicar para restaurarla.')

if __name__=='__main__':
    try:main()
    except Exception as error:print('No se pudo completar la restauración: '+str(error));raise SystemExit(1)
