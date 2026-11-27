"""Extrae sólo la aplicación de facturas; no incluye datos ni el resto de los controles."""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from app_facturas import VERSION

COMUNES = ['app/__init__.py', 'app/almacen.py', 'app/reportes/__init__.py',
           'app/reportes/_comun/__init__.py', 'app/reportes/_comun/protocolo.py',
           'app/reportes/_comun/entradas.py', 'app/reportes/_comun/detectores.py',
           'app/reportes/_comun/salidas.py']


def incluir_en_windows(ruta):
    """WebEngine Widgets usa las bibliotecas Qt, sin temas ni imágenes de Qt Quick Controls."""
    partes = Path(str(ruta).replace('\\', '/')).as_posix().split('/')
    if partes[:3] == ['_internal', 'PySide6', 'qml']:
        return False
    if partes[:7] == ['_internal', 'playwright', 'driver', 'package', 'lib', 'tools', 'skills']:
        return False
    return '__pycache__' not in partes and not str(ruta).endswith('.pyc')


def empaquetar_windows(carpeta, destino):
    """ZIP con raíz corta y control previo de las rutas para el Explorador de Windows."""
    carpeta, destino = Path(carpeta), Path(destino)
    if not (carpeta / 'Descarga de facturas.exe').is_file():
        raise ValueError('No se encontró la aplicación de escritorio para empaquetar.')
    archivos = []
    for ruta in sorted(carpeta.rglob('*')):
        if not ruta.is_file():
            continue
        relativa = ruta.relative_to(carpeta).as_posix()
        if relativa == 'MANIFIESTO.json' or not incluir_en_windows(relativa):
            continue
        nombre = 'Facturas/' + relativa
        if len(nombre) > 120:
            raise ValueError(f'La ruta es demasiado larga para distribuirla: {relativa}')
        archivos.append((ruta, relativa, nombre))
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + '.tmp')
    manifiesto = {}
    try:
        with zipfile.ZipFile(temporal, 'w', zipfile.ZIP_DEFLATED) as z:
            for ruta, relativa, nombre in archivos:
                resumen = hashlib.sha256()
                with ruta.open('rb') as entrada, z.open(nombre, 'w', force_zip64=True) as salida:
                    while bloque := entrada.read(1024 * 1024):
                        resumen.update(bloque)
                        salida.write(bloque)
                manifiesto[relativa] = resumen.hexdigest()
            z.writestr('Facturas/MANIFIESTO.json', json.dumps(manifiesto, indent=2))
        temporal.replace(destino)
    except Exception:
        temporal.unlink(missing_ok=True)
        raise
    return destino


def extraer(destino):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=False)
    archivos = [RAIZ / p for p in COMUNES]
    archivos += [RAIZ / 'facturas_escritorio.py', RAIZ / 'facturas_motor.py', RAIZ / 'requirements-facturas.txt',
                 RAIZ / 'requirements-facturas-escritorio.txt', RAIZ / 'herramientas/facturas.spec']
    archivos.append(RAIZ / 'herramientas/hooks/hook-PySide6.QtQml.py')
    for carpeta in ('app_facturas', 'app/reportes/descarga_facturas', 'vendor', 'escritorio_facturas'):
        archivos.extend(p for p in (RAIZ / carpeta).rglob('*')
                        if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
    manifiesto = {}
    for archivo in sorted(set(archivos)):
        relativa = archivo.relative_to(RAIZ)
        if relativa.parts[0] == 'escritorio_facturas':
            relativa = Path(*relativa.parts[1:])
        copia = destino / relativa
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(archivo, copia)
        manifiesto[relativa.as_posix()] = hashlib.sha256(copia.read_bytes()).hexdigest()
    (destino / 'MANIFIESTO.json').write_text(json.dumps(manifiesto, indent=2), encoding='utf-8')
    return destino


def comprimir(carpeta, destino):
    carpeta, destino = Path(carpeta), Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED) as archivo:
        for ruta in sorted(carpeta.rglob('*')):
            if ruta.is_file() and '__pycache__' not in ruta.parts and ruta.suffix != '.pyc':
                archivo.write(ruta, f'{carpeta.name}/{ruta.relative_to(carpeta).as_posix()}')
    return destino


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--destino', type=Path, default=RAIZ / 'dist' / f'Descarga-de-facturas-{VERSION}-fuente')
    parser.add_argument('--windows', type=Path, help='Carpeta generada por PyInstaller')
    parser.add_argument('--archivo', type=Path, default=RAIZ / 'dist' / 'Facturas-Windows.zip')
    args = parser.parse_args()
    if args.windows:
        print(empaquetar_windows(args.windows, args.archivo))
    else:
        carpeta = extraer(args.destino)
        print(comprimir(carpeta, carpeta.parent / (carpeta.name + '.zip')))
