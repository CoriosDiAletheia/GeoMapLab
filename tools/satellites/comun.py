"""Piezas, materiales, ambiente y render comunes a los satélites de GeoMapLab. Lo usa cada <satélite>.py.
Ejes iguales a los del motor de la app: X adelante (vuelo), Y al costado, Z hacia el cenit; la cámara mira hacia -Z.

    blender -b --factory-startup -P landsat9.py -- [guardar.blend] [carpeta de vistas] [vista ...] [f<cuadro> ...]
"""
import math
import os
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector, noise

AQUI = Path(__file__).resolve().parent
args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
VISTAS = Path(args[1]) if len(args) > 1 else AQUI / 'vistas'
CUALES = args[2:]

EXPORTA = os.environ.get('GML_EXPORTA')                             # con esto, en vez de escena sale la versión ligera para la app (exportar.py)
bpy.ops.wm.read_factory_settings(use_empty=True)
escena = bpy.context.scene
col = bpy.data.collections.new('Satélite')
escena.collection.children.link(col)
ambiente = bpy.data.collections.new('Ambiente')
escena.collection.children.link(ambiente)


# ============================================================ materiales
def material(nombre, color, metal=0.0, rugoso=0.5, **extra):
    m = bpy.data.materials.new(nombre)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rugoso
    for k, v in extra.items():
        b.inputs[k.replace('_', ' ')].default_value = v
    return m


def nodo(m, tipo, **props):
    n = m.node_tree.nodes.new(tipo)
    for k, v in props.items():
        setattr(n, k, v)
    return n


def aislante(nombre, claro, oscuro, rugoso=0.27, metal=1.0, faceta=1.0):
    """Aislante térmico: lámina metálica arrugada, con facetas grandes, medianas y pliegues finos."""
    m = material(nombre, claro, metal, rugoso)
    t, b = m.node_tree, m.node_tree.nodes['Principled BSDF']
    pos = nodo(m, 'ShaderNodeTexCoord')
    deforma = nodo(m, 'ShaderNodeTexNoise')
    deforma.inputs['Scale'].default_value = 3.5
    deforma.inputs['Detail'].default_value = 1
    suma = nodo(m, 'ShaderNodeMixRGB', blend_type='ADD')
    suma.inputs['Fac'].default_value = 0.12
    t.links.new(pos.outputs['Object'], deforma.inputs['Vector'])
    t.links.new(pos.outputs['Object'], suma.inputs['Color1'])
    t.links.new(deforma.outputs['Color'], suma.inputs['Color2'])
    # cada celda es una faceta plana con su propia inclinación, como lámina que se arrugó y se volvió a estirar
    geo = nodo(m, 'ShaderNodeNewGeometry')
    actual = geo.outputs['Normal']
    for escala, fuerza in ((3.2, 0.26), (8.5, 0.24), (24.0, 0.13)):
        v = nodo(m, 'ShaderNodeTexVoronoi', feature='F1')
        v.inputs['Scale'].default_value = escala
        t.links.new(suma.outputs['Color'], v.inputs['Vector'])
        resta = nodo(m, 'ShaderNodeVectorMath', operation='SUBTRACT')
        resta.inputs[1].default_value = (0.5, 0.5, 0.5)
        t.links.new(v.outputs['Color'], resta.inputs[0])
        por = nodo(m, 'ShaderNodeVectorMath', operation='SCALE')
        por.inputs['Scale'].default_value = fuerza * faceta
        t.links.new(resta.outputs[0], por.inputs[0])
        mas = nodo(m, 'ShaderNodeVectorMath', operation='ADD')
        t.links.new(actual, mas.inputs[0])
        t.links.new(por.outputs[0], mas.inputs[1])
        actual = mas.outputs[0]
    norma = nodo(m, 'ShaderNodeVectorMath', operation='NORMALIZE')
    t.links.new(actual, norma.inputs[0])
    t.links.new(norma.outputs[0], b.inputs['Normal'])
    tono = nodo(m, 'ShaderNodeTexNoise')
    tono.inputs['Scale'].default_value = 2.2
    tono.inputs['Detail'].default_value = 6
    t.links.new(pos.outputs['Object'], tono.inputs['Vector'])
    rampa = nodo(m, 'ShaderNodeValToRGB')
    rampa.color_ramp.elements[0].position, rampa.color_ramp.elements[1].position = 0.35, 0.68
    rampa.color_ramp.elements[0].color, rampa.color_ramp.elements[1].color = (*oscuro, 1), (*claro, 1)
    t.links.new(tono.outputs['Fac'], rampa.inputs['Fac'])
    t.links.new(rampa.outputs['Color'], b.inputs['Base Color'])
    return m


def celdas():
    """Celdas solares: cada una con su tono, esquinas recortadas, dedos de plata y vidrio encima."""
    m = material('Celdas solares', (0.012, 0.022, 0.085), 0.35, 0.16, Coat_Weight=1.0, Coat_Roughness=0.03)
    t, b = m.node_tree, m.node_tree.nodes['Principled BSDF']
    uv = nodo(m, 'ShaderNodeUVMap', uv_map='UV')
    ladrillo = nodo(m, 'ShaderNodeTexBrick', offset=0.0, squash=1.0)
    for k, v in {'Scale': 1.0, 'Mortar Size': 0.0016, 'Mortar Smooth': 0.0, 'Brick Width': 0.082, 'Row Height': 0.042, 'Bias': 0.0}.items():
        ladrillo.inputs[k].default_value = v
    ladrillo.inputs['Color1'].default_value = (0.006, 0.012, 0.055, 1)
    ladrillo.inputs['Color2'].default_value = (0.018, 0.034, 0.125, 1)
    ladrillo.inputs['Mortar'].default_value = (0.42, 0.43, 0.45, 1)
    t.links.new(uv.outputs['UV'], ladrillo.inputs['Vector'])
    dedos = nodo(m, 'ShaderNodeTexWave', wave_type='BANDS', bands_direction='X')
    dedos.inputs['Scale'].default_value = 95
    t.links.new(uv.outputs['UV'], dedos.inputs['Vector'])
    fino = nodo(m, 'ShaderNodeMath', operation='GREATER_THAN')
    fino.inputs[1].default_value = 0.965
    t.links.new(dedos.outputs['Fac'], fino.inputs[0])
    peso = nodo(m, 'ShaderNodeMath', operation='MULTIPLY')
    peso.inputs[1].default_value = 0.22
    t.links.new(fino.outputs[0], peso.inputs[0])
    mezcla = nodo(m, 'ShaderNodeMixRGB')
    mezcla.inputs['Color2'].default_value = (0.5, 0.52, 0.56, 1)
    t.links.new(peso.outputs[0], mezcla.inputs['Fac'])
    t.links.new(ladrillo.outputs['Color'], mezcla.inputs['Color1'])
    t.links.new(mezcla.outputs['Color'], b.inputs['Base Color'])
    return m


ORO = aislante('Aislante dorado', (0.95, 0.60, 0.17), (0.86, 0.47, 0.10))
PLATA = aislante('Aislante plateado', (0.88, 0.87, 0.85), (0.80, 0.79, 0.77), 0.30, 0.62)
NEGRO = material('Pintura negra', (0.008, 0.008, 0.009), 0.0, 0.62)
RADIADOR = material('Radiador blanco', (0.80, 0.81, 0.80), 0.0, 0.32, Coat_Weight=0.5, Coat_Roughness=0.08)
ESPEJO = material('Reflector solar', (0.88, 0.89, 0.91), 1.0, 0.09)
ALUMINIO = material('Aluminio', (0.62, 0.63, 0.65), 1.0, 0.30)
TITANIO = material('Titanio', (0.36, 0.34, 0.32), 1.0, 0.36)
CARBONO = material('Fibra de carbono', (0.018, 0.019, 0.021), 0.0, 0.34, Coat_Weight=0.6, Coat_Roughness=0.12)
VIDRIO = material('Óptica', (0.015, 0.02, 0.045), 0.6, 0.03, Coat_Weight=1.0)
CABLE = material('Cable', (0.72, 0.33, 0.12), 0.1, 0.5)
CINTA = material('Cinta', (0.80, 0.46, 0.12), 1.0, 0.36)
BLANCO = material('Pintura blanca', (0.78, 0.78, 0.76), 0.0, 0.45)
CELDAS = celdas()


# ============================================================ piezas
def objeto(nombre, malla, mats, padre=None, suave=False):
    o = bpy.data.objects.new(nombre, malla)
    col.objects.link(o)
    for m in mats if isinstance(mats, (list, tuple)) else [mats]:
        malla.materials.append(m)
    if suave:
        for p in malla.polygons:
            p.use_smooth = True
    if padre:
        o.parent = padre
    return o


def bisel(o, ancho=0.006, pasos=2):
    if EXPORTA:
        if ancho < .008:
            return o
        pasos = 1
    b = o.modifiers.new('Bisel', 'BEVEL')
    b.width, b.segments, b.limit_method = ancho, pasos, 'ANGLE'
    return o


def caja(nombre, c, s, mat, padre=None, borde=0.006, giro=None):
    v = [(x * s[0] / 2, y * s[1] / 2, z * s[2] / 2) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    m = bpy.data.meshes.new(nombre)
    m.from_pydata(v, [], f)
    o = objeto(nombre, m, mat, padre)
    o.location = c
    if giro:
        o.rotation_euler = giro
    return bisel(o, borde) if borde else o


def torno(nombre, perfil, mat, padre=None, lados=48, eje='Z', c=(0, 0, 0), dir=None):
    """Pieza de revolución. perfil: lista de (radio, altura)."""
    if EXPORTA and lados > 8:
        grande = max(r for r, _ in perfil)
        lados = 28 if grande > .4 else 18 if grande > .12 else 12 if grande > .04 else 6
    v, f = [], []
    for r, h in perfil:
        for i in range(lados):
            a = 2 * math.pi * i / lados
            v.append((r * math.cos(a), r * math.sin(a), h))
    for j in range(len(perfil) - 1):
        for i in range(lados):
            k = (i + 1) % lados
            f.append((j * lados + i, j * lados + k, (j + 1) * lados + k, (j + 1) * lados + i))
    m = bpy.data.meshes.new(nombre)
    m.from_pydata(v, [], f)
    o = objeto(nombre, m, mat, padre, suave=True)
    d = Vector(dir) if dir else {'Z': Vector((0, 0, 1)), 'X': Vector((1, 0, 0)), 'Y': Vector((0, 1, 0))}[eje]
    o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    o.location = c
    e = o.modifiers.new('Filo', 'EDGE_SPLIT')
    e.split_angle = math.radians(35)
    return o


def barra(nombre, a, b, r, mat, padre=None, lados=16):
    a, b = Vector(a), Vector(b)
    L = (b - a).length
    return torno(nombre, [(0, 0), (r, 0), (r, L), (0, L)], mat, padre, lados, c=a, dir=b - a)


def cable(nombre, puntos, r, mat, padre=None):
    c = bpy.data.curves.new(nombre, 'CURVE')
    c.dimensions, c.bevel_depth, c.bevel_resolution, c.resolution_u = '3D', r, 0 if EXPORTA else 3, 3 if EXPORTA else 8
    s = c.splines.new('BEZIER')
    s.bezier_points.add(len(puntos) - 1)
    for p, q in zip(s.bezier_points, puntos):
        p.co = q
        p.handle_left_type = p.handle_right_type = 'AUTO'
    o = bpy.data.objects.new(nombre, c)
    col.objects.link(o)
    c.materials.append(mat)
    o.parent = padre
    return o


def manta(nombre, c, s, mat, padre=None, paso=0.028, bulto=0.022, arruga=0.016, semilla=0, cortes=()):
    """Caja envuelta en aislante: acolchada entre costuras y con pliegues de verdad en la malla.
    cortes: planos (normal, distancia) que achaflanan la caja."""
    if EXPORTA:
        paso *= 3.4
    m = bpy.data.meshes.new(nombre)
    V, F, idx = [], [], {}
    off = Vector((semilla * 7.3, semilla * 3.1, semilla * 5.7))
    h = Vector(s) / 2

    def punto(p, n):
        q = Vector(p)
        for nn, d in cortes:                                          # los chaflanes aplastan la esquina contra el plano
            nn = Vector(nn).normalized()
            sobra = q.dot(nn) - d
            if sobra > 0:
                q -= nn * sobra
        orilla = 1.0
        for k in range(3):
            if abs(n[k]) < 0.5:
                orilla *= 1 - abs(p[k] / h[k]) ** 10
        g = Vector((q.x * 1.5, q.y * 1.5, q.z * 0.8)) + off
        pliegue = 1 - abs(noise.noise(g + Vector((noise.noise(q * 2.3 + off), noise.noise(q * 2.1 - off), 0)) * 0.9)) * 2.4
        fino = 1 - abs(noise.noise(q * 5.5 - off)) * 2.2
        alto = bulto * orilla + arruga * (max(0, pliegue) ** 3 * 0.9 + max(0, fino) ** 3 * 0.10) * (0.25 + 0.75 * orilla)
        dirn = Vector([p[k] / h[k] if abs(p[k] / h[k]) > 0.985 else 0 for k in range(3)])
        return q + dirn.normalized() * alto if dirn.length else q

    def vert(p, n):
        k = tuple(round(x, 5) for x in p)
        if k not in idx:
            idx[k] = len(V)
            V.append(punto(p, n))
        return idx[k]

    for eje in range(3):
        u, w = (eje + 1) % 3, (eje + 2) % 3
        nu, nw = max(4, round(s[u] / paso)), max(4, round(s[w] / paso))
        for lado in (-1, 1):
            n = [0, 0, 0]
            n[eje] = lado
            cara = [[None] * (nw + 1) for _ in range(nu + 1)]
            for i in range(nu + 1):
                for j in range(nw + 1):
                    p = [0, 0, 0]
                    p[eje], p[u], p[w] = lado * h[eje], (2 * i / nu - 1) * h[u], (2 * j / nw - 1) * h[w]
                    cara[i][j] = vert(p, n)
            for i in range(nu):
                for j in range(nw):
                    q = (cara[i][j], cara[i + 1][j], cara[i + 1][j + 1], cara[i][j + 1])
                    F.append(q if lado > 0 else q[::-1])
    m.from_pydata(V, [], F)
    m.validate()
    o = objeto(nombre, m, mat, padre, suave=True)
    o.location = c
    return o


def placa(nombre, c, ancho, alto, normal, mat, padre=None, grueso=0.018, tornillos=0.12):
    """Placa atornillada sobre el aislante (radiadores y tapas)."""
    n = Vector(normal).normalized()
    rot = n.to_track_quat('Z', 'Y')
    o = caja(nombre, c, (ancho, alto, grueso), mat, padre, 0.003, rot.to_euler())
    if tornillos and not EXPORTA:
        V, F = [], []
        nx, ny = max(1, round(ancho / tornillos)), max(1, round(alto / tornillos))
        for i in range(nx + 1):
            for j in range(ny + 1):
                if 0 < i < nx and 0 < j < ny:
                    continue
                x, y = (i / nx - .5) * (ancho - .035), (j / ny - .5) * (alto - .035)
                b = len(V)
                V += [(x + .0055 * math.cos(a * math.pi / 4), y + .0055 * math.sin(a * math.pi / 4), grueso / 2 + z) for z in (0, .004) for a in range(8)]
                F += [(b + a, b + (a + 1) % 8, b + 8 + (a + 1) % 8, b + 8 + a) for a in range(8)] + [tuple(b + 8 + a for a in range(8))]
        m = bpy.data.meshes.new(nombre + ' tornillos')
        m.from_pydata(V, [], F)
        objeto(nombre + ' tornillos', m, TITANIO, o)
    return o

LAMINA_NEGRA = aislante('Aislante negro', (0.055, 0.056, 0.062), (0.030, 0.030, 0.035), 0.34)
GRIS = aislante('Aislante gris', (0.56, 0.56, 0.52), (0.50, 0.50, 0.46), 0.50, 0.18, 0.45)


def raiz_de(nombre):
    o = bpy.data.objects.new(nombre, None)
    o.empty_display_size = 0.5
    col.objects.link(o)
    return o


def prisma(nombre, perfil, largo, mat, padre=None, eje='X', c=(0, 0, 0), paso=0.05, bulto=0.02, arruga=0.012, semilla=0, tapas=(True, True), punta=1.0):
    """Prisma envuelto en aislante. perfil: puntos (a, b) en orden antihorario; punta: escala del extremo final."""
    if EXPORTA:
        paso *= 2.6
    n = len(perfil)
    off = Vector((semilla * 5.1, semilla * 2.7, semilla * 9.3))
    base = {'X': lambda a, b, h: Vector((h, a, b)), 'Z': lambda a, b, h: Vector((a, b, h))}[eje]
    cont, nor, cerca = [], [], []
    for i in range(n):                                                # contorno repartido, con su normal y su distancia a la costura
        p, q = Vector(perfil[i]), Vector(perfil[(i + 1) % n])
        L = (q - p).length
        k = max(3, round(L / paso))
        nn = Vector((q.y - p.y, p.x - q.x)).normalized()
        for j in range(k):
            t = j / k
            cont.append(p.lerp(q, t)); nor.append(nn); cerca.append(1 - abs(2 * t - 1) ** 10)
    m, filas = len(cont), max(3, round(largo / paso))
    V, F = [], []

    def alto(q, o):
        g = Vector((q.x * 1.5, q.y * 1.5, q.z * 0.9)) + off
        pl = 1 - abs(noise.noise(g + Vector((noise.noise(q * 2.3 + off), noise.noise(q * 2.1 - off), 0)) * 0.9)) * 2.4
        return bulto * o + arruga * max(0, pl) ** 3 * (0.25 + 0.75 * o)

    for f in range(filas + 1):
        t = f / filas
        e, o = 1 + (punta - 1) * t, 1 - abs(2 * t - 1) ** 14
        for i in range(m):
            q = base(cont[i].x * e, cont[i].y * e, (t - .5) * largo)
            V.append(q + base(nor[i].x, nor[i].y, 0) * alto(q, o * cerca[i]))
    for f in range(filas):
        for i in range(m):
            a, b = f * m + i, f * m + (i + 1) % m
            F.append((a, b, b + m, a + m))
    for lado, si in ((0, tapas[0]), (1, tapas[1])):
        if not si:
            continue
        ini, sg, e = (filas * m if lado else 0), (1 if lado else -1), (punta if lado else 1)
        previo, aros = list(range(ini, ini + m)), max(2, round(min(Vector(p).length for p in perfil) / paso / 1.4))
        for r in range(1, aros):
            esc_, nuevo = 1 - r / aros, []
            for i in range(m):
                q = base(cont[i].x * e * esc_, cont[i].y * e * esc_, sg * largo / 2)
                nuevo.append(len(V)); V.append(q + base(0, 0, sg) * alto(q, 1 - (1 - r / aros) ** 10))
            for i in range(m):
                q = (previo[i], previo[(i + 1) % m], nuevo[(i + 1) % m], nuevo[i])
                F.append(q if lado else q[::-1])
            previo = nuevo
        F.append(tuple(previo) if lado else tuple(previo[::-1]))
    me = bpy.data.meshes.new(nombre)
    me.from_pydata(V, [], F)
    o = objeto(nombre, me, mat, padre, suave=True)
    o.location = c
    return o


def poligono(lados, r, fase=0.0, ry=None):
    return [(r * math.cos(fase + 2 * math.pi * i / lados), (ry or r) * math.sin(fase + 2 * math.pi * i / lados)) for i in range(lados)]


def rastreador(nombre, c, d, padre, k=1.0, mat=None):
    d = Vector(d).normalized()
    e = lambda pts: [(a * k, b * k) for a, b in pts]
    torno(nombre, e([(0, 0), (0.062, 0), (0.062, 0.11), (0.052, 0.12), (0.052, 0.15), (0.088, 0.31), (0.084, 0.31), (0.048, 0.15), (0, 0.15)]), mat or NEGRO, padre, 40, c=c, dir=d)
    torno(nombre + ' lente', e([(0, 0.155), (0.044, 0.152)]), VIDRIO, padre, 32, c=c, dir=d)
    torno(nombre + ' aro', e([(0.064, 0.03), (0.072, 0.03), (0.072, 0.05), (0.064, 0.05)]), TITANIO, padre, 40, c=c, dir=d)


def plato(nombre, c, d, r, padre, mat=None):
    """Antena de plato con su alimentador."""
    pts = [(r * i / 10, 0.10 * r + 0.42 * r * (i / 10) ** 2) for i in range(11)]
    torno(nombre, pts + [(x, y - 0.012) for x, y in reversed(pts)], mat or BLANCO, padre, 64, c=c, dir=d)
    torno(nombre + ' alimentador', [(0, 0.1 * r), (0.10 * r, 0.1 * r), (0.05 * r, 0.45 * r), (0.11 * r, 0.58 * r), (0, 0.58 * r)], ALUMINIO, padre, 28, c=c, dir=d)


def aro_y_propulsores(padre, x, r, ancho, alto, dir=(-1, 0, 0)):
    torno('Aro del lanzador', [(r, 0), (r + .04, 0), (r + .04, .03), (r - .015, .05), (r - .015, .15), (r + .05, .17), (r + .05, .20), (r - .06, .20), (r - .06, 0)], ALUMINIO, padre, 96, c=(x, 0, 0), dir=dir)
    for y in (-1, 1):
        for z in (-1, 1):
            p = (x - 0.03, y * ancho, z * alto)
            caja(f'Soporte propulsor {y}{z}', p, (0.07, 0.15, 0.11), TITANIO, padre)
            torno(f'Propulsor {y}{z}', [(0.007, 0), (0.007, 0.025), (0.010, 0.035), (0.028, 0.10), (0.025, 0.10), (0.006, 0.03)], TITANIO, padre, 24, c=(p[0] - 0.035, p[1], p[2]), dir=(-1, y * .25, z * .25))


# ============================================================ paneles solares
def eje_de_ala(nombre, padre, c):
    a = bpy.data.objects.new(nombre, None)
    a.empty_display_size = 0.4
    col.objects.link(a)
    a.parent, a.location = padre, c
    return a


def cara_celdas(nombre, padre, c, ancho, largo, z, bandas=3, uv0=0.0, giro=None):
    """Celdas en bandas a lo ancho (X local), largo en Y local."""
    V, F, UVs, w = [], [], [], ancho / bandas
    for b in range(bandas):
        x, u = (b - (bandas - 1) / 2) * w, w - 0.022
        k = len(V)
        V += [(x - u / 2, -largo / 2 + .02, z), (x + u / 2, -largo / 2 + .02, z), (x + u / 2, largo / 2 - .02, z), (x - u / 2, largo / 2 - .02, z)]
        F.append((k, k + 1, k + 2, k + 3))
        U, W = math.floor(b * w / .082) * .082, math.floor(uv0 / .042) * .042
        UVs += [(U, W), (U + u, W), (U + u, W + largo - .04), (U, W + largo - .04)]
    m = bpy.data.meshes.new(nombre)
    m.from_pydata(V, [], F)
    uv = m.uv_layers.new(name='UV')
    for l, q in zip(uv.data, UVs):
        l.uv = q
    o = objeto(nombre, m, CELDAS, padre)
    o.location = c
    if giro:
        o.rotation_euler = giro
    return o


def panel(nombre, ala, cx, cy, ancho, largo, bandas=3, i=0):
    G = 0.026
    caja(f'{nombre} núcleo', (cx, cy, 0), (ancho, largo, G), CARBONO, ala, 0.003)
    cara_celdas(f'{nombre} celdas', ala, (cx, cy, 0), ancho, largo, G / 2 + .0015, bandas, i * 1.47)
    for s in (-1, 1):
        caja(f'{nombre} larguero {s}', (cx + s * (ancho / 2 - .012), cy, -.004), (.022, largo, G + .012), ALUMINIO, ala, .003)
        caja(f'{nombre} costilla {s}', (cx + s * ancho * .25, cy, -G / 2 - .012), (.05, largo * .96, .022), CARBONO, ala, .004)
    for b in range(1, bandas):
        x = cx - ancho / 2 + b * ancho / bandas
        cable(f'{nombre} cable {b}', [(x, cy + largo / 2 - .01, G / 2 + .004), (x + .003, cy, G / 2 + .004), (x, cy - largo / 2 + .01, G / 2 + .004)], .003, CABLE, ala)
    for x in (-.36, .36):
        torno(f'{nombre} seguro {x}', [(0, G / 2 + .010), (.022, G / 2 + .010), (.026, G / 2), (.026, -G / 2 - .02), (0, -G / 2 - .02)], TITANIO, ala, 24, c=(cx + x * ancho, cy + largo * .17, 0))


def yugo_y_paneles(raiz, ala, lado, ancho, largo, cuantos, nombre, y0=0.92, bandas=3):
    """Ala que sale hacia lado*Y: motor en el cuerpo, yugo en V y paneles en fila."""
    torno(f'{nombre} motor', [(0, .16), (.07, .16), (.07, .10), (.12, .09), (.12, 0), (0, 0)], ALUMINIO, raiz, 48, c=ala.location, dir=(0, lado, 0))
    torno(f'{nombre} cubo', [(0, 0), (.055, 0), (.055, .09), (0, .09)], TITANIO, ala, 40, c=(0, lado * .10, 0), dir=(0, lado, 0))
    w = ancho * .374
    for s in (-1, 1):
        barra(f'{nombre} yugo {s}', (0, lado * .14, 0), (s * w, lado * (y0 - .02), 0), .019, CARBONO, ala)
    barra(f'{nombre} travesaño', (-w - .02, lado * (y0 - .03), 0), (w + .02, lado * (y0 - .03), 0), .017, CARBONO, ala)
    barra(f'{nombre} refuerzo', (-w * .53, lado * y0 * .6, 0), (w * .53, lado * y0 * .6, 0), .012, CARBONO, ala)
    for i in range(cuantos):
        y = y0 + i * (largo + .035)
        panel(f'{nombre} {i}', ala, 0, lado * (y + largo / 2), ancho, largo, bandas, i)
        for x in (-.33, .33):
            barra(f'{nombre} bisagra {i} {x}', (x * ancho - .06, lado * (y - .017), 0), (x * ancho + .06, lado * (y - .017), 0), .017, TITANIO, ala)


def embudo(nombre, c, boca, base, alto, mat, dentro, padre):
    """Parasol rectangular: paredes delgadas, ancho hacia la Tierra."""
    V, F = [], []
    g = 0.012
    for (a, b), z, d in ((base, 0, 0), (boca, -alto, 0), (boca, -alto, g), (base, 0, g)):
        V += [(x * (a / 2 - d), y * (b / 2 - d), z) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for j in range(3):
        for i in range(4):
            F.append((j * 4 + i, (j + 1) * 4 + i, (j + 1) * 4 + (i + 1) % 4, j * 4 + (i + 1) % 4))
    m = bpy.data.meshes.new(nombre)
    m.from_pydata(V, [], F)
    o = objeto(nombre, m, [mat, dentro], padre)
    for i, p in enumerate(m.polygons):
        p.material_index = 1 if i >= 4 else 0
    o.location = c
    return o


def helice(nombre, c, dir, padre):
    """Antena de banda S: cono con cuatro hilos."""
    torno(nombre + ' base', [(0, 0.03), (0.06, 0.03), (0.06, 0), (0, 0)], ALUMINIO, padre, 32, c=c, dir=dir)
    torno(nombre, [(0.042, 0.03), (0.036, 0.22), (0.020, 0.25), (0, 0.255)], BLANCO, padre, 32, c=c, dir=dir)
    q = Vector(dir).to_track_quat('Z', 'Y')
    for k in range(4):
        pts = [Vector(c) + q @ Vector((0.043 * math.cos(k * math.pi / 2 + t * 0.5), 0.043 * math.sin(k * math.pi / 2 + t * 0.5), 0.035 + t * 0.022)) for t in range(9)]
        cable(f'{nombre} hilo {k}', pts, 0.0022, TITANIO, padre)


# ============================================================ ambiente: sol, Tierra de referencia y mundo negro
mundo = bpy.data.worlds.new('Espacio')
escena.world = mundo
mundo.use_nodes = True
mundo.node_tree.nodes['Background'].inputs['Color'].default_value = (0.020, 0.024, 0.032, 1)
# relleno tenue para las sombras, invisible para la cámara: el espacio se ve negro
wt = mundo.node_tree
via, negro, une = wt.nodes.new('ShaderNodeLightPath'), wt.nodes.new('ShaderNodeBackground'), wt.nodes.new('ShaderNodeMixShader')
negro.inputs['Color'].default_value = (0.0008, 0.001, 0.002, 1)
wt.links.new(via.outputs['Is Camera Ray'], une.inputs['Fac'])
wt.links.new(wt.nodes['Background'].outputs[0], une.inputs[1])
wt.links.new(negro.outputs[0], une.inputs[2])
wt.links.new(une.outputs[0], wt.nodes['World Output'].inputs['Surface'])
luz = bpy.data.lights.new('Sol', 'SUN')
luz.energy, luz.angle, luz.color = 4.6, math.radians(0.53), (1.0, 0.965, 0.91)
sol = bpy.data.objects.new('Sol', luz)
ambiente.objects.link(sol)
DIR_SOL = Vector((0.66, -0.50, 0.56)).normalized()
sol.rotation_euler = DIR_SOL.to_track_quat('Z', 'Y').to_euler()

# La Tierra de aquí solo sirve para que los metales tengan algo azul que reflejar; en la app se ve la de verdad.
R, ALT = 637.1, 78.6                                                  # escala 1:10000, basta para el horizonte
bpy.ops.mesh.primitive_uv_sphere_add(segments=256, ring_count=128, radius=R, location=(0, 0, -R - ALT))
tierra = bpy.context.object
tierra.name = 'Tierra de referencia'
for c in list(tierra.users_collection):
    c.objects.unlink(tierra)
ambiente.objects.link(tierra)
for p in tierra.data.polygons:
    p.use_smooth = True
mt = material('Tierra de referencia', (0.02, 0.07, 0.18), 0.0, 0.45)
t, b = mt.node_tree, mt.node_tree.nodes['Principled BSDF']
co = nodo(mt, 'ShaderNodeTexCoord')
nubes = nodo(mt, 'ShaderNodeTexNoise')
nubes.inputs['Scale'].default_value, nubes.inputs['Detail'].default_value, nubes.inputs['Roughness'].default_value, nubes.inputs['Distortion'].default_value = 0.035, 12, 0.62, 0.7
t.links.new(co.outputs['Object'], nubes.inputs['Vector'])
rampa = nodo(mt, 'ShaderNodeValToRGB')
rampa.color_ramp.elements[0].position, rampa.color_ramp.elements[1].position = 0.50, 0.68
rampa.color_ramp.elements[0].color, rampa.color_ramp.elements[1].color = (0.012, 0.050, 0.145, 1), (0.82, 0.85, 0.88, 1)
t.links.new(nubes.outputs['Fac'], rampa.inputs['Fac'])
borde = nodo(mt, 'ShaderNodeLayerWeight')
borde.inputs['Blend'].default_value = 0.22
aire = nodo(mt, 'ShaderNodeMixRGB')
aire.inputs['Color2'].default_value = (0.22, 0.45, 0.85, 1)
t.links.new(borde.outputs['Facing'], aire.inputs['Fac'])
t.links.new(rampa.outputs['Color'], aire.inputs['Color1'])
luzp = nodo(mt, 'ShaderNodeEmission')                                # brilla sola: así el satélite no le echa sombra a esta escala
t.links.new(aire.outputs['Color'], luzp.inputs['Color'])
t.links.new(luzp.outputs[0], mt.node_tree.nodes['Material Output'].inputs['Surface'])

tierra.data.materials.append(mt)


# ============================================================ animación, vistas y render
def terminar(archivo, raiz, alas, puntos, tomas):
    """tomas: tres (posición de cámara, punto de mira) para el recorrido de 12 s."""
    if EXPORTA:
        from exportar import exportar
        return exportar(archivo, raiz, alas, col, EXPORTA)
    escena.render.fps, escena.frame_start, escena.frame_end = 30, 1, 360
    ang = math.atan2(DIR_SOL.x, DIR_SOL.z)                            # el ala mira al sol girando sobre su eje Y
    for cuadro, giro, incl in ((1, -.10, .02), (120, .04, -.01), (240, 0, 0), (360, .03, .015)):
        raiz.rotation_euler = (incl, giro, giro * .5)
        raiz.keyframe_insert('rotation_euler', frame=cuadro)
        for a in alas:
            a.rotation_euler = (0, ang - giro + (.35 if cuadro == 1 else 0), 0)
            a.keyframe_insert('rotation_euler', frame=cuadro)
    camara = bpy.data.objects.new('Cámara', bpy.data.cameras.new('Cámara'))
    mira = bpy.data.objects.new('Mira', None)
    ambiente.objects.link(camara); ambiente.objects.link(mira)
    camara.data.lens, camara.data.clip_end = 40, 3000
    escena.camera = camara
    r = camara.constraints.new('TRACK_TO')
    r.target, r.track_axis, r.up_axis = mira, 'TRACK_NEGATIVE_Z', 'UP_Y'
    for cuadro, (p, m) in zip((1, 180, 360), tomas):
        camara.location, mira.location = p, m
        camara.keyframe_insert('location', frame=cuadro)
        mira.keyframe_insert('location', frame=cuadro)
    escena.render.engine, escena.cycles.device = 'CYCLES', 'CPU'
    escena.cycles.samples, escena.cycles.use_denoising, escena.cycles.max_bounces = 28, True, 5
    escena.render.threads_mode, escena.render.threads = 'FIXED', 2    # deja libre la computadora
    escena.render.resolution_x, escena.render.resolution_y = 896, 560
    escena.view_settings.view_transform = 'AgX'
    escena.view_settings.look = 'AgX - Medium High Contrast'
    bpy.context.view_layer.update()
    destino = Path(args[0]) if args else AQUI / f'{archivo}.blend'
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(destino))
    dg, tri = bpy.context.evaluated_depsgraph_get(), 0
    for o in col.objects:
        if o.type in ('MESH', 'CURVE'):
            tri += sum(len(p.vertices) - 2 for p in o.evaluated_get(dg).to_mesh().polygons)
    print('TRIANGULOS', archivo, tri)
    VISTAS.mkdir(parents=True, exist_ok=True)
    for v in [v for v in CUALES if v[1:].isdigit()]:                  # cuadros de la animación, en chico
        escena.frame_set(int(v[1:]))
        escena.render.resolution_percentage, escena.render.filepath = 60, str(VISTAS / f'{archivo}_cuadro_{v[1:]}.png')
        bpy.ops.render.render(write_still=True)
    escena.render.resolution_percentage = 100
    for v in [v for v in CUALES if v in puntos]:
        f, p, m, lente = puntos[v]
        escena.frame_set(f)
        for o in (camara, mira):
            o.animation_data_clear()
        camara.location, mira.location, camara.data.lens = p, m, lente
        escena.render.filepath = str(VISTAS / f'{archivo}_{v}.png')
        bpy.ops.render.render(write_still=True)
