"""Escribe la versión ligera de un satélite para la app: web/satelites/<nombre>.sat
    GML_EXPORTA=<carpeta web/satelites> blender -b --factory-startup -P sentinel2.py
Formato: 'GMS1', largo del JSON, JSON y después, por pieza, posiciones int16 (x, y, z, material), normales int8 (x, y, z, sombra) , uv int16 en milímetros e índices uint16."""
import json
import math
import struct
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

MATERIALES = ['Aislante dorado', 'Aislante plateado', 'Pintura negra', 'Radiador blanco', 'Reflector solar', 'Aluminio', 'Titanio', 'Fibra de carbono', 'Óptica', 'Cable', 'Cinta', 'Pintura blanca', 'Celdas solares', 'Aislante negro', 'Aislante gris']
RAYOS = []
for i in range(40):                                                   # direcciones repartidas en media esfera
    z = 1 - (i + .5) / 40
    r, a = math.sqrt(1 - z * z), i * 2.399963
    RAYOS.append(Vector((r * math.cos(a), r * math.sin(a), z)))


def exportar(nombre, raiz, alas, col, carpeta):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    grupos = [dict(piv=(0, 0, 0), base=raiz.matrix_world.inverted(), V={}, I=[], T=[], P=[]) for _ in range(1)]
    for a in alas:
        grupos.append(dict(piv=tuple(a.location), base=a.matrix_world.inverted(), V={}, I=[], T=[], P=[]))

    def grupo(o):
        while o:
            if o in alas:
                return grupos[1 + list(alas).index(o)]
            o = o.parent
        return grupos[0]

    for o in col.objects:
        if o.type not in ('MESH', 'CURVE'):
            continue
        g, ev = grupo(o), o.evaluated_get(dg)
        m = ev.to_mesh()
        if not m or not m.polygons:
            continue
        m.calc_loop_triangles()
        M = g['base'] @ o.matrix_world
        N = M.to_3x3().inverted().transposed()
        uv = m.uv_layers['UV'].data if 'UV' in m.uv_layers else None
        mats = [MATERIALES.index(x.name) for x in m.materials] or [5]
        cn = m.corner_normals
        for t in m.loop_triangles:
            ids = []
            for l in t.loops:
                p, n = M @ m.vertices[m.loops[l].vertex_index].co, (N @ Vector(cn[l].vector)).normalized()
                q = uv[l].uv if uv else (0, 0)
                k = (tuple(round(x * 1000) for x in p), tuple(round(x * 100) for x in n), mats[min(t.material_index, len(mats) - 1)], (round(q[0] * 1000), round(q[1] * 1000)))
                if k not in g['V']:
                    g['V'][k] = len(g['V'])
                    g['P'].append((p, n, k))
                ids.append(g['V'][k])
            if len(set(ids)) == 3:
                g['I'].append(ids)
        ev.to_mesh_clear()
    partes, datos = [], b''
    for g in grupos:
        arbol = BVHTree.FromPolygons([p for p, _, _ in g['P']], g['I'])
        b1, b2, b3 = bytearray(), bytearray(), bytearray()
        for p, n, k in g['P']:
            q, libre = n.to_track_quat('Z', 'Y'), 0.0
            for r in RAYOS:
                h = arbol.ray_cast(p + n * .006, q @ r, 1.6)
                libre += 1 if h[0] is None else min(1, h[3] / 1.6) ** .7
            b1 += struct.pack('<4h', *k[0], k[2])
            b2 += struct.pack('<3bB', *(max(-127, min(127, round(x * 127))) for x in n), round(255 * libre / len(RAYOS)))
            b3 += struct.pack('<2h', *k[3])
        idx = [i for t in g['I'] for i in t]
        assert len(g['P']) < 65536, (nombre, len(g['P']))
        b4 = struct.pack(f'<{len(idx)}H', *idx)
        b4 += b'\0' * (-len(b4) % 4)
        partes.append(dict(pivote=[round(x, 4) for x in g['piv']], vertices=len(g['P']), indices=len(idx)))
        datos += bytes(b1) + bytes(b2) + bytes(b3) + b4
    radio = max(math.dist((0, 0, 0), Vector(g['piv']) + p) for g in grupos for p, _, _ in g['P'])
    j = json.dumps(dict(nombre=nombre, radio=round(radio, 2), partes=partes)).encode()
    j += b' ' * (-(len(j) + 8) % 4)
    Path(carpeta).mkdir(parents=True, exist_ok=True)
    f = Path(carpeta) / f'{nombre}.sat'
    f.write_bytes(b'GMS1' + struct.pack('<I', len(j)) + j + datos)
    print('EXPORTADO', nombre, sum(p['indices'] for p in partes) // 3, 'triángulos', f.stat().st_size // 1024, 'KB radio', round(radio, 1))
