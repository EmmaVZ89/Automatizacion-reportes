"""Entrada independiente de Descarga de facturas, también usada por el ejecutable."""
import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
for ruta in (RAIZ, RAIZ / 'vendor'):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))


def main():
    parser = argparse.ArgumentParser(description='Descarga de facturas')
    parser.add_argument('--ejecutar', metavar='CARPETA')
    parser.add_argument('--simular', metavar='CARPETA', help=argparse.SUPPRESS)
    parser.add_argument('--datos', metavar='CARPETA')
    args = parser.parse_args()
    if args.ejecutar:
        from app_facturas.ejecutor import ejecutar
        return ejecutar(args.ejecutar, args.simular)
    try:
        from app_facturas.escritorio import iniciar
        return iniciar(args.datos)
    except Exception:
        import ctypes
        import traceback
        from app_facturas.datos import carpeta_datos
        carpeta = args.datos or carpeta_datos()
        try:
            Path(carpeta).mkdir(parents=True, exist_ok=True)
            (Path(carpeta) / 'error.log').write_text(traceback.format_exc(), encoding='utf-8')
        except OSError:
            pass
        ctypes.windll.user32.MessageBoxW(None, 'No se pudo abrir la aplicación. Consultá el archivo error.log en la carpeta de esta aplicación.', 'Descarga de facturas', 16)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
