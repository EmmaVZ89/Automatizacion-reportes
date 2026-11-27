"""Adaptador del ejecutor original con cancelación cooperativa para escritorio."""
import json
import sys
import threading
import traceback
from pathlib import Path


def ejecutar(trabajo, simular=None):
    from app.reportes.descarga_facturas import ejecutar as original
    from app.reportes._comun import protocolo

    cancelar = threading.Event()
    continuar = threading.Event()
    esperando = threading.Event()

    def comandos():
        for linea in sys.stdin:
            try:
                orden = json.loads(linea)
            except ValueError:
                continue
            if orden.get('t') == 'cancelar':
                cancelar.set()
                continuar.set()
            elif orden.get('t') == 'continuar' and orden.get('id') == 'login' and esperando.is_set():
                continuar.set()
        cancelar.set()
        continuar.set()

    def comprobar():
        if cancelar.is_set():
            raise protocolo.Cancelado()

    def avisar(objeto):
        comprobar()
        protocolo._emitir(objeto)

    def esperar(identificador, mensaje, boton='Continuar'):
        comprobar()
        continuar.clear()
        esperando.set()
        protocolo._emitir({'t': 'esperar', 'id': identificador, 'm': mensaje, 'boton': boton})
        while not continuar.wait(.2):
            comprobar()
        esperando.clear()
        comprobar()

    protocolo.preparar_salida()
    protocolo.log = lambda m: avisar({'t': 'log', 'm': str(m)})
    protocolo.paso = lambda m: avisar({'t': 'paso', 'm': str(m)})
    protocolo.progreso = lambda v, m='': avisar({'t': 'progreso', 'v': max(0.0, min(1.0, float(v))), 'm': str(m)})
    protocolo.esperar = esperar
    threading.Thread(target=comandos, daemon=True).start()
    try:
        return original.correr(trabajo, simular)
    except protocolo.Cancelado:
        protocolo._emitir({'t': 'log', 'm': 'Descarga cancelada. Los PDF ya copiados y el registro parcial quedan guardados.'})
        return 2
    except Exception as exc:
        (Path(trabajo) / 'error.log').write_text(traceback.format_exc(), encoding='utf-8')
        mensaje = str(exc) if isinstance(exc, original.ESPERABLES) else 'No se pudo completar la descarga. Revisá el registro de esta descarga.'
        protocolo._emitir({'t': 'error', 'm': mensaje})
        return 1
