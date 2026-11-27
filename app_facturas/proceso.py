"""Proceso de descarga, eventos para la ventana e historial persistente."""
import json
import os
import queue
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path


class Proceso:
    def __init__(self, datos):
        self.datos = datos
        self.eventos = queue.Queue(maxsize=500)
        self.proceso = None
        self.trabajo = None
        self.cancelado = False
        self.terminado = threading.Event()
        self._lock = threading.Lock()

    def iniciar(self, trabajo, simular=None):
        if self.proceso is not None:
            raise ValueError('Ya hay una descarga en curso.')
        self.trabajo = trabajo
        self.cancelado = False
        self.terminado.clear()
        self.eventos = queue.Queue(maxsize=500)
        if getattr(sys, 'frozen', False):
            comando = [str(Path(sys.executable).with_name('facturas-motor.exe')), '--ejecutar']
        else:
            python = Path(sys.executable)
            if python.name.lower() == 'pythonw.exe':
                python = python.with_name('python.exe')
            comando = [str(python), '-I', str(Path(__file__).resolve().parents[1] / 'facturas_motor.py'), '--ejecutar']
        comando.append(str(self.datos.carpeta(trabajo)))
        if simular:
            comando += ['--simular', str(simular)]
        env = {**os.environ, 'REPORTES_PROTOCOLO': '1', 'PYTHONIOENCODING': 'utf-8'}
        if getattr(sys, 'frozen', False):
            env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        try:
            self.proceso = subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                                            env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError:
            trabajo.update(estado='error', error='No se pudo iniciar la descarga.')
            self.datos.guardar(trabajo)
            raise
        trabajo['estado'] = 'corriendo'
        self.datos.guardar(trabajo)
        threading.Thread(target=self._leer, args=(self.proceso,), daemon=True).start()

    def _publicar(self, evento):
        # Nunca detener al motor si la ventana tarda en pintar o todavía no está abierta.
        try:
            self.eventos.put_nowait(evento)
        except queue.Full:
            try:
                self.eventos.get_nowait()
            except queue.Empty:
                pass
            self.eventos.put_nowait(evento)

    def _leer(self, proceso):
        try:
            with (self.datos.carpeta(self.trabajo) / 'registro.log').open('a', encoding='utf-8') as registro:
                for linea in proceso.stdout:
                    registro.write(datetime.now().strftime('%H:%M:%S ') + linea)
                    registro.flush()
                    try:
                        evento = json.loads(linea)
                        if not isinstance(evento, dict):
                            evento = {'t': 'log', 'm': linea.strip()}
                    except ValueError:
                        evento = {'t': 'log', 'm': linea.strip()}
                    with self._lock:
                        if evento.get('t') == 'esperar' and not self.cancelado:
                            self.trabajo['estado'] = 'esperando'
                            self.datos.guardar(self.trabajo)
                        elif evento.get('t') == 'resumen':
                            self.trabajo['resumen'] = evento['datos']
                        elif evento.get('t') == 'error':
                            self.trabajo['error'] = evento.get('m', '')
                    self._publicar(evento)
        except Exception as exc:
            self.trabajo['error'] = 'No se pudo guardar el registro. Revisá el espacio disponible.'
            self._publicar({'t': 'error', 'm': self.trabajo['error']})
            if proceso.poll() is None:
                self._matar(proceso)
        finally:
            codigo = proceso.wait()
            proceso.stdout.close()
            proceso.stdin.close()
            with self._lock:
                self.trabajo['estado'] = 'cancelada' if self.cancelado or codigo == 2 else ('terminada' if codigo == 0 else 'error')
                self.trabajo['fin'] = datetime.now().astimezone().isoformat(timespec='seconds')
                if codigo != 0 and not self.trabajo.get('error') and not self.cancelado:
                    self.trabajo['error'] = 'La descarga se interrumpió. Revisá el registro de esta descarga.'
                try:
                    self.datos.guardar(self.trabajo)
                finally:
                    self.proceso = None
                    self.terminado.set()
                    self._publicar({'t': 'fin', 'trabajo': dict(self.trabajo)})

    def _enviar(self, orden):
        proceso = self.proceso
        if proceso and proceso.poll() is None:
            try:
                proceso.stdin.write(json.dumps(orden) + '\n')
                proceso.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                pass

    def continuar(self, identificador):
        with self._lock:
            if self.trabajo and not self.cancelado:
                self.trabajo['estado'] = 'corriendo'
                self.datos.guardar(self.trabajo)
                self._enviar({'t': 'continuar', 'id': identificador})

    def cancelar(self):
        with self._lock:
            proceso = self.proceso
            if not proceso or self.cancelado:
                return
            self.cancelado = True
            self.trabajo['estado'] = 'cancelando'
            self.datos.guardar(self.trabajo)
            self._enviar({'t': 'cancelar'})
        threading.Thread(target=self._cancelar_bloqueo, args=(proceso,), daemon=True).start()

    @staticmethod
    def _matar(proceso):
        if proceso.poll() is not None:
            return
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(proceso.pid), '/T', '/F'], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            proceso.terminate()

    def _cancelar_bloqueo(self, proceso):
        try:
            proceso.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self._matar(proceso)

    def eventos_hasta_fin(self, timeout=30):
        while True:
            evento = self.eventos.get(timeout=timeout)
            yield evento
            if evento['t'] == 'fin':
                return
