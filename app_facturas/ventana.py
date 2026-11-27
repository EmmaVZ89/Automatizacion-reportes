"""Ventana nativa: no inicia el servidor ni depende de un cierre mensual."""
import os
import queue
import shutil
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from app.reportes.descarga_facturas.reporte import REPORTE
from . import VERSION
from .datos import Datos, TABLAS, validar
from .proceso import Proceso

NOMBRES = {'preparando': 'Preparando', 'corriendo': 'Descargando', 'esperando': 'Esperando tu confirmación',
           'cancelando': 'Cancelando', 'cancelada': 'Cancelada', 'terminada': 'Terminada',
           'error': 'Con errores', 'interrumpida': 'Interrumpida'}


def abrir(ruta):
    try:
        os.startfile(str(ruta))
    except OSError:
        messagebox.showerror('No se pudo abrir', 'La carpeta o el archivo ya no está disponible.')


class Ventana:
    def __init__(self, raiz, datos):
        self.raiz, self.datos = raiz, datos
        self.proceso = Proceso(datos)
        self.archivos = []
        self.preparando = False
        self.cerrando = False
        self.mensajes = queue.Queue()
        self.espera = None
        raiz.title('Descarga de facturas')
        raiz.geometry('1060x750')
        raiz.minsize(850, 700)
        raiz.configure(bg='#F4EBD3')
        estilo = ttk.Style(raiz)
        estilo.theme_use('clam')
        estilo.configure('.', font=('Segoe UI', 10), background='#F8FAFC', foreground='#012A7C')
        estilo.configure('TButton', padding=(12, 7))
        estilo.configure('Principal.TButton', background='#037BC1', foreground='white')
        estilo.map('Principal.TButton', background=[('active', '#012A7C'), ('disabled', '#DCE4EC')])
        estilo.configure('TEntry', fieldbackground='white')
        estilo.configure('Treeview', rowheight=27, background='white', fieldbackground='white')
        estilo.configure('Treeview.Heading', background='#012A7C', foreground='white', padding=6)
        estilo.configure('Horizontal.TProgressbar', background='#45CEAA', troughcolor='#DCE4EC')
        cabecera = tk.Frame(raiz, bg='#012A7C', padx=24, pady=17)
        cabecera.pack(fill='x')
        tk.Label(cabecera, text='Descarga de facturas', bg='#012A7C', fg='white',
                 font=('Segoe UI', 22, 'bold')).pack(anchor='w')
        tk.Label(cabecera, text='Del listado Excel a tus PDF, organizados por concepto.',
                 bg='#012A7C', fg='white', font=('Segoe UI', 10)).pack(anchor='w', pady=(4, 0))
        self.pestanas = ttk.Notebook(raiz)
        self.pestanas.pack(fill='both', expand=True, padx=16, pady=14)
        self.descarga = ttk.Frame(self.pestanas, padding=16)
        self.historia = ttk.Frame(self.pestanas, padding=16)
        self.config = ttk.Frame(self.pestanas, padding=16)
        for panel, titulo in ((self.descarga, 'Descargar'), (self.historia, 'Historial'), (self.config, 'Configuración')):
            self.pestanas.add(panel, text=titulo)
        opciones = {p['clave']: p.get('default', '') for p in REPORTE['parametros']}
        try:
            opciones.update(datos.configuracion())
        except (ValueError, OSError):
            messagebox.showwarning('Configuración', 'No se pudieron leer las opciones guardadas. Volvé a completarlas.')
        self.valores = {p['clave']: tk.StringVar(value=opciones.get(p['clave'], '')) for p in REPORTE['parametros']}
        self._descarga()
        self._configuracion()
        self._historial()
        ttk.Label(raiz, text=f'Creada por Fabiola Catalán Rivas  ·  Versión {VERSION}',
                  font=('Segoe UI', 9), background='#F4EBD3').pack(side='bottom', before=self.pestanas, pady=(0, 8))
        raiz.protocol('WM_DELETE_WINDOW', self.cerrar)
        raiz.after(100, self.actualizar)

    def _descarga(self):
        panel = self.descarga
        ttk.Label(panel, text='1. Elegí los listados de facturas', font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        fila = ttk.Frame(panel)
        fila.pack(fill='x', pady=(8, 12))
        self.lista = tk.Listbox(fila, height=3, selectmode='extended', font=('Segoe UI', 10),
                              bg='white', fg='#012A7C', relief='solid', borderwidth=1)
        self.lista.pack(side='left', fill='x', expand=True)
        botones = ttk.Frame(fila)
        botones.pack(side='left', padx=(12, 0))
        self.agregar = ttk.Button(botones, text='Agregar Excel…', command=self.elegir)
        self.agregar.pack(fill='x')
        self.quitar = ttk.Button(botones, text='Quitar seleccionados', command=self.eliminar)
        self.quitar.pack(fill='x', pady=(5, 0))
        ttk.Label(panel, text='2. Elegí dónde guardar los PDF', font=('Segoe UI', 12, 'bold')).pack(anchor='w')
        fila = ttk.Frame(panel)
        fila.pack(fill='x', pady=(8, 12))
        self.destino = ttk.Entry(fila, textvariable=self.valores['destino'])
        self.destino.pack(side='left', fill='x', expand=True)
        self.elegir_destino = ttk.Button(fila, text='Elegir carpeta…', command=self.carpeta)
        self.elegir_destino.pack(side='left', padx=(10, 0))
        filtros = ttk.LabelFrame(panel, text='Filtros opcionales', padding=10)
        filtros.pack(fill='x')
        for i, (clave, texto) in enumerate((('desde', 'Emisión desde'), ('hasta', 'Emisión hasta'), ('concepto', 'Concepto a buscar'))):
            ttk.Label(filtros, text=texto).grid(row=0, column=i, sticky='w', padx=(0, 12))
            ttk.Entry(filtros, textvariable=self.valores[clave]).grid(row=1, column=i, sticky='ew', padx=(0, 12), pady=5)
            filtros.columnconfigure(i, weight=1)
        ttk.Label(filtros, text='Fechas: día/mes/año. Dejá los campos vacíos para incluir todo.').grid(row=2, column=0, columnspan=3, sticky='w')
        fila = ttk.Frame(panel)
        fila.pack(fill='x', pady=14)
        self.iniciar_btn = ttk.Button(fila, text='Iniciar descarga', style='Principal.TButton', command=self.iniciar)
        self.iniciar_btn.pack(side='left')
        self.cancelar_btn = ttk.Button(fila, text='Cancelar', command=self.cancelar, state='disabled')
        self.cancelar_btn.pack(side='left', padx=8)
        self.resultados_btn = ttk.Button(fila, text='Ver resultados', command=self.resultado_actual, state='disabled')
        self.resultados_btn.pack(side='right')
        self.estado = tk.StringVar(value='Lista para comenzar. Revisá la conexión en Configuración antes de la primera descarga.')
        ttk.Label(panel, textvariable=self.estado, wraplength=950).pack(anchor='w')
        self.barra = ttk.Progressbar(panel, maximum=100)
        self.barra.pack(fill='x', pady=(8, 8))
        self.login = ttk.Frame(panel)
        self.login_mensaje = ttk.Label(self.login, wraplength=740)
        self.login_mensaje.pack(side='left', fill='x', expand=True)
        ttk.Button(self.login, text='Ya inicié sesión · Continuar', command=self.continuar, style='Principal.TButton').pack(side='right')
        self.registro = tk.Text(panel, height=3, bg='white', fg='#012A7C', font=('Segoe UI', 9), state='disabled', wrap='word')
        self.registro.pack(fill='both', expand=True, pady=(8, 0))

    def _configuracion(self):
        panel = self.config
        ttk.Label(panel, text='Conexión a la biblioteca de facturas', font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        ttk.Label(panel, text='Se guardan en esta aplicación. La primera vez, Chrome te pedirá iniciar sesión.', wraplength=800).pack(anchor='w', pady=(6, 16))
        for clave, titulo in (('origen', 'Dirección de SharePoint (https://organizacion.sharepoint.com)'),
                              ('sitio', 'Ruta del sitio'), ('biblioteca', 'Ruta de la biblioteca de comprobantes')):
            ttk.Label(panel, text=titulo).pack(anchor='w', pady=(10, 4))
            ttk.Entry(panel, textvariable=self.valores[clave]).pack(fill='x')
        ttk.Button(panel, text='Traer opciones de Reportes de cierre…', command=self.importar).pack(anchor='w', pady=18)
        ttk.Label(panel, text='Elegí el archivo de configuración de Reportes de cierre. Sólo se leen la conexión y la carpeta destino.\n'
                  'El historial y la sesión de Chrome de esta aplicación son propios.', wraplength=800).pack(anchor='w')
        ttk.Label(panel, text='Los cambios se guardan al iniciar una descarga. Necesitás Google Chrome instalado.', wraplength=800).pack(anchor='w', pady=18)
        ttk.Button(panel, text='Abrir carpeta de esta aplicación', command=lambda: abrir(self.datos.raiz)).pack(anchor='w')

    def _historial(self):
        ttk.Label(self.historia, text='Tus descargas', font=('Segoe UI', 14, 'bold')).pack(anchor='w', pady=(0, 12))
        marco = ttk.Frame(self.historia)
        marco.pack(fill='both', expand=True)
        self.historial = ttk.Treeview(marco, columns=('fecha', 'estado', 'archivos'), show='headings', selectmode='browse')
        for col, titulo, ancho in (('fecha', 'Fecha y hora', 180), ('estado', 'Estado', 160), ('archivos', 'Listados', 480)):
            self.historial.heading(col, text=titulo)
            self.historial.column(col, width=ancho)
        self.historial.pack(side='left', fill='both', expand=True)
        barra = ttk.Scrollbar(marco, orient='vertical', command=self.historial.yview)
        barra.pack(side='right', fill='y')
        self.historial.configure(yscrollcommand=barra.set)
        self.historial.bind('<Double-1>', lambda e: self.ver_seleccion())
        fila = ttk.Frame(self.historia)
        fila.pack(fill='x', pady=12)
        ttk.Button(fila, text='Ver resultados', command=self.ver_seleccion).pack(side='left')
        ttk.Button(fila, text='Actualizar', command=self.cargar_historial).pack(side='left', padx=8)
        self.cargar_historial()

    def cargar_historial(self):
        self.historial.delete(*self.historial.get_children())
        for t in self.datos.historial():
            self.historial.insert('', 'end', iid=t['id'], values=(t['creado'][:19].replace('T', ' '), NOMBRES.get(t['estado'], t['estado']), ', '.join(t['archivos'])))

    def elegir(self):
        nuevos = filedialog.askopenfilenames(title='Elegir listados', filetypes=[('Listados Excel', '*.xlsx *.xlsm')])
        lista = list(dict.fromkeys(self.archivos + list(nuevos)))
        if len(lista) > 10:
            messagebox.showinfo('Listados', 'Podés elegir hasta diez listados por descarga.')
            return
        self.archivos = lista
        self.lista.delete(0, 'end')
        for archivo in lista:
            self.lista.insert('end', archivo)

    def eliminar(self):
        for i in reversed(self.lista.curselection()):
            self.archivos.pop(i)
            self.lista.delete(i)

    def carpeta(self):
        destino = filedialog.askdirectory(title='Carpeta destino de los PDF')
        if destino:
            self.valores['destino'].set(destino)

    def importar(self):
        ruta = filedialog.askopenfilename(title='Elegir configuración de Reportes de cierre', filetypes=[('Configuración', '*.json')])
        if ruta:
            try:
                for k, v in self.datos.importar_opciones(ruta).items():
                    self.valores[k].set(v)
            except (ValueError, OSError, AttributeError):
                messagebox.showerror('Opciones', 'No se pudieron leer las opciones del archivo elegido.')

    def bloquear(self, activo):
        for control in (self.agregar, self.quitar, self.destino, self.elegir_destino, self.iniciar_btn):
            control.configure(state='disabled' if activo else 'normal')
        self.cancelar_btn.configure(state='normal' if activo and not self.preparando else 'disabled')
        self.pestanas.tab(self.config, state='disabled' if activo else 'normal')

    def iniciar(self, simular=None):
        if self.preparando or self.proceso.proceso is not None:
            return
        try:
            opciones = validar(self.archivos, {k: v.get() for k, v in self.valores.items()})
        except (ValueError, OSError) as exc:
            messagebox.showwarning('Revisá las opciones', str(exc))
            return
        self.preparando = True
        self.bloquear(True)
        self.resultados_btn.configure(state='disabled')
        self.estado.set('Preparando una copia de los listados…')
        self.barra['value'] = 0
        self.registro.configure(state='normal')
        self.registro.delete('1.0', 'end')
        self.registro.configure(state='disabled')
        archivos = list(self.archivos)

        def preparar():
            try:
                trabajo = self.datos.crear(archivos, opciones)
                self.proceso.iniciar(trabajo, simular=simular)
                self.mensajes.put(('preparado', None))
            except Exception:
                (self.datos.raiz / 'error.log').write_text(traceback.format_exc(), encoding='utf-8')
                self.mensajes.put(('fallo', 'No se pudo preparar la descarga. Revisá los archivos, el espacio disponible y los permisos.'))
        threading.Thread(target=preparar, daemon=True).start()

    def anotar(self, texto):
        self.registro.configure(state='normal')
        self.registro.insert('end', texto + '\n')
        if int(self.registro.index('end-1c').split('.')[0]) > 300:
            self.registro.delete('1.0', '50.0')
        self.registro.see('end')
        self.registro.configure(state='disabled')

    def actualizar(self):
        try:
            while True:
                tipo, mensaje = self.mensajes.get_nowait()
                self.preparando = False
                self.bloquear(self.proceso.proceso is not None)
                if tipo == 'fallo':
                    self.estado.set(mensaje)
                    messagebox.showerror('Descarga', mensaje)
        except queue.Empty:
            pass
        for _ in range(100):
            try:
                e = self.proceso.eventos.get_nowait()
            except queue.Empty:
                break
            tipo = e.get('t')
            if tipo in ('log', 'paso', 'error'):
                self.anotar(e.get('m', ''))
                if tipo in ('paso', 'error'):
                    self.estado.set(e.get('m', ''))
            elif tipo == 'progreso':
                self.barra['value'] = 100 * float(e.get('v', 0))
                if e.get('m'):
                    self.estado.set(e['m'])
            elif tipo == 'esperar':
                self.espera = e['id']
                self.login_mensaje.configure(text=e.get('m', 'Iniciá sesión en Chrome y continuá.'))
                self.login.pack(fill='x', before=self.registro, pady=8)
                self.estado.set('Iniciá sesión en Chrome y después presioná Continuar.')
            elif tipo == 'fin':
                self.login.pack_forget()
                self.espera = None
                self.bloquear(False)
                self.resultados_btn.configure(state='normal')
                t = e['trabajo']
                resumen = t.get('resumen') or {}
                texto = NOMBRES[t['estado']]
                if resumen:
                    texto += f" · {resumen.get('facturas_unicas', 0)} facturas únicas · {resumen.get('filas_a_revisar', 0)} filas a revisar"
                self.estado.set(t.get('error') or texto)
                if t['estado'] == 'terminada':
                    self.barra['value'] = 100
                self.cargar_historial()
        if self.cerrando and not self.preparando and self.proceso.proceso is None:
            self.raiz.destroy()
            return
        self.raiz.after(100, self.actualizar)

    def continuar(self):
        if self.espera:
            self.proceso.continuar(self.espera)
            self.espera = None
            self.login.pack_forget()
            self.estado.set('Descargando…')

    def cancelar(self):
        self.proceso.cancelar()
        self.login.pack_forget()
        self.cancelar_btn.configure(state='disabled')
        self.estado.set('Cancelando… Los PDF ya guardados se conservan.')

    def resultado_actual(self):
        if self.proceso.trabajo:
            Resultados(self.raiz, self.datos, self.proceso.trabajo)

    def ver_seleccion(self):
        seleccion = self.historial.selection()
        if seleccion:
            Resultados(self.raiz, self.datos, self.datos.leer(seleccion[0]))

    def cerrar(self):
        if self.preparando:
            messagebox.showinfo('Preparando', 'Esperá a que termine de preparar los archivos para cerrar.')
        elif self.proceso.proceso is not None:
            if messagebox.askyesno('Cerrar aplicación', 'Hay una descarga en curso. ¿Querés cancelarla y cerrar? Los PDF ya guardados se conservan.'):
                self.cerrando = True
                self.cancelar()
        else:
            self.raiz.destroy()


class Resultados:
    def __init__(self, raiz, datos, trabajo):
        self.datos, self.trabajo, self.desde = datos, trabajo, 0
        self.ventana = tk.Toplevel(raiz)
        self.ventana.title('Resultados de la descarga')
        self.ventana.geometry('1100x650')
        panel = ttk.Frame(self.ventana, padding=18)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text=NOMBRES.get(trabajo['estado'], trabajo['estado']), font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(panel, text=trabajo.get('error') or 'Los resultados parciales también se conservan si cancelaste.', wraplength=1000).pack(anchor='w', pady=8)
        opciones = ttk.Frame(panel)
        opciones.pack(fill='x', pady=8)
        self.tabla = tk.StringVar(value='Resultado de la descarga')
        self.tablas = {'Resultado de la descarga': 'descarga', 'Filas del listado a revisar': 'entrada_a_revisar'}
        selector = ttk.Combobox(opciones, textvariable=self.tabla, values=list(self.tablas), state='readonly', width=28)
        selector.pack(side='left')
        selector.bind('<<ComboboxSelected>>', lambda e: self.buscar())
        self.filtro = tk.StringVar()
        entrada = ttk.Entry(opciones, textvariable=self.filtro)
        entrada.pack(side='left', fill='x', expand=True, padx=8)
        entrada.bind('<Return>', lambda e: self.buscar())
        ttk.Button(opciones, text='Buscar', command=self.buscar).pack(side='left')
        marco = ttk.Frame(panel)
        marco.pack(fill='both', expand=True)
        self.grilla = ttk.Treeview(marco, show='headings', selectmode='browse')
        self.grilla.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(marco, orient='vertical', command=self.grilla.yview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(marco, orient='horizontal', command=self.grilla.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        self.grilla.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        marco.rowconfigure(0, weight=1)
        marco.columnconfigure(0, weight=1)
        pie = ttk.Frame(panel)
        pie.pack(fill='x', pady=(12, 0))
        self.anterior = ttk.Button(pie, text='Anterior', command=lambda: self.pagina(-250))
        self.anterior.pack(side='left')
        self.conteo = tk.StringVar()
        ttk.Label(pie, textvariable=self.conteo).pack(side='left', padx=12)
        self.siguiente = ttk.Button(pie, text='Siguiente', command=lambda: self.pagina(250))
        self.siguiente.pack(side='left')
        ttk.Button(pie, text='Guardar tabla completa…', command=self.exportar).pack(side='right')
        acciones = ttk.Frame(panel)
        acciones.pack(fill='x', pady=(12, 0))
        ttk.Button(acciones, text='Abrir carpeta de PDF', command=lambda: abrir(trabajo['destino'])).pack(side='left')
        ttk.Button(acciones, text='Abrir registro de esta descarga', command=lambda: abrir(datos.carpeta(trabajo))).pack(side='left', padx=8)
        self.cargar()

    def buscar(self):
        self.desde = 0
        self.cargar()

    def pagina(self, cambio):
        self.desde = max(0, self.desde + cambio)
        self.cargar()

    def cargar(self):
        columnas, filas, total = self.datos.resultados(self.trabajo, self.tablas[self.tabla.get()], self.desde, self.filtro.get())
        self.grilla.delete(*self.grilla.get_children())
        # Índices únicos: admite columnas de entrada con el mismo título.
        self.grilla['columns'] = list(range(len(columnas)))
        for i, nombre in enumerate(columnas):
            self.grilla.heading(i, text=nombre)
            self.grilla.column(i, width=160, stretch=False)
        for fila in filas:
            self.grilla.insert('', 'end', values=fila)
        self.conteo.set(f'{self.desde + 1 if total else 0}–{min(self.desde + 250, total)} de {total}')
        self.anterior.configure(state='normal' if self.desde else 'disabled')
        self.siguiente.configure(state='normal' if self.desde + 250 < total else 'disabled')

    def exportar(self):
        origen = self.datos.carpeta(self.trabajo) / 'salidas' / TABLAS[self.tablas[self.tabla.get()]]
        if not origen.is_file():
            messagebox.showinfo('Tabla', 'Todavía no hay resultados para esta tabla.', parent=self.ventana)
            return
        destino = filedialog.asksaveasfilename(parent=self.ventana, initialfile=origen.name, defaultextension='.csv', filetypes=[('Tabla para Excel', '*.csv')])
        if destino:
            try:
                shutil.copyfile(origen, destino)
            except shutil.SameFileError:
                pass
            except OSError:
                messagebox.showerror('Tabla', 'No se pudo guardar. Elegí otra carpeta o cerrá el archivo en Excel.', parent=self.ventana)


def iniciar(carpeta=None):
    # Tcl necesita rutas extendidas en Windows para carpetas largas o redirigidas.
    if os.name == 'nt':
        for clave in ('TCL_LIBRARY', 'TK_LIBRARY'):
            ruta = os.environ.get(clave)
            if ruta and not ruta.replace('\\', '/').startswith('//?/'):
                absoluta = Path(ruta).absolute().as_posix()
                os.environ[clave] = '//?/UNC/' + absoluta[2:] if absoluta.startswith('//') else '//?/' + absoluta
    raiz = tk.Tk()
    raiz.withdraw()
    candado = None
    try:
        datos = Datos(carpeta)
        # La sesión persistente de Chrome sólo puede usarse desde una ventana.
        import msvcrt
        candado = (datos.raiz / '.instancia').open('a+b')
        if candado.tell() == 0:
            candado.write(b'0')
            candado.flush()
        candado.seek(0)
        try:
            msvcrt.locking(candado.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            messagebox.showinfo('Descarga de facturas', 'La aplicación ya está abierta. Buscá su ventana en la barra de tareas.')
            return
        datos.recuperar()

        def error(tipo, valor, traza):
            (datos.raiz / 'error.log').write_text(''.join(traceback.format_exception(tipo, valor, traza)), encoding='utf-8')
            messagebox.showerror('Descarga de facturas', 'No se pudo completar esta acción. El detalle quedó guardado en la carpeta de esta aplicación.')
        raiz.report_callback_exception = error
        Ventana(raiz, datos)
        raiz.deiconify()
        raiz.mainloop()
    finally:
        if candado:
            candado.close()
        try:
            raiz.destroy()
        except tk.TclError:
            pass
