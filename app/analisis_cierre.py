"""Etapas guardadas e inmutables del trabajo de cierre, con respaldo verificado."""
import copy
import json
import shutil
import sqlite3
import tempfile
import threading
import uuid
import zipfile
from contextlib import closing
from pathlib import Path
from .almacen import Almacen,escribir_json_atomico,leer_json

ETAPAS={'preanalisis':'Preanálisis','cierre':'Cierre','seguimiento':'Seguimiento'}

class AnalisisCierre:
    def __init__(self,dominio):
        self.dominio=dominio;self.dir=dominio.dir/'analisis_cierre';self.lock=threading.RLock()
        self.almacen=Almacen(dominio.dir/'analisis_cierre.json',ahora=dominio.ahora)

    def listar(self,cierre=None):
        with self.lock:
            return copy.deepcopy(sorted([a for a in self.almacen.entradas if not cierre or a['cierreId']==cierre],key=lambda a:(a['fecha'],a['numero']),reverse=True))

    def obtener(self,identificador):
        with self.lock:
            meta=next((copy.deepcopy(a) for a in self.almacen.entradas if a['id']==identificador),None)
        if meta is None:raise ValueError('No existe ese análisis guardado.')
        registro=leer_json(self.dir/(meta['id']+'.json'))
        if not isinstance(registro,dict):raise ValueError('No se pudo leer el análisis guardado. Conservá su respaldo y revisá la carpeta de datos.')
        return {**registro,**meta}

    def guardar(self,cierre,datos):
        if not isinstance(datos,dict):raise ValueError('Completá el nombre y la etapa del análisis.')
        nombre=datos.get('nombre','');nota=datos.get('nota','');etapa=datos.get('etapa','preanalisis')
        if not isinstance(nombre,str) or not nombre.strip() or len(nombre)>200:raise ValueError('Escribí un nombre para identificar este análisis, de hasta 200 caracteres.')
        if not isinstance(etapa,str) or etapa not in ETAPAS:raise ValueError('Elegí Preanálisis, Cierre o Seguimiento.')
        if not isinstance(nota,str) or len(nota)>4000:raise ValueError('El comentario del análisis puede tener hasta 4.000 caracteres.')
        respaldo=self.dominio.respaldos.crear(cierre,'Análisis: '+nombre.strip())
        casos=[c for c in self.dominio.casos.listar() if any(o.get('cierreId')==cierre for o in c.get('origenes',[]))]
        indice_casos=self.dominio.mesa.casos_por_id(cierre,casos)
        observaciones=[]
        with zipfile.ZipFile(self.dominio.respaldos.archivo(respaldo['id'])) as z,tempfile.TemporaryDirectory() as temporal:
            estado=json.loads(z.read('estado.json'))
            manuales={m['id']:m for m in estado['seguimiento']}
            ultimas={}
            for e in estado['ejecuciones']:
                if e['estado']=='ok':
                    clave=(e['reporte'],self.dominio.variante_de(e))
                    if clave not in ultimas or e['version']>ultimas[clave]['version']:ultimas[clave]=e
            from . import catalogo
            for e in ultimas.values():
                reporte=catalogo.obtener(e['reporte'])
                archivo='ejecuciones/'+e['id']+'/resultados.sqlite'
                if archivo not in z.namelist():continue
                ruta=Path(temporal)/'resultado.sqlite'
                with z.open(archivo) as entrada,ruta.open('wb') as salida:shutil.copyfileobj(entrada,salida)
                with closing(sqlite3.connect(ruta)) as con:
                    con.row_factory=sqlite3.Row
                    firmas=dict(con.execute('SELECT fila,firma FROM _identificacion_firmas')) if con.execute("SELECT 1 FROM sqlite_master WHERE name='_identificacion_firmas'").fetchone() else {}
                    for t in con.execute('SELECT tabla,titulo FROM _tablas').fetchall():
                        columnas=[r[0] for r in con.execute('SELECT nombre FROM _columnas WHERE tabla=? ORDER BY posicion',(t['tabla'],))]
                        for fila in con.execute('SELECT * FROM t_'+t['tabla']+" WHERE _obs<>'' OR _estado<>'pendiente'"):
                            valores={n:fila['c'+str(i)] for i,n in enumerate(columnas)}
                            primero=lambda nombres:next((str(valores[n]) for n in nombres if valores.get(n) not in ('',None)), '')
                            contexto=self.dominio.mesa._registro(e,{'columnas':columnas,'tabla':t['tabla'],'titulo':t['titulo']},fila)
                            contexto.update({'presente':True,'cambio':'guardada','firma':firmas.get(fila['_fila'],contexto['firma'])})
                            analisis=self.dominio.mesa._completar(contexto,indice_casos,manuales)
                            observaciones.append({'reporte':reporte['nombre'],'version':e['version'],'tabla':t['titulo'],'estadoAnalisis':analisis['estado'],
                                'comprobante':primero(['Comprobante','NumeroFactura','ID SGA','NumeroDeAporte','Concepto']),
                                'cliente':primero(['Cliente','CodigoEmpresa']),'cuit':primero(['CUIT','Cuit']),
                                'razonSocial':primero(['Razon social','RazonSocial','Empresa']),
                                'revision':fila['_estado'],'observacion':fila['_obs'],'fecha':fila['_fecha']})
                ruta.unlink()
        seguimiento=copy.deepcopy(estado['seguimiento'])
        if seguimiento:
            indice=self.dominio.mesa._indice(cierre)
            with closing(sqlite3.connect(indice)) as con:
                referencias={i:json.loads(p) for i,p in con.execute('SELECT id,payload FROM indice WHERE id IN (SELECT value FROM json_each(?))',(json.dumps([m['id'] for m in seguimiento]),))}
            for m in seguimiento:
                x=referencias.get(m['id'],{})
                m.update({'comprobante':x.get('comprobante',''),'cliente':x.get('cliente',''),'control':x.get('tituloControl','')})
        registro={'observaciones':observaciones,'seguimiento':seguimiento,'casos':casos,
                  'ejecuciones':list(ultimas.values())}
        meta={'id':uuid.uuid4().hex,'cierreId':cierre,'periodo':respaldo['periodo'],'fecha':respaldo['fecha'],
              'nombre':nombre.strip(),'etapa':etapa,'nota':nota.strip(),'respaldoId':respaldo['id'],
              'resumen':{'reportes':len(ultimas),'filasAnalizadas':len(observaciones),'casos':len(casos)}}
        with self.lock:
            meta['numero']=1+max((a['numero'] for a in self.almacen.entradas if a['cierreId']==cierre),default=0)
            self.dir.mkdir(parents=True,exist_ok=True)
            ruta=self.dir/(meta['id']+'.json');escribir_json_atomico(ruta,{**registro,**meta})
            previo=copy.deepcopy(self.almacen.datos)
            self.almacen.datos={**previo,'entradas':[*previo['entradas'],meta]}
            try:self.almacen.guardar()
            except Exception:
                self.almacen.datos=previo;ruta.unlink(missing_ok=True);raise
        return copy.deepcopy(meta)

    def exportar(self,identificador):
        from .reportes._comun.xlsx_escritura import escribir_libro
        a=self.obtener(identificador)
        etiquetas={'sin_analizar':'Sin analizar','en_analisis':'En análisis','enviado':'Enviado a Sistemas','esperando_respuesta':'Esperando respuesta','pendiente_validar':'Pendiente de validar','validado':'Validado','no_corresponde':'No corresponde','pendiente':'Pendiente de marcar','revisada':'Revisada','omitida':'Omitida'}
        texto=lambda k,v:etiquetas.get(v,v) if k in ('estadoAnalisis','revision','estado') else v
        hojas=[{'nombre':'Resumen','columnas':['Dato','Valor'],'filas':[['Análisis',a['nombre']],['Etapa',ETAPAS[a['etapa']]],['Período',a['periodo']],['Guardado',a['fecha']],['Comentario',a['nota']]]},
               {'nombre':'Observaciones','columnas':['Control','Versión','Tabla','Comprobante','Cliente','CUIT','Razón social','Estado del análisis','Revisión de fila','Mi observación'],
                'filas':[[texto(k,o[k]) for k in ('reporte','version','tabla','comprobante','cliente','cuit','razonSocial','estadoAnalisis','revision','observacion')] for o in a['observaciones']]},
               {'nombre':'Seguimiento','columnas':['Comprobante','Cliente','Control','Estado','Notas de seguimiento','Próxima acción','Responsable','Validación','Motivo'],
                'filas':[[texto(k,o.get(k,'')) for k in ('comprobante','cliente','control','estado','nota','proximaAccion','responsable','validacion','motivo')] for o in a['seguimiento']]},
               {'nombre':'Casos','columnas':['N.º de InvGate','Título','Estado al guardar','Mensaje','Respuesta','Observaciones'],
                'filas':[[texto(k,c.get(k,'')) for k in ('numero','titulo','estado','detalle','respuesta','observaciones')] for c in a['casos']]}]
        with tempfile.TemporaryDirectory() as temporal:
            ruta=Path(temporal)/'analisis.xlsx';escribir_libro(ruta,hojas)
            return ruta.read_bytes(),'Analisis de cierre - '+a['periodo']+' - '+str(a['numero'])+'.xlsx'
