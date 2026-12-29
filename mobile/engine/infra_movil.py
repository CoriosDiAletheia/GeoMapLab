"""Infraestructura de México en el teléfono. La base de escritorio pesa 1.4 GB; aquí viene en un paquete comprimido por zonas (tools/infra.py)
y solo se abren las zonas que se miran, dentro de una base en memoria con las mismas tablas."""
from __future__ import annotations
import json
import sqlite3
import struct
import zlib

import numpy as np
import shapely

import gml_js

from . import infra as I
from .idioma import i18n

MAX_CELDAS = 14                                                       # más que eso en una vista: solo lo más grande
MAX_FILAS = 260000
_db: sqlite3.Connection | None = None
_puestas: set[int] = set()
_filas = 0
_indice = None
_nombres_todos = None


def _trozo(a, n):
    try:
        return gml_js.paquete(a, a + n - 1).to_bytes()
    except Exception:                                                 # la APK ligera no trae el paquete
        raise RuntimeError(i18n('Esta edición ligera no incluye la base de infraestructura de México. Está en la edición completa.')) from None


def indice():
    global _indice
    if _indice is None:
        c = _trozo(0, 16)
        if c[:4] != b'GMLI':
            raise RuntimeError(i18n('La base de infraestructura de la app está dañada. Vuelve a instalarla.'))
        o, n = struct.unpack('<QI', c[4:16])
        _indice = json.loads(zlib.decompress(_trozo(o, n)))
        _indice['cajas'] = np.array([q['caja'] for q in _indice['celdas']], 'f8')
    return _indice


def abrir_geometria(b):
    """Geometrías guardadas en columnas: tipo, partes, anillos y coordenadas como diferencias en 1e-5 grados."""
    n, np_, na, nc = struct.unpack_from('<IIII', b)
    o = 16
    tipo = np.frombuffer(b, 'u1', n, o); o += n
    partes = np.frombuffer(b, '<u2', n, o); o += 2 * n
    anillos = np.frombuffer(b, '<u2', np_, o); o += 2 * np_
    puntos = np.frombuffer(b, '<u4', na, o); o += 4 * na
    xy = np.frombuffer(b, 'u1', nc * 8, o).reshape(4, 2, nc)          # bytes separados por peso: comprimen mucho mejor
    d = np.ascontiguousarray(xy.transpose(1, 2, 0)).view('<i4')[..., 0]
    co = np.cumsum(d, 1, dtype='i4').T / 1e5
    fin = lambda a: np.r_[0, np.cumsum(a, dtype=np.intp)].astype(np.intp)      # en el teléfono los índices son de 32 bits
    G, r = shapely.GeometryType, np.empty(n, object)
    p0, a0, c0 = fin(partes), fin(anillos), fin(puntos)
    for t in np.unique(tipo):
        i = np.flatnonzero(tipo == t)
        sel = lambda ini, k: np.concatenate([np.arange(ini[j], ini[j + 1]) for j in k]) if len(k) else np.array([], int)
        ip = sel(p0, i)
        ia = sel(a0, ip)
        ic = sel(c0, ia)
        of = {G.POINT: (), G.LINESTRING: (fin(puntos[ia]),), G.MULTILINESTRING: (fin(puntos[ia]), fin(partes[i])), G.POLYGON: (fin(puntos[ia]), fin(anillos[ip])), G.MULTIPOLYGON: (fin(puntos[ia]), fin(anillos[ip]), fin(partes[i]))}[G(int(t))]
        r[i] = shapely.from_ragged_array(G(int(t)), co[ic], of or None)
    return r


def _base():
    global _db, _filas
    if _db is None or _filas > MAX_FILAS:
        if _db is not None:
            _db.real_close()
        _db = sqlite3.connect(':memory:', factory=_Compartida)
        _db.executescript('''PRAGMA synchronous=OFF; PRAGMA journal_mode=OFF;
            CREATE TABLE objeto(id INTEGER PRIMARY KEY, osm TEXT, cat TEXT, tipo TEXT, nombre TEXT, operador TEXT, sustancia TEXT, detalle TEXT, fecha TEXT, calidad TEXT, poblacion INTEGER, largo_m REAL, area_m2 REAL, geom BLOB, busca TEXT);
            CREATE VIRTUAL TABLE caja USING rtree(id, x0, x1, y0, y1);''')
        _db.row_factory = sqlite3.Row
        _db.create_function('plano', 1, I.plano, deterministic=True)
        _puestas.clear()
        _filas = 0
    return _db


class _Compartida(sqlite3.Connection):
    def close(self):                                                  # infra.py cierra tras cada consulta; esta base se queda
        pass

    def real_close(self):
        super().close()


def _meter(c):
    global _filas
    q = indice()['celdas'][c]
    b = zlib.decompress(_trozo(q['o'], q['n']))
    n = struct.unpack_from('<I', b)[0]
    t = json.loads(b[4:4 + n])
    geo = abrir_geometria(b[4 + n:])
    voc, cajas = indice()['voc'], shapely.bounds(geo)
    crudo = shapely.to_wkb(geo)
    filas = []
    for i, (ide, osm, tp, nom, op, det, fe, ca, po, la, ar) in enumerate(zip(*t)):
        cat, tipo, sus = voc['tipos'][tp]
        oper = voc['operadores'][op] if isinstance(op, int) else op
        filas.append((ide, osm, cat, tipo, nom, oper, sus, det or '{}', fe, 'ABC'[ca], po, la, ar, crudo[i], I.plano(f'{nom} {oper} {tipo} {sus} {det or ""}')))
    db = _base()
    db.executemany('INSERT OR IGNORE INTO objeto VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', filas)
    db.executemany('INSERT OR IGNORE INTO caja VALUES(?,?,?,?,?)', [(f[0], c_[0], c_[2], c_[1], c_[3]) for f, c_ in zip(filas, cajas.tolist())])
    _filas += len(filas)
    _puestas.add(c)


def _tocan(caja, nivel):
    q = indice()
    k = q['cajas']
    return [int(i) for i in np.flatnonzero((k[:, 2] >= caja[0]) & (k[:, 0] <= caja[2]) & (k[:, 3] >= caja[1]) & (k[:, 1] <= caja[3])) if q['celdas'][i]['nivel'] in nivel]


def cargar(caja, todo=True):
    """Pone en la base lo que hay en esa caja. Nivel 0: lo más grande de todo el país; nivel 1: el resto, por zonas."""
    db = _base()
    for c in _tocan(caja, (0, 1) if todo else (0,)):
        if c not in _puestas:
            _meter(c)
    return db


def catalogo():
    return indice()['catalogo']


def _contiene(x):
    return 'instr(o.busca, ?)>0', x


_ver, _en_area = I.ver_mapa, I.en_area


def ver_mapa(f, caja, tolerancia, tope=5000):
    muchas = len(_tocan(caja, (1,))) > MAX_CELDAS
    cargar(caja, not muchas)
    r = _ver(f, caja, tolerancia, tope)
    r['recorte'] = r['recorte'] or muchas
    return r


def en_area(geom, f, distancias_m=(), tope=60000):
    lejos = max([0, *distancias_m])
    caja = I.perimetro(geom, lejos).bounds if lejos else geom.bounds
    if len(_tocan(caja, (1,))) > 60:
        raise RuntimeError(i18n('Hay más de {0} elementos en la zona. Usa filtros o un área menor.', f'{tope:,}'))
    cargar(caja)
    return _en_area(geom, f, distancias_m, tope)


def lugares(q, n=12):
    """Buscador sin conexión sobre un solo texto: rápido y sin tablas."""
    global _nombres_todos
    p = I.plano(q.strip())
    if len(p) < 2:
        return []
    if _nombres_todos is None:
        d = indice()['nombres']
        t = json.loads(zlib.decompress(_trozo(d['o'], d['n'])))
        texto = '\n' + '\n'.join(map(I.plano, t['nombre'])) + '\n'
        ini = np.flatnonzero(np.frombuffer(texto.encode('utf-32-le'), '<u4') == 10)
        _nombres_todos = texto, ini, t
    texto, ini, t = _nombres_todos
    c, vistos = [], set()
    for patron in (f'\n{p}\n', f'\n{p}', p):                          # igual, empieza igual, lo contiene
        k = 0
        while (k := texto.find(patron, k)) >= 0 and len(vistos) < 4000:
            i = int(np.searchsorted(ini, k + (patron[0] == '\n'), 'right')) - 1
            if i not in vistos:
                vistos.add(i)
                fin = int(ini[i + 1]) if i + 1 < len(ini) else len(texto)
                nombre = texto[int(ini[i]) + 1:fin]
                c.append((nombre != p, -t['prioridad'][i], -t['poblacion'][i], nombre.find(p), len(nombre), i))
            k += 1
    return [{'id': i, 'nombre': t['nombre'][i], 'tipo': indice()['voc']['tipos'][t['tipo'][i]][1], 'poblacion': t['poblacion'][i] or None, 'lat': t['lat'][i] / 1e5, 'lon': t['lon'][i] / 1e5} for *_, i in sorted(c)[:n]]


I.catalogo, I._contiene, I.conectar, I.ver_mapa, I.en_area, I.lugares = catalogo, _contiene, _base, ver_mapa, en_area, lugares
