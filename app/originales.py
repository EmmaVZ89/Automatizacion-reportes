"""Detalle original de los controles: lee las entradas, sin cambiar los motores."""
import io
import json
import hashlib
import threading
from pathlib import Path

from .extracto_caso import _copiar_fila, _copiar_valores
from .reportes.controles_sga.motor import ident, norm

TABLAS = {'controles_sga': {'netos_mora','netos_mes','netos_historico','datos_anio','datos_historico',
          'agrupador_anio','agrupador_historico','servicios_mes','servicios_noexigibles','servicios_historico','servicios_anio','abiertos'},
          'conciliacion_general': {'general'}, 'control_cheques': {'revisar','pedido_sistemas'},
          'control_mora': {'resultado','respaldo_sga','respaldo_erp'}}
_CANDADOS={}
_GUARDIA=threading.Lock()


def disponible(reporte, tabla):
    return tabla in TABLAS.get(reporte, set())


def recuperar(dominio,origen):
    filas=origen.get('filas',[])
    if not filas or any('numero' not in f for f in filas):return None
    e=dominio.obtener_ejecucion(origen.get('ejecucionId'))
    if not e:return None
    clave=hashlib.sha256(json.dumps([origen.get('tabla'),[f['numero'] for f in filas]]).encode()).hexdigest()
    try:ruta,meta=rutas_vista(dominio,e,clave)
    except ValueError:return None
    return {'nombre':meta['nombre'],'contenido':ruta.read_bytes(),'fuentes':meta['fuentes']}


def _texto(valor):
    if isinstance(valor,float) and valor.is_integer():return str(int(valor))
    return str(valor).strip() if valor is not None else ''


def _clave(r):
    return norm(r.get('FondoDeRiesgo')),ident(r.get('CodigoEmpresa')),norm(r.get('NumeroFactura'))


def _abrir_hoja(libro, grupo):
    candidatas=[]
    for hoja in libro:
        if grupo['hoja'] and hoja.title!=grupo['hoja']:continue
        for fila in hoja.iter_rows(max_row=20):
            nombres=[str(c.value).strip() if c.value is not None else '' for c in fila]
            if any(obligatorias <= set(nombres) for obligatorias in grupo['cabeceras']):
                candidatas.append((hoja,fila[0].row,nombres,fila));break
    if len(candidatas)!=1:
        raise ValueError('No se pudo identificar una única hoja original. Volvé a ejecutar el control con los archivos completos.')
    return candidatas[0]


def preparar_otros(dominio, origenes):
    import openpyxl
    from openpyxl.cell import WriteOnlyCell
    grupos={}
    def agregar(e,entrada,lado,hoja='',numeros=(),ids=None):
        ruta=Path(entrada['ruta'])
        if not ruta.is_file():raise ValueError('Ya no está un archivo original de esta versión. Volvé a cargarlo y ejecutar el control.')
        clave=(e['id'],lado,str(ruta),hoja)
        if clave not in grupos:
            if e['reporte']=='control_cheques':cabeceras=[{'IdCheque','Estado'}] if lado=='SGA' else [{'Id de Transacción','Estado'}]
            elif lado=='SGA':
                cabeceras=[{'FondoDeRiesgo','CodigoEmpresa','NumeroFactura','Importe'}]
                if e['reporte']=='control_mora':cabeceras.append({'GrupoConceptoFacturacion','FondoDeRiesgo','Importe'})
            elif e['reporte']=='control_mora':cabeceras=[{'MainAccount','BusinessUnit','Saldo de cierre'}]
            else:cabeceras=[{'Cuenta de cliente','Saldo2'}, {'Id de Transacción','Estado'}]
            grupos[clave]={'ejecucion':e['id'],'ruta':ruta,'archivo':entrada.get('nombre') or ruta.name,'sistema':lado,
                           'hoja':hoja,'numeros':set(),'ids':set(),'cabeceras':cabeceras,'cheques':e['reporte']=='control_cheques'}
        grupos[clave]['numeros'].update(int(n) for n in numeros)
        grupos[clave]['ids'].update(ids or [])

    for origen in origenes:
        e=dominio.obtener_ejecucion(origen.get('ejecucionId'))
        if not e or e['reporte'] not in ('conciliacion_general','control_cheques','control_mora'):continue
        filas=[f['valores'] for f in origen.get('filas',[])]
        if not filas:continue
        if e['reporte']=='conciliacion_general' and not all(k in filas[0] for k in ('Tipo','Cliente','Comprobante')):continue
        if e['reporte']=='control_cheques' and 'ID SGA' not in filas[0]:continue
        if e['reporte']=='control_mora' and not ('ArchivoOrigen' in filas[0] or 'Concepto' in filas[0]):continue
        ruta=dominio.rutas(e['id'])['entradas']
        if not ruta.is_file():raise ValueError('Esta versión no tiene el detalle original. Volvé a ejecutar el control.')
        entradas=json.loads(ruta.read_text(encoding='utf-8-sig'))
        def buscar(lado,nombre):
            coincidencias=[a for a in entradas.get(lado.lower(),[]) if nombre in (a.get('nombre'),Path(a['ruta']).name)]
            if len(coincidencias)!=1:raise ValueError('No se pudo vincular una fila con su archivo original. Volvé a ejecutar el control.')
            return coincidencias[0]
        if e['reporte']=='conciliacion_general':
            from .reportes.conciliacion_general import origen as traza
            contexto={'salidas':dominio.rutas(e['id'])['salidas']}
            for fila in filas:
                try:referencias=traza.filas_de(contexto,fila)
                except FileNotFoundError:raise ValueError('Esta versión no tiene el detalle original. Volvé a ejecutar la conciliación.') from None
                if not referencias:raise ValueError('Una fila seleccionada no tiene referencia al origen. Volvé a ejecutar la conciliación.')
                for lado,archivo,hoja,numeros in referencias:agregar(e,buscar(lado,archivo),lado,hoja,numeros)
            # Las imputaciones pueden estar en otro tramo, aunque no formen la fila conciliada.
            if any(g['ejecucion']==e['id'] and g['sistema']=='SGA' for g in grupos.values()):
                for entrada in entradas.get('sga',[]):
                    existentes=[g for g in grupos.values() if g['ejecucion']==e['id'] and g['sistema']=='SGA' and g['ruta']==Path(entrada['ruta'])]
                    if not existentes:agregar(e,entrada,'SGA')
        elif e['reporte']=='control_cheques':
            for lado,columna in [('SGA','ID SGA'),('ERP','ID ERP')]:
                ids={_texto(f.get(columna)) for f in filas if _texto(f.get(columna))}
                for entrada in entradas.get(lado.lower(),[]):
                    if ids:agregar(e,entrada,lado,ids=ids)
        else:
            tabla=origen.get('tabla','')
            bloques=[(tabla,filas)]
            if tabla=='resultado':
                tablas=dominio.tablas(e['id'])
                bloques=[]
                for nombre in ('respaldo_sga','respaldo_erp'):
                    info=next((t for t in tablas.listar() if t['tabla']==nombre),None)
                    if info:
                        bloques.append((nombre,[dict(zip(info['columnas'],f['valores'])) for f in tablas.filas_completas(nombre,True)]))
            for nombre,registros in bloques:
                lado='SGA' if nombre=='respaldo_sga' else 'ERP'
                for f in registros:
                    agregar(e,buscar(lado,f['ArchivoOrigen']),lado,f['HojaOrigen'],[int(f['FilaOrigen'])])
            if any(g['ejecucion']==e['id'] and g['sistema']=='SGA' for g in grupos.values()):
                for entrada in entradas.get('sga',[]):
                    if not any(g['ejecucion']==e['id'] and g['sistema']=='SGA' and g['ruta']==Path(entrada['ruta']) for g in grupos.values()):agregar(e,entrada,'SGA')
    if not grupos:return None

    claves={}
    for g in grupos.values():
        if g['sistema']!='SGA' or g['cheques'] or not g['numeros']:continue
        from .indice_original import abrir
        with abrir(g['ruta'],g['hoja'],g['cabeceras']) as indice:
            encontradas=set()
            for n,fila in indice.filas(numeros=g['numeros']):
                encontradas.add(n);k=_clave(dict(zip(indice.nombres,[c.value for c in fila])))
                if all(k):claves.setdefault(g['ejecucion'],set()).add(k)
            if encontradas!=g['numeros']:raise ValueError('No se encontraron todas las líneas originales. Volvé a ejecutar el control.')
    salida=openpyxl.Workbook(write_only=True);fuentes=[]
    try:
        for g in grupos.values():
            from .indice_original import abrir
            with abrir(g['ruta'],g['hoja'],g['cabeceras']) as indice:
                nombres,cabecera=indice.nombres,indice.cabecera
                destino=None;numeros=[];ids_encontrados=set()
                for n,fila in indice.filas(numeros=g['numeros'],claves=claves.get(g['ejecucion'],set()) if g['sistema']=='SGA' and not g['cheques'] else (),ids=g['ids'] if g['cheques'] else (),lado=g['sistema']):
                    r=dict(zip(nombres,[c.value for c in fila]));coincide=n in g['numeros']
                    if g['cheques']:
                        valor=_texto(r.get('IdCheque' if g['sistema']=='SGA' else 'Id de Transacción'))
                        coincide=valor in g['ids']
                        if coincide:ids_encontrados.add(valor)
                    elif g['sistema']=='SGA':coincide|=_clave(r) in claves.get(g['ejecucion'],set())
                    if not coincide:continue
                    if destino is None:
                        destino=salida.create_sheet(f'{g["sistema"]} {len(fuentes)+1}')
                        _copiar_fila(destino,cabecera,WriteOnlyCell)
                    _copiar_fila(destino,fila,WriteOnlyCell);numeros.append(n)
                if g['numeros']-set(numeros):raise ValueError('No se encontraron todas las líneas originales. Volvé a ejecutar el control.')
                g['hallados']=ids_encontrados
                if numeros:fuentes.append({'archivo':g['archivo'],'hoja':indice.hoja,'filas':numeros,'sistema':g['sistema'],'hojaExtracto':destino.title})
        for g in grupos.values():
            if g['cheques']:
                hallados=set().union(*(x.get('hallados',set()) for x in grupos.values() if x['ejecucion']==g['ejecucion'] and x['sistema']==g['sistema']))
                if g['ids']-hallados:raise ValueError('No se encontraron todos los cheques seleccionados en el origen. Volvé a ejecutar el control.')
        if not fuentes:raise ValueError('La selección no tiene líneas originales disponibles.')
        referencia=salida.create_sheet('Referencia del origen');referencia.append(['Hoja del extracto','Sistema','Archivo original','Hoja original','Fila original'])
        for f in fuentes:
            for n in f['filas']:_copiar_valores(referencia,[f['hojaExtracto'],f['sistema'],f['archivo'],f['hoja'],n],WriteOnlyCell)
        buffer=io.BytesIO();salida.save(buffer)
        return {'nombre':'Datos_originales.xlsx','contenido':buffer.getvalue(),'fuentes':fuentes}
    finally:
        for hoja in salida:
            if not hoja.closed:hoja.close()
            if hoja._writer and Path(hoja._writer.out).exists():hoja._writer.cleanup()


def combinar(paquetes):
    if len(paquetes)==1:return paquetes[0]
    import openpyxl
    from openpyxl.cell import WriteOnlyCell
    salida=openpyxl.Workbook(write_only=True);fuentes=[]
    for paquete in paquetes:
        libro=openpyxl.load_workbook(io.BytesIO(paquete['contenido']),read_only=True,data_only=True)
        try:
            for fuente in paquete['fuentes']:
                hoja=salida.create_sheet(f'Original {len(fuentes)+1}')
                for fila in libro[fuente['hojaExtracto']]:_copiar_fila(hoja,fila,WriteOnlyCell)
                fuentes.append({**fuente,'hojaExtracto':hoja.title})
        finally:libro.close()
    referencia=salida.create_sheet('Referencia del origen');referencia.append(['Hoja del extracto','Sistema','Archivo original','Hoja original','Fila original'])
    for f in fuentes:
        for n in f['filas']:_copiar_valores(referencia,[f['hojaExtracto'],f.get('sistema','SGA'),f['archivo'],f['hoja'],n],WriteOnlyCell)
    buffer=io.BytesIO();salida.save(buffer)
    return {'nombre':'Datos_originales.xlsx','contenido':buffer.getvalue(),'fuentes':fuentes}


def preparar_vista(dominio,e,tabla,filas):
    if not disponible(e['reporte'],tabla):raise ValueError('Este resultado es un resumen sin comprobantes individuales. Abrí una tabla de detalle para ver su origen.')
    if not isinstance(filas,list) or not filas or len(filas)>500 or any(type(n) is not int or n<0 for n in filas):
        raise ValueError('Tildá entre 1 y 500 filas para ver los datos originales.')
    filas=list(dict.fromkeys(filas))
    origen=dominio.casos._origenes([{'ejecucionId':e['id'],'tabla':tabla,'filas':filas}])
    clave=hashlib.sha256(json.dumps([tabla,filas]).encode()).hexdigest()
    carpeta=dominio.rutas(e['id'])['carpeta']/'originales'
    ruta=carpeta/(clave+'.xlsx');meta=carpeta/(clave+'.json')
    with _GUARDIA:candado=_CANDADOS.setdefault(str(ruta),threading.Lock())
    with candado:
        if not ruta.is_file() or not meta.is_file():
            from .extracto_caso import preparar
            from .almacen import escribir_json_atomico
            preparado=preparar(dominio,origen)
            if not preparado:raise ValueError('Esta selección no tiene datos suficientes para vincularla con el archivo original. Volvé a ejecutar el control.')
            carpeta.mkdir(parents=True,exist_ok=True)
            temporal=ruta.with_suffix('.tmp');temporal.write_bytes(preparado['contenido']);temporal.replace(ruta)
            escribir_json_atomico(meta,{'nombre':preparado['nombre'],'fuentes':preparado['fuentes'],'tabla':tabla,'filas':filas})
    return clave


def rutas_vista(dominio,e,clave):
    import re
    if not re.fullmatch(r'[a-f0-9]{64}',clave):raise ValueError('No se encuentra el detalle original. Volvé a abrirlo desde el resultado.')
    carpeta=dominio.rutas(e['id'])['carpeta']/'originales'
    ruta=carpeta/(clave+'.xlsx');meta=carpeta/(clave+'.json')
    if not ruta.is_file() or not meta.is_file():raise ValueError('No se encuentra el detalle original. Volvé a abrirlo desde el resultado.')
    return ruta,json.loads(meta.read_text(encoding='utf-8'))


def vista(dominio,e,clave,bloque=0,desde=0):
    import openpyxl
    from datetime import date,datetime,time
    ruta,meta=rutas_vista(dominio,e,clave)
    if bloque<0 or bloque>=len(meta['fuentes']) or desde<0:raise ValueError('La página del detalle original no es válida.')
    fuentes=[{'archivo':f['archivo'],'hoja':f['hoja'],'sistema':f.get('sistema','SGA'),'total':len(f['filas'])} for f in meta['fuentes']]
    fuente=meta['fuentes'][bloque]
    if desde>=len(fuente['filas']) and desde!=0:raise ValueError('La página del detalle original no es válida.')
    with ruta.open('rb') as archivo:
        libro=openpyxl.load_workbook(archivo,read_only=True,data_only=True)
        try:
            hoja=libro[fuente['hojaExtracto']]
            columnas=[str(c.value) if c.value is not None else '' for c in next(hoja.iter_rows(max_row=1))]
            filas=[]
            for indice,fila in enumerate(hoja.iter_rows(min_row=desde+2,max_row=min(desde+101,len(fuente['filas'])+1),values_only=True),desde):
                filas.append({'filaOriginal':fuente['filas'][indice],
                              'valores':[v.isoformat() if isinstance(v,(date,datetime,time)) else v for v in fila]})
        finally:libro.close()
    return {'clave':clave,'nombre':meta['nombre'],'bloques':fuentes,'bloque':bloque,'desde':desde,'cantidad':100,'columnas':columnas,'filas':filas,'total':len(fuente['filas']),
            'aviso':'En un total de Mora se muestran las líneas de respaldo que forman el saldo.' if e['reporte']=='control_mora' and meta['tabla']=='resultado' else ''}
