"""Seguimiento del cierre sobre resultados existentes. No cambia saldos ni clasificaciones."""
import copy
import hashlib
import json
import sqlite3
import threading
from collections import Counter,defaultdict
from contextlib import closing
from datetime import datetime
from decimal import Decimal,InvalidOperation

from .almacen import Almacen,escribir_json_atomico,leer_json
from .reportes._comun.salidas import SEP_CLAVE,texto_de

ESTADOS=('sin_analizar','en_analisis','enviado','esperando_respuesta','pendiente_validar','validado','no_corresponde')
CONTROLES={'conciliacion_general','controles_sga','control_mora','control_cheques'}

def huella(objeto):
    return hashlib.sha256(json.dumps(objeto,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()

def identidad(cierre,reporte,variante,tabla,clave):
    return huella([cierre,reporte,variante or '',tabla,clave])

class MesaCierre:
    def __init__(self,dominio):
        self.dominio=dominio
        self.almacen=Almacen(dominio.dir/'seguimiento_cierre.json',ahora=dominio.ahora)
        self.lock=threading.RLock()
        self.cache_lock=threading.RLock()

    def _series(self,cierre):
        if not self.dominio.obtener_cierre(cierre):raise ValueError('No existe ese cierre.')
        series=defaultdict(list)
        for e in self.dominio.listar_ejecuciones(cierre):
            if e['estado']!='ok' or e['reporte'] not in CONTROLES:continue
            defs=self.dominio._salidas_de(e['id'],anteriores=True)
            for info in self._infos(e):
                d=defs.get(info['tabla'],{})
                if d.get('revisable') is False and not (e['reporte']=='control_mora' and info['tabla']=='resultado'):continue
                series[(e['reporte'],self.dominio.variante_de(e),info['tabla'])].append((e,info))
        for lista in series.values():lista.sort(key=lambda x:(x[0]['version'],x[0]['creado'],x[0]['id']),reverse=True)
        return series

    def _infos(self,e):
        tablas=self.dominio.tablas(e['id'])
        if not tablas.existe():return []
        with closing(tablas._con()) as con:
            salida=[]
            for t in con.execute('SELECT tabla,titulo,filas FROM _tablas ORDER BY orden').fetchall():
                columnas=tablas.columnas(t['tabla'],con)
                salida.append({'tabla':t['tabla'],'titulo':t['titulo'],'filas':t['filas'],'columnas':[c['nombre'] for c in columnas],'tipos':[c['tipo'] for c in columnas]})
            return salida

    def _registro(self,e,info,r):
        datos={c:r['c'+str(i)] for i,c in enumerate(info['columnas'])}
        variante=self.dominio.variante_de(e)
        return {'id':identidad(e['cierreId'],e['reporte'],variante,info['tabla'],r['_clave']),
                'cierreId':e['cierreId'],'reporte':e['reporte'],'variante':variante,'tabla':info['tabla'],
                'tituloControl':info.get('tituloControl',info['titulo']),
                'ejecucionId':e['id'],'versionEjecucion':e['version'],'fila':r['_fila'],'clave':r['_clave'],
                'cliente':str(datos.get('Cliente') or datos.get('CodigoEmpresa') or datos.get('Empresa') or ''),
                'comprobante':str(datos.get('Comprobante') or datos.get('NumeroFactura') or datos.get('ID SGA') or datos.get('NumeroDeAporte') or datos.get('Concepto') or ''),
                'datos':datos,'firma':huella(datos),'observacion':r['_obs'],'estadoRevision':r['_estado'],
                'marcas':json.loads(r['_marcas']) if r['_marcas'] else [],'alertas':[]}

    def _filas(self,e,info):
        info={**info,'tituloControl':self.dominio._salidas_de(e['id'],anteriores=True).get(info['tabla'],{}).get('titulo',info['titulo'])}
        t=self.dominio.tablas(e['id'])
        with closing(t._con()) as con:
            _,_,where,params,_,_,_=t._consulta(con,info['tabla'],requiere=True)
            firmas = {}
            if e['reporte']=='conciliacion_general' and info['tabla']=='general' and con.execute("SELECT 1 FROM sqlite_master WHERE name='_identificacion_firmas'").fetchone():
                firmas = dict(con.execute('SELECT fila,firma FROM _identificacion_firmas'))
            for r in con.execute('SELECT * FROM t_'+info['tabla']+where,params):
                x=self._registro(e,info,r)
                # Completar sólo el nombre no invalida el análisis del mismo saldo.
                x['firma'] = firmas.get(r['_fila'], x['firma'])
                if e['reporte']=='control_mora':
                    if not str(x['datos'].get('Concepto','')).casefold().startswith('diferencia'):continue
                    try:
                        valor=Decimal(str(x['datos'].get('Valor','')).replace(',','.'))
                        if not valor.is_finite() or valor==0:continue
                    except InvalidOperation:continue
                yield x

    def _indice(self,cierre):
        with self.cache_lock:
            series=self._series(cierre);sellos=[]
            for lista in series.values():
                for e,info in lista:
                    p=self.dominio.rutas(e['id'])['sqlite'];s=p.stat()
                    sellos.append([e['id'],info['tabla'],e['version'],s.st_mtime_ns,s.st_size])
            firma=huella(sorted(sellos));carpeta=self.dominio.dir/'mesa_cierre';nombre=huella(cierre)
            ruta=carpeta/(nombre+'.sqlite');meta=carpeta/(nombre+'.json')
            if ruta.is_file() and (leer_json(meta,{}) or {}).get('firma')==firma:return ruta
            carpeta.mkdir(parents=True,exist_ok=True);temporal=ruta.with_suffix('.tmp')
            temporal.unlink(missing_ok=True)
            with closing(sqlite3.connect(temporal)) as con:
                for tabla in ('actual','previa','historia'):
                    con.execute(f'CREATE TABLE {tabla}(id TEXT PRIMARY KEY,payload TEXT)')
                for lista in series.values():
                    for orden,(e,info) in enumerate(lista):
                        destino='actual' if orden==0 else 'historia'
                        for x in self._filas(e,info):
                            fila=(x['id'],json.dumps(x,ensure_ascii=False))
                            con.execute('INSERT OR IGNORE INTO '+destino+' VALUES(?,?)',fila)
                            if orden==1:con.execute('INSERT OR IGNORE INTO previa VALUES(?,?)',fila)
                con.execute('CREATE TABLE indice(id TEXT PRIMARY KEY,reporte TEXT,tabla TEXT,cliente TEXT,comprobante TEXT,variante TEXT,ejecucion TEXT,fila INTEGER,cambio TEXT,payload TEXT)')
                for identificador,payload,pasada,inmediata in con.execute('SELECT a.id,a.payload,h.payload,p.id FROM actual a LEFT JOIN historia h ON h.id=a.id LEFT JOIN previa p ON p.id=a.id'):
                    x=json.loads(payload);x['presente']=True
                    x['cambio']='persiste' if inmediata else 'reaparecida' if pasada else 'nueva'
                    x['versionAnterior']=json.loads(pasada)['versionEjecucion'] if pasada else None
                    self._insertar(con,x)
                for identificador,payload in con.execute('SELECT h.id,h.payload FROM historia h LEFT JOIN actual a ON a.id=h.id WHERE a.id IS NULL'):
                    x=json.loads(payload);x['presente']=False;x['cambio']='desaparecida';self._insertar(con,x)
                con.execute('CREATE INDEX ix_documento ON indice(reporte,tabla,variante,comprobante)')
                con.execute('CREATE INDEX ix_origen ON indice(ejecucion,tabla,fila)')
                for reporte,tabla,variante,doc in con.execute("SELECT reporte,tabla,variante,comprobante FROM indice WHERE cliente<>'' AND comprobante<>'' AND json_extract(payload,'$.presente')=1 GROUP BY reporte,tabla,variante,comprobante HAVING COUNT(DISTINCT cliente)>1").fetchall():
                    grupo=con.execute('SELECT id,payload FROM indice WHERE reporte=? AND tabla=? AND variante=? AND comprobante=? AND json_extract(payload,\'$.presente\')=1',(reporte,tabla,variante,doc)).fetchall()
                    clientes=sorted({json.loads(p)['cliente'] for _,p in grupo})
                    for i,p in grupo:
                        x=json.loads(p);x['alertas'].append({'tipo':'clientes_distintos','texto':'El comprobante aparece con distintos clientes: '+', '.join(clientes[:10])+'. Revisá la identificación antes de compensar importes.','clientes':clientes[:10]})
                        con.execute('UPDATE indice SET payload=? WHERE id=?',(json.dumps(x,ensure_ascii=False),i))
                con.commit()
            temporal.replace(ruta);escribir_json_atomico(meta,{'firma':firma})
            return ruta

    @staticmethod
    def _insertar(con,x):
        con.execute('INSERT OR REPLACE INTO indice VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (x['id'],x['reporte'],x['tabla'],x['cliente'],x['comprobante'],x['variante'] or '',x['ejecucionId'],x['fila'],x['cambio'],json.dumps(x,ensure_ascii=False)))

    def _id_origen(self,origen,fila):
        from . import catalogo
        e=self.dominio.obtener_ejecucion(origen.get('ejecucionId'))
        variante=origen.get('variante') or (self.dominio.variante_de(e) if e else None)
        if variante is None and origen['reporte']=='conciliacion_general':
            variante=fila['valores'].get('Fondo') or catalogo.obtener('conciliacion_general')['variantes']['opciones'][0]['valor']
        clave=fila.get('claveOriginal')
        if clave is None:
            reporte=catalogo.obtener(origen['reporte']);salida=next((s for s in reporte['salidas']+reporte.get('salidas_anteriores',[]) if s['tabla']==origen['tabla']),{})
            claves=[k for k in salida.get('clave',[]) if k in fila['valores']]
            if not claves:return None
            clave=SEP_CLAVE.join(texto_de(fila['valores'].get(k)) for k in claves)
        return identidad(origen['cierreId'],origen['reporte'],variante,origen['tabla'],clave)

    def casos_por_id(self,cierre,casos=None):
        salida=defaultdict(list)
        for caso in self.dominio.casos.listar() if casos is None else casos:
            for origen in caso.get('origenes',[]):
                if origen.get('cierreId')!=cierre or origen.get('reporte') not in CONTROLES:continue
                for fila in origen.get('filas',[]):
                    identificador=self._id_origen(origen,fila)
                    if identificador and not any(c['id']==caso['id'] for c in salida[identificador]):
                        try:dias=max(0,int((self.dominio.ahora()-datetime.fromisoformat(caso.get('fechaEnvio') or caso['creado']).timestamp())/86400))
                        except (ValueError,TypeError):dias=0
                        salida[identificador].append({k:caso.get(k,'') for k in ('id','titulo','numero','estado','actualizado')}|{'dias':dias})
        return salida

    def _completar(self,x,casos,manuales):
        x=copy.deepcopy(x);m=manuales.get(x['id'],{});x['casos']=casos.get(x['id'],[])
        x.update({k:m.get(k,'') for k in ('nota','proximaAccion','responsable','validacion','motivo')})
        x['version']=m.get('version',0)
        x['estado']='sin_analizar' if x['presente'] else 'pendiente_validar'
        if m:
            x['estado']=m['estado']
            if m.get('contexto')!=huella([x['firma'],x['presente']]):x['estado']='sin_analizar' if x['presente'] else 'pendiente_validar'
            elif x['estado']=='validado' and x['presente'] and m.get('ejecucionId')!=x['ejecucionId']:x['estado']='pendiente_validar'
        elif x['presente']:
            estados={c['estado'] for c in x['casos']}
            if 'pendiente_validar' in estados:x['estado']='pendiente_validar'
            elif 'en_analisis' in estados:x['estado']='en_analisis'
            elif 'enviado' in estados:x['estado']='esperando_respuesta'
        if x['presente'] and x['estado']=='sin_analizar' and (str(x.get('observacion','')).strip() or x.get('estadoRevision')=='revisada'):
            x['estado']='en_analisis'
        if 'IDENTIFICACION' in str(x['datos'].get('Resultado','')).upper():
            x['alertas'].append({'tipo':'identificacion','texto':'El control no pudo identificar de forma única este movimiento. Revisá el original.'})
        return x

    @staticmethod
    def _coincide(x,estado,buscar='',reporte='',cambio=''):
        if reporte and x['reporte']!=reporte:return False
        if cambio and x['cambio']!=cambio:return False
        if estado=='pendientes' and x['estado'] in ('validado','no_corresponde'):return False
        if estado not in ('','todos','pendientes') and x['estado']!=estado:return False
        return not buscar or buscar.casefold() in ' '.join([x['cliente'],x['comprobante'],x['tituloControl'],x['nota'],x.get('observacion',''),x['responsable'],*(c['numero'] for c in x['casos'])]).casefold()

    def listar(self,cierre,estado='pendientes',buscar='',reporte='',cambio='',desde=0,cantidad=100):
        ruta=self._indice(cierre);casos=self.casos_por_id(cierre)
        with self.lock:manuales={x['id']:copy.deepcopy(x) for x in self.almacen.entradas}
        resumen=Counter();filas=[];grupos={};total=0;desde=max(0,int(desde));cantidad=max(1,min(200,int(cantidad)))
        with closing(sqlite3.connect(ruta)) as con:
            for (payload,) in con.execute('SELECT payload FROM indice ORDER BY reporte,comprobante,cliente,id'):
                x=self._completar(json.loads(payload),casos,manuales);resumen[x['estado']]+=1
                if not self._coincide(x,estado,buscar,reporte,cambio):continue
                clave=(x['ejecucionId'],x['tabla'])
                if clave not in grupos:grupos[clave]={k:x[k] for k in ('ejecucionId','tabla','reporte','variante','versionEjecucion','tituloControl') }|{'cantidad':0,'historico':not x['presente']}
                grupos[clave]['cantidad']+=1
                if desde<=total<desde+cantidad:filas.append(x)
                total+=1
        return {'filas':filas,'grupos':list(grupos.values()),'total':total,'desde':desde,'cantidad':cantidad,'resumen':dict(resumen)}

    def filas_para_resultado(self,e,tabla,estado='pendientes',buscar='',cambio=''):
        if estado not in ('','todos','pendientes',*ESTADOS):raise ValueError('Elegí un estado válido del análisis.')
        ruta=self._indice(e['cierreId']);casos=self.casos_por_id(e['cierreId'])
        with self.lock:manuales={x['id']:copy.deepcopy(x) for x in self.almacen.entradas}
        salida=[]
        with closing(sqlite3.connect(ruta)) as con:
            for (payload,) in con.execute('SELECT payload FROM indice WHERE ejecucion=? AND tabla=? ORDER BY fila',(e['id'],tabla)):
                x=self._completar(json.loads(payload),casos,manuales)
                if self._coincide(x,estado,buscar,cambio=cambio):salida.append(x['fila'])
        return salida

    def detalle(self,cierre,identificador):
        ruta=self._indice(cierre)
        with closing(sqlite3.connect(ruta)) as con:r=con.execute('SELECT payload FROM indice WHERE id=?',(identificador,)).fetchone()
        if not r:raise ValueError('La diferencia ya no está disponible en este cierre. Actualizá la bandeja.')
        with self.lock:m={x['id']:copy.deepcopy(x) for x in self.almacen.entradas}
        return self._completar(json.loads(r[0]),self.casos_por_id(cierre),m)

    def editar(self,cierre,identificador,datos):
        x=self.detalle(cierre,identificador)
        with self.lock:
            anterior=next((m for m in self.almacen.entradas if m['id']==identificador),{})
            if type(datos.get('version')) is not int or datos['version']!=anterior.get('version',0):raise ValueError('El análisis cambió desde que lo abriste. Volvé a abrir la ficha antes de guardar.')
            estado=datos.get('estado',x['estado'])
            if estado not in ESTADOS:raise ValueError('Elegí un estado válido para el pendiente.')
            nuevo={**anterior,'id':identificador,'cierreId':cierre,'estado':estado,'version':anterior.get('version',0)+1,
                   'contexto':huella([x['firma'],x['presente']]),'ejecucionId':x['ejecucionId'],'actualizado':datetime.fromtimestamp(self.dominio.ahora()).isoformat(timespec='seconds')}
            for k,limite in [('nota',2000),('proximaAccion',1000),('responsable',200),('validacion',2000),('motivo',2000)]:
                v=datos.get(k,x.get(k,''))
                if not isinstance(v,str) or len(v)>limite:raise ValueError('El texto del análisis es demasiado largo.')
                nuevo[k]=v.strip()
            if estado=='validado' and not nuevo['validacion']:raise ValueError('Anotá cómo validaste la corrección antes de darla por resuelta.')
            if estado=='no_corresponde' and not nuevo['motivo']:raise ValueError('Anotá por qué no corresponde solicitar una corrección.')
            if estado in ('enviado','esperando_respuesta') and not any(c['numero'] for c in x['casos']):raise ValueError('Vinculá un caso con su número de ticket antes de marcar este pedido como enviado.')
            previo=copy.deepcopy(self.almacen.datos)
            nuevo['historial']=[*anterior.get('historial',[]),{k:nuevo[k] for k in ('actualizado','estado','nota','proximaAccion','validacion','motivo','responsable')}]
            self.almacen.datos={**previo,'entradas':[m for m in self.almacen.entradas if m['id']!=identificador]+[nuevo]}
            try:self.almacen.guardar()
            except Exception:self.almacen.datos=previo;raise
        return self.detalle(cierre,identificador)

    def contexto_filas(self,e,tabla,filas):
        t=self.dominio.tablas(e['id']);info=next((i for i in self._infos(e) if i['tabla']==tabla),None)
        if info is None:raise ValueError('No existe la tabla seleccionada.')
        indice=self._indice(e['cierreId']);casos=self.casos_por_id(e['cierreId'])
        with self.lock:manuales={x['id']:copy.deepcopy(x) for x in self.almacen.entradas}
        salida={}
        with closing(t._con()) as origen,closing(sqlite3.connect(indice)) as con:
            for numero in filas:
                r=origen.execute('SELECT * FROM t_'+tabla+' WHERE _fila=?',(numero,)).fetchone()
                if r is None:raise ValueError('No existe una de las filas seleccionadas.')
                x=self._registro(e,info,r);solicitada=copy.deepcopy(x);en_indice=con.execute('SELECT payload FROM indice WHERE id=?',(x['id'],)).fetchone()
                if en_indice:x=json.loads(en_indice[0])
                else:x.update({'presente':True,'cambio':'informativa'})
                x=self._completar(x,casos,manuales)
                x['solicitada']=solicitada;x['versionHistorica']=x['presente'] and x['ejecucionId']!=e['id']
                salida[str(numero)]=x
        return salida

    def casos_que_ya_existen(self,e,tabla,filas):
        if not filas:return []
        indices=self.casos_por_id(e['cierreId']);t=self.dominio.tablas(e['id']);encontrados={}
        with closing(t._con()) as con:
            for numero in filas:
                r=con.execute('SELECT _clave FROM t_'+tabla+' WHERE _fila=?',(numero,)).fetchone()
                if not r:continue
                clave=identidad(e['cierreId'],e['reporte'],self.dominio.variante_de(e),tabla,r[0])
                for c in indices.get(clave,[]):
                    if c['estado'] not in ('cerrado','no_corresponde'):encontrados[c['id']]=c
        return list(encontrados.values())
