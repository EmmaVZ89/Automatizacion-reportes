"""Copia de las líneas originales de SGA de los comprobantes seleccionados en un caso.

No usa las celdas del resultado ni el Excel editado: lee la entrada de la corrida.
Cada tramo conserva su orden, valores y estilos; la referencia registra las filas originales.
"""
import copy
import io
import json
from pathlib import Path

from .reportes.controles_sga.motor import ident, norm


def preparar(dominio, origenes):
    from .originales import preparar_otros, combinar, recuperar
    paquetes=[];pendientes=[]
    for origen in origenes:
        cache=recuperar(dominio,origen)
        if cache:paquetes.append(cache)
        else:pendientes.append(origen)
    paquetes.extend(p for p in (_preparar_sga(dominio,pendientes),preparar_otros(dominio,pendientes)) if p)
    return combinar(paquetes) if paquetes else None


def _preparar_sga(dominio, origenes):
    import openpyxl
    from openpyxl.cell import WriteOnlyCell

    pedidos = {}
    sin_identificar = False
    for origen in origenes:
        e = dominio.obtener_ejecucion(origen.get('ejecucionId'))
        if not e or e['reporte'] != 'controles_sga':
            continue
        for f in origen.get('filas', []):
            r = f['valores']
            if not all(k in r for k in ('FondoDeRiesgo', 'CodigoEmpresa')):
                sin_identificar = True
                continue
            fondo, empresa = norm(r['FondoDeRiesgo']), ident(r['CodigoEmpresa'])
            documento = norm(r.get('NumeroFactura') or r.get('ComprobanteControlado') or r.get('Comprobante'))
            aporte = ident(r.get('NumeroDeAporte'))
            if not fondo or not empresa or not (documento or aporte):
                sin_identificar = True
                continue  # nunca ampliar la selección a una empresa o a un fondo entero
            pedidos.setdefault(e['id'], set()).add((fondo, empresa, documento, aporte if not documento else ''))
    if not pedidos:
        return None
    if sin_identificar:
        raise ValueError('Una fila seleccionada no tiene los datos necesarios para identificar su factura en la cuenta corriente. Revisá la selección antes de guardar el extracto.')

    fuentes = {}
    for ejecucion, seleccion in pedidos.items():
        ruta = dominio.rutas(ejecucion)['entradas']
        if not ruta.is_file():
            raise ValueError('Falta la cuenta corriente original de esta versión. Volvé a cargar los archivos y ejecutar el control.')
        entradas = json.loads(ruta.read_text(encoding='utf-8-sig')).get('sga') or []
        if not entradas:
            raise ValueError('Esta versión no tiene la cuenta corriente original de SGA.')
        for entrada in entradas:
            archivo = Path(entrada['ruta'])
            if not archivo.is_file():
                raise ValueError('Ya no está la cuenta corriente original. Volvé a cargarla y ejecutar el control.')
            fuente = fuentes.setdefault(str(archivo), {'ruta': archivo, 'nombre': entrada.get('nombre') or archivo.name, 'seleccion': set(), 'ejecuciones': set()})
            fuente['seleccion'].update(seleccion)
            fuente['ejecuciones'].add(ejecucion)

    salida = openpyxl.Workbook(write_only=True)
    referencias = []
    halladas = set()
    try:
        for fuente in fuentes.values():
            from .indice_original import abrir
            cabeceras=[{'FondoDeRiesgo', 'CodigoEmpresa', 'NumeroFactura', 'Importe'}]
            with abrir(fuente['ruta'],'',cabeceras) as indice:
                claves = set()
                for _,fila in indice.filas(pedidos=fuente['seleccion']):
                    r=dict(zip(indice.nombres,[c.value for c in fila]))
                    fondo,empresa=norm(r.get('FondoDeRiesgo')),ident(r.get('CodigoEmpresa'))
                    factura=norm(r.get('NumeroFactura'));imputacion=norm(r.get('NumeroComprobanteImputacion'));aporte=ident(r.get('NumeroDeAporte'))
                    candidatos={(fondo,empresa,factura,'')} if factura else set()
                    if imputacion:candidatos.add((fondo,empresa,imputacion,''))
                    if aporte:candidatos.add((fondo,empresa,'',aporte))
                    coincidencias=candidatos & fuente['seleccion']
                    if coincidencias:
                        if not factura:raise ValueError('Un comprobante seleccionado no tiene factura identificada en el origen. Revisá esa línea antes de guardar el extracto.')
                        claves.add((fondo,empresa,factura))
                        halladas.update((ejecucion,pedido) for ejecucion in fuente['ejecuciones'] for pedido in coincidencias if pedido in pedidos[ejecucion])
                fuente['claves']=claves;fuente['hoja']=indice.hoja

        # Recuperar también las imputaciones que están en otros tramos de la ejecución.
        for numero,fuente in enumerate(fuentes.values(),1):
            claves=set().union(*(f['claves'] for f in fuentes.values() if f['seleccion'] & fuente['seleccion']))
            with abrir(fuente['ruta'],'',cabeceras) as indice:
                destino=None;numeros=[]
                for n,fila in indice.filas(claves=claves):
                    if destino is None:
                        destino=salida.create_sheet(f'Original {numero}')
                        _copiar_fila(destino,indice.cabecera,WriteOnlyCell)
                    _copiar_fila(destino,fila,WriteOnlyCell);numeros.append(n)
                if numeros:referencias.append({'archivo':fuente['nombre'],'hoja':indice.hoja,'filas':numeros,'hojaExtracto':destino.title})
        esperadas = {(ejecucion, pedido) for ejecucion, seleccion in pedidos.items() for pedido in seleccion}
        if halladas != esperadas or not referencias:
            raise ValueError('No se encontraron todos los comprobantes seleccionados en la cuenta corriente original. Volvé a ejecutar el control.')
        referencia = salida.create_sheet('Referencia del origen')
        referencia.append(['Hoja del extracto', 'Archivo original', 'Hoja original', 'Fila original'])
        for fuente in referencias:
            for numero in fuente['filas']:
                _copiar_valores(referencia, [fuente['hojaExtracto'], fuente['archivo'], fuente['hoja'], numero], WriteOnlyCell)
        contenido = io.BytesIO()
        salida.save(contenido)
        return {'nombre': 'Cuenta_corriente_original.xlsx', 'contenido': contenido.getvalue(), 'fuentes': referencias}
    finally:
        for hoja in salida:
            if not hoja.closed:
                hoja.close()
            if hoja._writer and Path(hoja._writer.out).exists():
                hoja._writer.cleanup()


def _copiar_fila(destino, fila, tipo_celda):
    copia = []
    for original in fila:
        c = tipo_celda(destino, value=original.value)
        if isinstance(original.value, str):
            c.data_type = 's'
        for atributo in ('font', 'fill', 'border', 'alignment', 'protection'):
            valor = getattr(original, atributo, None)
            if valor is not None:
                setattr(c, atributo, copy.copy(valor))
        c.number_format = original.number_format or 'General'
        copia.append(c)
    destino.append(copia)


def _copiar_valores(destino, valores, tipo_celda):
    celdas = []
    for valor in valores:
        c = tipo_celda(destino, value=valor)
        if isinstance(valor, str):
            c.data_type = 's'
        celdas.append(c)
    destino.append(celdas)
