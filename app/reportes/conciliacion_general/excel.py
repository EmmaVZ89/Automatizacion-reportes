"""Presentación XLSX sin dependencias. No calcula ni cambia claves o saldos.

Copia de legado/conciliacion_general/excel_general.py. Los lectores del CSV (`filas_resumen`,
`filas_detalle`) se exponen aparte para que ejecutar.py vuelque las mismas filas a sqlite."""
import csv
import itertools
from datetime import date
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape, quoteattr
import re

from .._comun.xlsx_escritura import nombre_de_hoja

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
LABELS = {
    'SIN COINCIDENCIA - ERP SOLO ABIERTOS': 'SOLO EN SGA — REVISAR EN ERP',
    'SOLO ERP - REVISAR': 'SOLO EN ERP — REVISAR EN SGA',
    'REVISAR IDENTIFICACION - SGA': 'SIN COMPROBANTE EN SGA — REVISAR',
}
COLUMNAS_RESUMEN = ['Control', 'Saldo SGA', 'Saldo ERP', 'Diferencia', 'Resultado / cantidad', 'Detalle']

def label(value):
    return LABELS.get(value, value)

def column(i):
    result = ''
    while i:
        i, rem = divmod(i-1, 26)
        result = chr(65+rem)+result
    return result

def clean(value):
    # XML 1.0 no admite caracteres de control. Texto explícito: nunca fórmula.
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(value))[:32767]

# Columnas del detalle por nombre (no por posición): así sirve también para los CSV de antes de las fechas.
IMPORTES = ('Saldo SGA', 'Saldo ERP', 'Diferencia SGA menos ERP')
NUMERICAS = IMPORTES + ('Filas SGA', 'Filas ERP')
FECHAS = ('Fecha SGA', 'Fecha ERP')
ANCHOS = {'Tipo': 20, 'Cliente': 14, 'Fecha SGA': 12, 'Fecha ERP': 12, 'Comprobante': 30, 'CUIT': 18, 'Razon social': 45,
          'Saldo SGA': 24, 'Saldo ERP': 24, 'Diferencia SGA menos ERP': 26, 'Resultado': 48, 'Filas SGA': 12, 'Filas ERP': 12,
          'Origen SGA (primeras 5)': 55, 'Origen ERP (primeras 5)': 55, 'Estado revision': 25, 'Observaciones': 65, 'Fondo': 30,
          'Detalle identificacion': 55}
EXCEL_CERO = date(1899, 12, 30)
MAX_FILAS = 1048576  # filas de una hoja de Excel, encabezado incluido
HOJA_DETALLE = 'Conciliación general'

def encabezado(csv_path):
    with Path(csv_path).open(encoding='utf-8-sig', newline='') as f:
        return next(csv.reader(f, delimiter=';'))

def sheet(z, name, rows, numeric, widths, filter_rows=False, dates=(), money=(6, 7, 8)):
    with z.open(name, 'w') as stream:
        def write(s): stream.write(s.encode('utf-8'))
        write('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>')
        write(f'<worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>')
        for i, width in enumerate(widths, 1):
            write(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')
        write('</cols><sheetData>')
        count = 0
        for count, row in enumerate(rows, 1):
            if count > MAX_FILAS: raise ValueError('El detalle supera el máximo de filas de Excel.')
            write(f'<row r="{count}">')
            for i, value in enumerate(row, 1):
                if value == '' or value is None: continue
                ref = column(i)+str(count)
                if count > 1 and i in dates and re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(value)):
                    # fecha real (número de serie con formato de fecha): se ordena y filtra como fecha en Excel
                    write(f'<c r="{ref}" s="4" t="n"><v>{(date.fromisoformat(value) - EXCEL_CERO).days}</v></c>')
                elif count > 1 and i in numeric:
                    # Únicamente columnas generadas por el cálculo; no inferir IDs.
                    if not re.fullmatch(r'-?\d+(?:\.\d+)?', str(value)):
                        raise ValueError(f'Número inválido en {name} {ref}')
                    write(f'<c r="{ref}" s="{2 if (not filter_rows or i in money) else 3}" t="n"><v>{value}</v></c>')
                else:
                    style = 1 if count == 1 else 0
                    write(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(clean(value))}</t></is></c>')
            write('</row>')
        write('</sheetData>')
        if filter_rows and count:
            write(f'<autoFilter ref="A1:{column(len(widths))}{count}"/>')
        write('</worksheet>')
    return count

def filas_resumen(csv_path):
    """Filas CONTROL del CSV como filas de la hoja Resumen (sin encabezado; ver COLUMNAS_RESUMEN)."""
    controls = []
    with Path(csv_path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f, delimiter=';'); c = {n: i for i, n in enumerate(next(reader))}
        for row in reader:
            if row[0] == 'CONTROL':
                concept = row[c['Comprobante']]
                for old, new in LABELS.items(): concept = concept.replace(old, new)
                controls.append([concept,row[c['Saldo SGA']],row[c['Saldo ERP']],row[c['Diferencia SGA menos ERP']],label(row[c['Resultado']]),row[c['Observaciones']]])
    return controls

def _filas_detalle_original(csv_path):
    """Encabezado y filas de datos del CSV (sin CONTROL) con los estados con etiqueta. Desde la v1.5 el CSV ya
    trae el Tipo visible (RC-X, OP-X, PENDIENTE...): no se reemplaza."""
    with Path(csv_path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f, delimiter=';')
        cabecera = next(reader)
        resultado = cabecera.index('Resultado')
        yield cabecera
        for row in reader:
            if row[0] == 'CONTROL': continue
            row[resultado] = label(row[resultado])
            yield row

def filas_detalle(csv_path):
    from .identificacion import identidades, completar
    originales = _filas_detalle_original(csv_path)
    cabecera = next(originales)
    if not {'Cliente', 'CUIT', 'Razon social'}.issubset(cabecera):
        yield cabecera
        yield from originales
        return
    mapa = identidades((dict(zip(cabecera, fila)) for fila in originales), Path(csv_path).parent / 'trazabilidad.sqlite')
    yield cabecera
    originales = _filas_detalle_original(csv_path)
    next(originales)
    for fila in originales:
        enriquecida = completar(dict(zip(cabecera, fila)), mapa)
        yield [enriquecida[c] for c in cabecera]


def export_excel(csv_path, output):
    """Separar controles v1.3 del detalle; compatible con resultados anteriores."""
    csv_path, output = Path(csv_path), Path(output)
    summary = [list(COLUMNAS_RESUMEN)] + filas_resumen(csv_path)
    # Lo que no entra en una hoja sigue en "Conciliación general (2)", "(3)"…, con el mismo encabezado. También el
    # Resumen, que lleva una fila por alerta.
    capacidad = MAX_FILAS - 1
    def partes(nombre, cantidad):
        return [nombre_de_hoja(nombre, k) for k in range(1, max(1, -(-cantidad // capacidad)) + 1)]
    hojas_resumen = partes('Resumen', len(summary) - 1)
    hojas = hojas_resumen + partes(HOJA_DETALLE, sum(1 for _ in filas_detalle(csv_path)) - 1)
    temporary = output.with_suffix('.temporal.xlsx')
    try:
        with ZipFile(temporary, 'w', ZIP_DEFLATED, compresslevel=6) as z:
            z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'+''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(hojas) + 1))+'</Types>')
            z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
            z.writestr('xl/workbook.xml', f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'+''.join(f'<sheet name={quoteattr(x)} sheetId="{i}" r:id="r{i}"/>' for i, x in enumerate(hojas, 1))+'</sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(f'<Relationship Id="r{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(hojas) + 1))+'<Relationship Id="styles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
            z.writestr('xl/styles.xml', f'<styleSheet xmlns="{NS}"><fonts count="2"><font><sz val="11"/><name val="Arial"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Arial"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF012A7C"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="5"><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0"/><xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
            # Resumen: texto explícito para alcances/estados, importes numéricos.
            controles = iter(summary[1:])
            for i in range(1, len(hojas_resumen) + 1):
                sheet(z,f'xl/worksheets/sheet{i}.xml',itertools.chain([summary[0]], itertools.islice(controles, capacidad)),{2,3,4},[48,24,24,24,48,100])
            cab = encabezado(csv_path)
            posicion = lambda nombres: {i for i, n in enumerate(cab, 1) if n in nombres}
            detalle = filas_detalle(csv_path)
            cabecera = next(detalle)
            n = 0
            for i in range(len(hojas_resumen) + 1, len(hojas) + 1):
                n += sheet(z,f'xl/worksheets/sheet{i}.xml',itertools.chain([cabecera], itertools.islice(detalle, capacidad)),posicion(NUMERICAS),
                           [ANCHOS.get(x, 20) for x in cab],True,dates=posicion(FECHAS),money=posicion(IMPORTES)) - 1
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return n
