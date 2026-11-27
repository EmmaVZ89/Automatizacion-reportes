"""Vista de impresión del informe para auditoría. El navegador guarda el PDF."""
from contextlib import closing
from datetime import datetime
from html import escape
from itertools import islice

from .exportar import hojas_de_vista

MAX_FILAS = 2000
COLUMNAS_POR_BLOQUE = 7


def _texto(valor):
    return escape(str(valor)) if valor is not None else ''


def _fecha(valor):
    if not valor:
        return '—'
    try:
        return datetime.fromisoformat(valor).strftime('%d/%m/%Y')
    except (ValueError, TypeError):
        return str(valor)


def _documento(titulo, cuerpo, imprimir=False):
    barra = ''
    if imprimir:
        barra = '''<div class="acciones">
          <p>En la ventana de impresión, elegí <strong>Guardar como PDF</strong> como destino.</p>
          <button type="button" id="guardar-pdf">Guardar como PDF</button>
        </div>'''
    return f'''<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_texto(titulo)}</title>
  <link rel="stylesheet" href="/informe.css">
  {'<script src="/imprimir-informe.js" defer></script>' if imprimir else ''}
</head>
<body>
  {barra}
  <main>{cuerpo}</main>
</body>
</html>'''


def error(mensaje):
    return _documento('Informe de resultados', f'''<header>
      <p class="etiqueta">Reportes de cierre</p>
      <h1>No se pudo preparar el informe</h1>
    </header>
    <p>{_texto(mensaje)}</p>
    <p>Volvé a la pestaña de Reportes de cierre para ajustar la selección.</p>''')


def _tabla(hoja, filas):
    columnas = hoja['columnas']
    tipos = hoja['tipos']
    bloques = range(0, len(columnas), COLUMNAS_POR_BLOQUE)
    partes = []
    for inicio in bloques:
        fin = min(inicio + COLUMNAS_POR_BLOQUE, len(columnas))
        tramo = f' · Columnas {inicio + 1} a {fin} de {len(columnas)}' if len(bloques) > 1 else ''
        partes.append(f'<section><h2>{_texto(hoja["titulo"])}{tramo}</h2>')
        if not filas:
            partes.append('<p>Esta tabla no tiene filas para la selección.</p></section>')
            break
        titulos = ''.join(f'<th scope="col">{_texto(c)}</th>' for c in columnas[inicio:fin])
        partes.append(f'<table><thead><tr><th scope="col" class="fila">N.º</th>{titulos}</tr></thead><tbody>')
        for numero, fila in enumerate(filas, 1):
            celdas = []
            for i in range(inicio, fin):
                valor = fila[i] if i < len(fila) else ''
                if valor and tipos[i] == 'fecha':
                    valor = _fecha(valor)
                celdas.append(f'<td>{_texto(valor)}</td>')
            partes.append(f'<tr><th scope="row" class="fila">{numero}</th>{"".join(celdas)}</tr>')
        partes.append('</tbody></table></section>')
    return ''.join(partes)


def vista(dominio, ejecucion, tabla, consulta, columnas, incluir_resumen):
    hojas, _, reporte = hojas_de_vista(dominio, ejecucion, tabla, consulta, columnas, incluir_resumen, limite_valores=None)
    secciones = []
    cantidad = 0
    total = 0
    for hoja in hojas:
        with closing(hoja['filas']) as filas:
            seleccion = list(islice(filas, MAX_FILAS - total + 1))
        cantidad = len(seleccion)
        total += cantidad
        if total > MAX_FILAS:
            raise ValueError('El PDF admite hasta 2.000 filas por informe. Aplicá filtros para acotar la selección o descargá el Excel.')
        secciones.append(_tabla(hoja, seleccion))

    cierre = dominio.obtener_cierre(ejecucion['cierreId']) or {}
    parametros = ejecucion.get('parametros') or {}
    periodo = cierre.get('periodo') or '—'
    corte = _fecha(parametros.get('corte') or cierre.get('corte'))
    nombre = reporte.get('nombre') or ejecucion['reporte']
    opciones = (reporte.get('variantes') or {}).get('opciones', [])
    variante = dominio.variante_de(ejecucion)
    fondo = next((v['titulo'] for v in opciones if v['valor'] == variante), '')
    version = ejecucion['version']
    estado = 'Resultado final' if ejecucion.get('final') else 'Versión de trabajo'
    datos = [
        ('Período', periodo), ('Fecha de corte', corte), ('Versión del reporte', f'v{version} · {estado}'),
        ('Fecha de la corrida', _fecha(ejecucion.get('fin') or ejecucion.get('inicio') or ejecucion.get('creado'))),
        ('Fecha de emisión', datetime.now().astimezone().strftime('%d/%m/%Y')),
        ('Filas de la tabla elegida', f'{cantidad:,}'.replace(',', '.')),
    ]
    if fondo:
        datos.append(('Fondo', fondo))
    metadatos = ''.join(f'<div><dt>{etiqueta}</dt><dd>{_texto(valor)}</dd></div>' for etiqueta, valor in datos)
    nota = _texto(hojas[-1]['nota'])
    return _documento(f'{nombre} - Informe de resultados - {periodo} - v{version}', f'''
    <header>
      <p class="etiqueta">Reportes de cierre</p>
      <h1>{_texto(nombre)}</h1>
    </header>
    <dl class="metadatos">{metadatos}</dl>
    <p class="alcance">{nota}</p>
    {"".join(secciones)}
    ''', imprimir=True)

