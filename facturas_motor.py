"""Entrada del motor de escritorio: no importa Qt ni inicia la ventana de la aplicación."""
import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
for ruta in (RAIZ, RAIZ / 'vendor'):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))


def main():
    parser = argparse.ArgumentParser(description='Motor de descarga de facturas')
    parser.add_argument('--ejecutar', metavar='CARPETA')
    parser.add_argument('--simular', metavar='CARPETA', help=argparse.SUPPRESS)
    parser.add_argument('--comprobar-navegador', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.comprobar_navegador:
        # Prueba local de arranque: perfil temporal y página en blanco, sin la sesión de la usuaria.
        import json
        import tempfile
        import time
        from playwright.sync_api import sync_playwright
        inicio = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix='facturas-comprobacion-') as perfil:
            with sync_playwright() as p:
                with p.chromium.launch_persistent_context(perfil, channel='chrome', headless=False) as contexto:
                    pagina = contexto.pages[0] if contexto.pages else contexto.new_page()
                    pagina.goto('about:blank')
                    print(json.dumps({'chrome_abierto': True, 'segundos': round(time.perf_counter()-inicio, 3)}), flush=True)
        return 0
    if not args.ejecutar:
        parser.error('Falta --ejecutar.')
    from app.reportes._comun import protocolo
    protocolo.preparar_salida()
    protocolo._emitir({'t': 'paso', 'm': 'Iniciando la descarga…'})
    from app_facturas.ejecutor import ejecutar
    return ejecutar(args.ejecutar, args.simular)


if __name__ == '__main__':
    raise SystemExit(main())
