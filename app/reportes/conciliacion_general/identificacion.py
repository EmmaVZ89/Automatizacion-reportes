"""Completa sólo datos descriptivos inequívocos; nunca cambia claves, saldos ni originales."""
import sqlite3
import hashlib
import json
from contextlib import closing
from pathlib import Path

NOTA = 'Identificación completada desde otros movimientos SGA del mismo cliente y fondo.'


def identidades(filas, traza=None):
    candidatos = {}
    fondos = set()
    def agregar(clave, cuit, razon):
        sets = candidatos.setdefault(clave, (set(), set()))
        for valores, valor in zip(sets, (cuit, razon)):
            valor = str(valor or '').strip()
            if valor and len(valores) < 2: valores.add(valor)
    for fila in filas:
        fondo = fila.get('Fondo', '')
        fondos.add(fondo)
        agregar((fondo, fila['Cliente']), fila.get('CUIT'), fila.get('Razon social'))
    if traza and Path(traza).exists() and len(fondos) == 1:
        # La trazabilidad ya está filtrada al fondo de esta corrida; incluye todas
        # las líneas SGA, incluso identidades contradictorias de un mismo comprobante.
        fondo = next(iter(fondos))
        with closing(sqlite3.connect(Path(traza).as_uri() + '?mode=ro', uri=True)) as con:
            for cliente, cuit, razon in con.execute("SELECT cliente,cuit,razon FROM filas WHERE sistema='SGA'"):
                agregar((fondo, cliente), cuit, razon)
    return {clave: (next(iter(c)), next(iter(r))) for clave, (c, r) in candidatos.items() if len(c) == len(r) == 1}


def completar(fila, mapa):
    identidad = mapa.get((fila.get('Fondo', ''), fila.get('Cliente')))
    if not identidad: return fila
    cuit, razon = identidad
    if (fila.get('CUIT') and fila['CUIT'] != cuit) or (fila.get('Razon social') and fila['Razon social'] != razon): return fila
    if fila.get('CUIT') and fila.get('Razon social'): return fila
    fila = dict(fila)
    fila['CUIT'] = fila.get('CUIT') or cuit
    fila['Razon social'] = fila.get('Razon social') or razon
    if 'Observaciones' in fila:
        fila['Observaciones'] = ' '.join(x for x in (fila['Observaciones'], NOTA) if x)
    return fila


def completar_guardado(ruta, traza):
    """Enriquece resultados históricos una sola vez en transacción; conserva revisión y claves."""
    ruta = Path(ruta)
    if not ruta.exists(): return
    with closing(sqlite3.connect(ruta, timeout=30)) as con, con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='_identificacion_cliente'").fetchone(): return
        cols = [n for n, in con.execute("SELECT nombre FROM _columnas WHERE tabla='general' ORDER BY posicion")]
        if not {'Cliente','CUIT','Razon social'}.issubset(cols): return
        def filas():
            for row in con.execute('SELECT ' + ','.join('c'+str(i) for i in range(len(cols))) + ' FROM t_general'):
                yield dict(zip(cols, row))
        mapa = identidades(filas(), traza)
        editables = [cols.index(n) for n in ('CUIT','Razon social','Observaciones') if n in cols]
        cambios = []
        firmas = []
        for row in con.execute('SELECT _fila, '+','.join('c'+str(i) for i in range(len(cols)))+' FROM t_general'):
            original = dict(zip(cols,row[1:]))
            nuevo = completar(original,mapa)
            if nuevo != original:
                cambios.append(tuple(nuevo[cols[i]] for i in editables)+(row[0],))
                firma = hashlib.sha256(json.dumps(original,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
                firmas.append((row[0],firma))
        con.executemany('UPDATE t_general SET '+','.join('c'+str(i)+'=?' for i in editables)+' WHERE _fila=?',cambios)
        con.execute('CREATE TABLE _identificacion_firmas(fila INTEGER PRIMARY KEY,firma TEXT)')
        con.executemany('INSERT INTO _identificacion_firmas VALUES(?,?)',firmas)
        con.execute('CREATE TABLE _identificacion_cliente(version INTEGER)')
        con.execute('INSERT INTO _identificacion_cliente VALUES(1)')
