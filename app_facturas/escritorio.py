"""Ventana Qt con el mismo contenedor y componentes visuales de Extractos."""
import os
import threading
from pathlib import Path

from .datos import Datos
from .web import Controlador, WEB, crear_servidor


def iniciar(carpeta=None, al_cargar=None, oculta=False, fabrica=Controlador):
    import msvcrt
    import ctypes
    from PySide6.QtCore import QObject, Signal, Slot, QTimer, QUrl, QStandardPaths
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMainWindow, QFileDialog
    from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView

    datos = Datos(carpeta)
    candado = (datos.raiz/'.instancia').open('a+b', buffering=0)
    if os.fstat(candado.fileno()).st_size == 0:
        candado.write(b'1')
    candado.seek(0)
    try:
        msvcrt.locking(candado.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        candado.close()
        ctypes.windll.user32.MessageBoxW(None, 'La aplicación ya está abierta. Buscá su ventana en la barra de tareas.', 'Descarga de facturas', 64)
        return
    datos.recuperar()
    app = QApplication.instance() or QApplication([])
    app.setApplicationName('Descarga de facturas')
    ventana = None
    controlador = None

    class Puente(QObject):
        pedido = Signal(object)

        @Slot(object)
        def elegir(self, pedido):
            try:
                tipo = pedido['tipo']
                if tipo == 'listados':
                    pedido['valor'], _ = QFileDialog.getOpenFileNames(ventana, 'Elegir listados de facturas', '', 'Listados Excel (*.xlsx *.xlsm)')
                elif tipo == 'configuracion':
                    pedido['valor'], _ = QFileDialog.getOpenFileName(ventana, 'Traer opciones de Reportes de cierre', '', 'Configuración (*.json)')
                else:
                    pedido['valor'] = QFileDialog.getExistingDirectory(ventana, 'Elegir carpeta destino de los PDF')
            finally:
                pedido['listo'].set()

    puente = Puente()
    puente.pedido.connect(puente.elegir)
    dialogo = threading.Lock()

    def elegir(tipo):
        if not dialogo.acquire(blocking=False):
            raise ValueError('Ya hay una ventana para elegir archivos abierta.')
        try:
            pedido = dict(tipo=tipo, valor=None, listo=threading.Event())
            puente.pedido.emit(pedido)
            while not pedido['listo'].wait(.15):
                if controlador.cerrar.is_set():
                    return None
            return pedido['valor']
        finally:
            dialogo.release()

    controlador = fabrica(datos, elegir=elegir)
    servidor, origen, clave = crear_servidor(controlador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = QUrl(origen)

    class Pagina(QWebEnginePage):
        def acceptNavigationRequest(self, destino, tipo, principal):
            return destino.scheme() == 'http' and destino.host() == url.host() and destino.port() == url.port()

        def createWindow(self, tipo):
            return None

    class Ventana(QMainWindow):
        permitir_cierre = False
        cargada = False

        def closeEvent(self, evento):
            if self.permitir_cierre or (not self.cargada and not controlador.activo):
                controlador.cerrar.set()
                evento.accept()
            else:
                evento.ignore()
                vista.page().runJavaScript("document.getElementById('salir').click()")

    ventana = Ventana()
    ventana.setWindowTitle('Descarga de facturas')
    ventana.setWindowIcon(QIcon(str(WEB/'favicon.svg')))
    ventana.resize(1280, 820)
    ventana.setMinimumSize(960, 640)
    perfil = QWebEngineProfile(ventana)
    vista = QWebEngineView(ventana)
    pagina = Pagina(perfil, vista)
    pagina.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
    vista.setPage(pagina)
    ventana.setCentralWidget(vista)

    def guardar(descarga):
        carpeta = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        archivo, _ = QFileDialog.getSaveFileName(ventana, 'Guardar resultado de la descarga',
            str(Path(carpeta)/descarga.downloadFileName()), 'Todos los archivos (*)')
        if not archivo:
            descarga.cancel()
            return
        destino = Path(archivo)
        descarga.setDownloadDirectory(str(destino.parent))
        descarga.setDownloadFileName(destino.name)
        descarga.accept()

    perfil.downloadRequested.connect(guardar)

    def cargada(ok):
        ventana.cargada = ok
        if ok and al_cargar:
            al_cargar(controlador, ventana, vista)

    vista.loadFinished.connect(cargada)

    def atender():
        controlador.procesar_eventos()
        if controlador.cerrar.is_set() and not controlador.activo:
            ventana.permitir_cierre = True
            ventana.close()
            app.quit()

    reloj = QTimer(ventana)
    reloj.timeout.connect(atender)
    reloj.start(100)
    try:
        if not oculta:
            ventana.showMaximized()
        vista.load(QUrl(origen+'/#acceso='+clave))
        app.exec()
    finally:
        controlador.cerrar.set()
        controlador.proceso.cancelar()
        if controlador.proceso.proceso:
            controlador.proceso.terminado.wait(timeout=12)
        servidor.shutdown()
        servidor.server_close()
        vista.setPage(None)
        pagina.deleteLater()
        app.processEvents()
        candado.close()
