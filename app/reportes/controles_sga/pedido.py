"""Pedido de corrección de Mora con filas originales; no modifica el cálculo del control."""
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

from .motor import key

SALDOS = {'Saldo neto': 'ImporteNetoGravado', 'Saldo IVA': 'ImporteIVA', 'Saldo IIBB': 'ImporteIIBB'}
REQUERIDAS = {'CodigoEmpresa', 'NumeroFactura', 'FondoDeRiesgo', 'GrupoConceptoFacturacion', 'Importe'}


def paquete(dominio, e, filas=None, tabla="netos_mora"):
    if e.get('reporte') != 'controles_sga':
        raise ValueError('Este pedido corresponde a Controles SGA.')
    tablas = dominio.tablas(e['id'])
    if tabla not in ('netos_mora', 'netos_mes', 'netos_historico'):
        raise ValueError('Elegí un resultado de netos e impuestos.')
    info = next((t for t in tablas.listar() if t['tabla'] == tabla), None)
    if info is None:
        raise ValueError('Esta ejecución no tiene el control de netos e impuestos de Mora.')
    casos = set()
    marcas = defaultdict(set)
    saldos = defaultdict(set)
    causas = defaultdict(set)
    if filas is not None:
        if not filas:
            raise ValueError('Seleccioná al menos un comprobante.')
        casos = {key(tablas.fila(tabla, n)) for n in filas}
    for f in tablas.filas_completas(tabla, True):
        r = dict(zip(info['columnas'], f['valores']))
        k = key(r)
        if filas is not None and k not in casos:
            continue
        casos.add(k)
        marcas[(r.get('Archivo') or '', int(r['Fila SGA']))].update(m for m in f['_marcas'] if m not in SALDOS)
        saldos[k].update(SALDOS[m] for m in f['_marcas'] if m in SALDOS)
        causas[k].update(m for m in f['_marcas'] if m in SALDOS.values())
    for k in saldos:
        saldos[k].difference_update(causas[k])  # resaltar la causa puntual, sin pintar la emisión correcta
    if not casos:
        raise ValueError('No hay diferencias de Mora para preparar un pedido.')
    ruta = dominio.rutas(e['id'])['entradas']
    if not ruta.exists():
        raise ValueError('Faltan los archivos de origen de esta ejecución. Volvé a ejecutarla con el histórico completo de SGA.')
    entradas = json.loads(ruta.read_text(encoding='utf-8-sig')).get('sga') or []
    if not entradas or any(not Path(x['ruta']).is_file() for x in entradas):
        raise ValueError('Faltan archivos de origen. Volvé a cargar el histórico completo de SGA.')
    import openpyxl
    from openpyxl.styles import PatternFill, Font, Alignment
    from openpyxl.cell import WriteOnlyCell

    columnas = None
    seleccionadas = defaultdict(list)
    encontradas = set()
    for entrada in entradas:
        from ...indice_original import abrir
        with abrir(Path(entrada['ruta']),'',[REQUERIDAS]) as indice:
            nombres=list(indice.nombres)
            while nombres and not nombres[-1]:nombres.pop()
            if not all(nombres) or len(set(nombres)) != len(nombres):
                raise ValueError('El encabezado de origen tiene columnas vacías o repetidas.')
            if columnas is None:columnas = nombres
            if columnas != nombres:
                raise ValueError('Los tramos de SGA tienen columnas diferentes. Usá tramos con el mismo formato.')
            for numero, fila in indice.filas(claves=casos):
                fila=fila[:len(nombres)];valores=[c.value for c in fila]
                r=dict(zip(nombres,valores));k=key(r)
                if k not in casos:continue
                nombre=entrada.get('nombre') or Path(entrada['ruta']).name
                observadas=marcas.get((nombre,numero),set()) | saldos[k]
                if len(entradas)==1:observadas |= marcas.get(('',numero),set())
                seleccionadas[k].append((bool(r.get('NumeroComprobanteImputacion')),valores,[c.number_format for c in fila],observadas))
                encontradas.add((nombre,numero))
    if set(seleccionadas) != casos:
        raise ValueError('No se encontraron todos los comprobantes en los archivos de origen. Volvé a ejecutar el control.')
    numeros_encontrados = {n for _, n in encontradas}
    for (nombre, numero), campos in marcas.items():
        if campos and not ((nombre, numero) in encontradas if nombre else numero in numeros_encontrados):
            raise ValueError('Las filas observadas no coinciden con el origen. Volvé a ejecutar el control.')
    salida = openpyxl.Workbook(write_only=True)
    hoja = salida.create_sheet({'netos_mora': 'MORA', 'netos_mes': 'Mes en curso', 'netos_historico': 'Histórico'}[tabla])
    hoja.freeze_panes = 'A2'
    for i, titulo in enumerate(columnas, 1):
        hoja.column_dimensions[openpyxl.utils.get_column_letter(i)].width = (
            40 if titulo in ('RazonSocial', 'Concepto', 'ConceptoFacturacionImputacion') else
            28 if titulo in ('FondoDeRiesgo', 'GrupoConceptoFacturacion', 'EntidadFinanciera') else 22)
    hoja.row_dimensions[1].height = 32
    cabecera=[]
    for titulo in columnas:
        c=WriteOnlyCell(hoja, value=titulo);c.data_type='s'
        c.fill=PatternFill('solid', fgColor='FF012A7C');c.font=Font(name='Arial',bold=True,color='FFFFFFFF')
        c.alignment=Alignment(wrap_text=True);cabecera.append(c)
    hoja.append(cabecera)
    cantidad=0
    for k in sorted(casos):
        for _, valores, formatos, observadas in sorted(seleccionadas[k], key=lambda x:x[0]):
            celdas=[]
            for titulo, valor, formato in zip(columnas,valores,formatos):
                c=WriteOnlyCell(hoja,value=valor)
                if isinstance(valor,str):c.data_type='s'
                c.number_format=formato or "General";c.font=Font(name='Arial',size=10)
                if titulo in observadas:c.fill=PatternFill('solid',fgColor='FFF4B183')
                celdas.append(c)
            hoja.append(celdas);cantidad+=1
    hoja.auto_filter.ref=f'A1:{openpyxl.utils.get_column_letter(len(columnas))}{cantidad+1}'
    excel=io.BytesIO();salida.save(excel)
    cierre=dominio.obtener_cierre(e['cierreId']) or {}
    texto=(f'Asunto: Solicitud de corrección de netos e impuestos de Mora en SGA — {cierre.get("periodo", "")}\n\n'
           'Hola, equipo de Sistemas:\n\n'
           f'En el control de cuentas corrientes de SGA del período {cierre.get("periodo", "")}, '
           f'con fecha de corte {cierre.get("corte", "")}, se detectaron diferencias de neto y/o impuestos en Mora.\n\n'
           f'Adjunto Diferencias_Mora.xlsx con {len(casos)} comprobante(s) y {cantidad} filas, '
           'incluyendo las facturas y todas sus imputaciones disponibles en los archivos de esta ejecución. '
           'Se conservan las columnas y los valores originales de SGA.\n\n'
           'Solicito revisar y corregir los datos faltantes o erróneos resaltados en anaranjado, '
           'verificar la distribución de neto, IVA e IIBB y su consistencia con el importe y con la factura de referencia. '
           'En los casos de diferencias de saldo, se resaltan los componentes involucrados para revisar el conjunto de movimientos.\n\n'
           'Por favor, confirmar la corrección realizada o informar los casos que requieran mayor análisis, '
           'para volver a ejecutar el control y validar los resultados.\n\nGracias.\n')
    resultado=io.BytesIO()
    with zipfile.ZipFile(resultado,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('Diferencias_Mora.xlsx',excel.getvalue())
        z.writestr('Pedido_de_correccion.txt',texto.encode('utf-8-sig'))
    return resultado.getvalue()
