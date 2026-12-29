"""Arma web/infra.bin para la app móvil a partir de la base de escritorio (datos/infraestructura.sqlite, que crea GeoMapLab 1.2.2).

    python mobile/tools/infra.py RUTA/infraestructura.sqlite mobile/build/infra.bin

Nivel 0: lo más grande de todo el país, para las vistas amplias. Nivel 1: todo lo demás, en cuadros que se parten donde hay mucho.
Coordenadas a 1e-5 grados (1 m), trazos simplificados a 8 m (2 m en ductos, electricidad y lo demás). OpenStreetMap, ODbL 1.0: el paquete se distribuye bajo esa misma licencia.
"""
import json
import sqlite3
import struct
import sys
import time
import zlib
from collections import Counter

import numpy as np
import shapely

G = shapely.GeometryType
MAX = 14000
PRECISION = 1e5


def geometria(geo):
    """Columnas: tipo, partes por figura, anillos por parte, puntos por anillo y coordenadas como diferencias, con los bytes separados por peso."""
    tipo = shapely.get_type_id(geo).astype('u1')
    partes = shapely.get_num_geometries(geo).astype('<u2')
    ps = shapely.get_parts(geo)
    poli = shapely.get_type_id(ps) == G.POLYGON
    anillos = np.ones(len(ps), '<u2')
    anillos[poli] = shapely.get_num_interior_rings(ps[poli]) + 1
    ini = np.r_[0, np.cumsum(anillos, dtype="i8")].astype("i8")
    puntos = np.zeros(ini[-1], '<u4')
    puntos[ini[:-1][~poli]] = shapely.get_num_coordinates(ps[~poli])
    if poli.any():
        rs, de = shapely.get_rings(ps[poli], return_index=True)
        n = np.bincount(de.astype(int))
        puntos[np.repeat(ini[:-1][poli], n) + np.concatenate([np.arange(k) for k in n]).astype("i8")] = shapely.get_num_coordinates(rs)
    q = np.round(shapely.get_coordinates(geo) * PRECISION).astype('i8')
    d = np.diff(q, axis=0, prepend=0).astype('<i4').T
    nc = d.shape[1]
    b = np.ascontiguousarray(d).view('u1').reshape(2, nc, 4).transpose(2, 0, 1).tobytes()
    return struct.pack('<IIII', len(geo), len(ps), len(puntos), nc) + tipo.tobytes() + partes.tobytes() + anillos.tobytes() + puntos.tobytes() + b


GRUESAS = {'transporte', 'hidrografia', 'uso', 'naturaleza', 'protegidas'}


def aligerar(geo, gruesa):
    """Quita los vértices que se apartan del trazo menos de unos 8 m en caminos, arroyos y uso de suelo, y 2 m en lo demás."""
    s = shapely.simplify(geo, np.where(gruesa, 8e-5, 2e-5), preserve_topology=True)
    return np.where(shapely.is_empty(s) | (shapely.get_type_id(s) != shapely.get_type_id(geo)), geo, s)


def main(base, sale):
    final, sale = sale, sale + '.tmp'
    t0 = time.time()
    db = sqlite3.connect(f'file:{base}?mode=ro', uri=True)
    meta = dict(db.execute('SELECT clave, valor FROM meta'))
    filas = db.execute('SELECT o.id, osm, cat, tipo, nombre, operador, sustancia, detalle, fecha, calidad, poblacion, largo_m, area_m2, x0, x1, y0, y1 FROM objeto o JOIN caja c ON c.id=o.id ORDER BY o.id').fetchall()
    n = len(filas)
    print(n, 'elementos', round(time.time() - t0), 's')
    caja = np.array([[f[13], f[15], f[14], f[16]] for f in filas], 'f8')
    tipos = [q for q, _ in Counter((f[2], f[3], f[6]) for f in filas).most_common()]
    it = {q: i for i, q in enumerate(tipos)}
    ops = [q for q, k in Counter(f[5] for f in filas).most_common() if k > 2]
    io = {q: i for i, q in enumerate(ops)}
    # ---- qué va en el nivel 0: hasta 1500 de cada tipo, los mayores, y siempre lo que mide más de medio grado
    peso = np.array([(f[12] or 0) / 1000 + (f[11] or 0) + (f[10] or 0) for f in filas])
    lado = np.maximum(caja[:, 2] - caja[:, 0], caja[:, 3] - caja[:, 1])
    ct = np.array([it[f[2], f[3], f[6]] for f in filas])
    arriba = lado > .4
    for t in range(len(tipos)):
        i = np.flatnonzero(ct == t)
        if tipos[t][0] in ('uso', 'educacion', 'gobierno') and len(i) > 5000:
            continue
        i = i[peso[i] > 0]
        arriba[i[np.argsort(-peso[i])[:350]]] = True
    print('nivel 0:', int(arriba.sum()))
    grupos = []

    def parte(i, o, s, e, m, hondo=0):
        if len(i) <= MAX or hondo > 9:
            if len(i):
                grupos.append((1, i))
            return
        cx, cy = (o + e) / 2, (s + m) / 2
        x, y = (caja[i, 0] + caja[i, 2]) / 2, (caja[i, 1] + caja[i, 3]) / 2
        for a, b, w in ((o, s, (x < cx) & (y < cy)), (cx, s, (x >= cx) & (y < cy)), (o, cy, (x < cx) & (y >= cy)), (cx, cy, (x >= cx) & (y >= cy))):
            parte(i[w], a, b, a + (e - o) / 2, b + (m - s) / 2, hondo + 1)
    parte(np.flatnonzero(~arriba), -119, 9, -75, 33)
    alto = np.flatnonzero(arriba)
    grupos = [(0, alto)] + grupos
    print(len(grupos), 'zonas', round(time.time() - t0), 's')
    ids = np.array([f[0] for f in filas])
    with open(sale, 'wb') as f:
        f.write(b'GMLI' + b'\0' * 12)
        celdas, geo_b, tab_b, peso_t = [], 0, 0, 0
        for nivel, i in grupos:
            fs = [filas[k] for k in i]
            mapa = {}
            for a in range(0, len(i), 900):
                k = ids[i[a:a + 900]].tolist()
                mapa.update(db.execute(f"SELECT id, geom FROM objeto WHERE id IN ({','.join('?' * len(k))})", k))
            geo = aligerar(shapely.from_wkb([mapa[q[0]] for q in fs]), np.array([q[2] in GRUESAS for q in fs]))
            orden = np.lexsort((np.round(caja[i, 0], 2), ct[i]))       # lo parecido junto: comprime mejor
            fs, geo, i = [fs[k] for k in orden], geo[orden], i[orden]
            t = [[q[0] for q in fs], [q[1] for q in fs], [it[q[2], q[3], q[6]] for q in fs], [q[4] or '' for q in fs], [io.get(q[5], q[5]) for q in fs], ['' if q[7] == '{}' else q[7] for q in fs], [q[8] for q in fs],
                 ['ABC'.index(q[9]) for q in fs], [q[10] for q in fs], [None if q[11] is None else round(q[11]) for q in fs], [None if q[12] is None else round(q[12]) for q in fs]]
            tj, gb = json.dumps(t, ensure_ascii=False, separators=(',', ':')).encode(), geometria(geo)
            z = zlib.compress(struct.pack('<I', len(tj)) + tj + gb, 9)
            peso_t += len(zlib.compress(tj, 6))
            c = caja[i]
            celdas.append({'o': f.tell(), 'n': len(z), 'nivel': nivel, 'caja': [float(np.floor(c[:, 0].min() * 1e5) / 1e5), float(np.floor(c[:, 1].min() * 1e5) / 1e5), float(np.ceil(c[:, 2].max() * 1e5) / 1e5), float(np.ceil(c[:, 3].max() * 1e5) / 1e5)]})
            f.write(z)
            geo_b, tab_b = geo_b + len(gb), tab_b + len(tj)
        # ---- buscador de lugares
        bus = {'localidades', 'naturaleza', 'hidrografia', 'aereo', 'mineria', 'petroleo', 'protegidas', 'industria', 'electricidad', 'agua', 'ductos', 'maritimo', 'patrimonio'}
        k = [j for j, q in enumerate(filas) if q[4] and q[2] in bus]
        nm = {'nombre': [filas[j][4].replace('\n', ' ') for j in k], 'tipo': ct[k].tolist(), 'poblacion': [filas[j][10] or 0 for j in k], 'prioridad': [int(filas[j][2] == 'localidades') for j in k],
              'lat': np.round((caja[k, 1] + caja[k, 3]) / 2 * 1e5).astype(int).tolist(), 'lon': np.round((caja[k, 0] + caja[k, 2]) / 2 * 1e5).astype(int).tolist()}
        z = zlib.compress(json.dumps(nm, ensure_ascii=False, separators=(',', ':')).encode(), 9)
        nombres = {'o': f.tell(), 'n': len(z)}
        f.write(z)
        sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'versions' / '1.2.2'))
        cat = json.loads(meta['catalogo'])
        import ast
        src = (__import__('pathlib').Path(__file__).resolve().parents[2] / 'versions/1.2.2/motor/infra.py').read_text(encoding='utf-8')
        categorias = next(ast.literal_eval(x.value) for x in ast.parse(src).body if isinstance(x, ast.Assign) and getattr(x.targets[0], 'id', '') == 'CATEGORIAS')
        catalogo = {'lista': True, 'corte': meta['corte'], 'creada': meta['creada'], 'total': int(meta['total']),
                    'sustancias': [list(x) for x in db.execute("SELECT sustancia, count(*) FROM objeto WHERE sustancia<>'' GROUP BY 1 ORDER BY 2 DESC")],
                    'operadores': [list(x) for x in db.execute("SELECT operador, count(*) c FROM objeto WHERE operador<>'' AND cat NOT IN ('gobierno','salud','educacion') GROUP BY 1 ORDER BY c DESC LIMIT 400")],
                    'categorias': [{'clave': q, 'nombre': a, 'color': b, 'tipos': cat.get(q, []), 'total': sum(w[1] for w in cat.get(q, []))} for q, (a, b) in categorias.items() if cat.get(q)]}
        z = zlib.compress(json.dumps({'celdas': celdas, 'nombres': nombres, 'voc': {'tipos': tipos, 'operadores': ops}, 'catalogo': catalogo}, ensure_ascii=False, separators=(',', ':')).encode(), 9)
        o = f.tell()
        f.write(z)
        fin = f.tell()
        f.seek(4)
        f.write(struct.pack('<QI', o, len(z)))
    __import__('os').replace(sale, final)
    print(f'{fin / 1e6:.1f} MB; geometría {geo_b / 1e6:.0f} MB y tablas {tab_b / 1e6:.0f} MB sin comprimir; tablas comprimidas {peso_t / 1e6:.0f} MB; nivel 0 {celdas[0]["n"] / 1e6:.1f} MB; nombres {nombres["n"] / 1e6:.1f} MB; {time.time() - t0:.0f} s')


if __name__ == '__main__':
    main(*sys.argv[1:3])
