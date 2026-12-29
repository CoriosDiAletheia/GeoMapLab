"""TanDEM-X, modelado desde cero (prisma hexagonal de unos 4.9 x 2.4 m, celdas sobre el cuerpo y antena de enlace en un brazo)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comun import *  # noqa: E402,F403

raiz = raiz_de('TanDEM-X')
L, Rh = 4.75, 1.16
ap = Rh * math.cos(math.pi / 6)
prisma('Cuerpo', poligono(6, Rh), L, ORO, raiz, semilla=6, paso=.042, bulto=.024, arruga=.018)


def cara(k):
    a = math.radians(30 + 60 * k)
    return Vector((0, math.cos(a), math.sin(a)))


# cara 0: arriba a la derecha, 1: cenit, 2: arriba a la izquierda, 3: abajo a la izquierda, 4: nadir, 5: abajo a la derecha
for k, xs in ((1, (-1.62, -.54, .54, 1.62)), (2, (-1.62, -.54, .54, 1.62))):      # paneles solares pegados al cuerpo
    n = cara(k)
    for i, x in enumerate(xs):
        p = bpy.data.objects.new(f'Solar {k}{i}', None)
        col.objects.link(p)
        p.parent, p.location = raiz, Vector((x * 1.085, 0, 0)) + n * (ap + .075)
        p.rotation_euler = (math.atan2(-n.y, n.z), 0, 0)
        caja(f'Solar {k}{i} núcleo', (0, 0, 0), (1.15, 1.13, .026), CARBONO, p, .003)
        cara_celdas(f'Solar {k}{i} celdas', p, (0, 0, 0), 1.14, 1.12, .0145, 2, i * 1.3)
        for s in (-1, 1):
            caja(f'Solar {k}{i} canto {s}', (0, s * .562, 0), (1.15, .014, .034), ALUMINIO, p, .002)
# costados: película plateada y negra, como en el original
n = cara(3)
for i, x in enumerate((-1.55, 0, 1.55)):
    placa(f'Radiador costado {i}', Vector((x, 0, 0)) + n * (ap + .040), 1.40, .92, n, (ESPEJO, RADIADOR, ESPEJO)[i], raiz)
n = cara(5)
for i, x in enumerate((-1.75, -.58, .58, 1.75)):
    placa(f'Radiador frío {i}', Vector((x, 0, 0)) + n * (ap + .040), .98, .88, n, (RADIADOR, ESPEJO, RADIADOR, RADIADOR)[i], raiz)
n = cara(0)
for i, x in enumerate((-1.3, 1.3)):
    placa(f'Tapa {i}', Vector((x, 0, 0)) + n * (ap + .040), 1.1, .70, n, RADIADOR, raiz)
for i, d in enumerate(((-.3, .75, .5), (.3, .75, .5))):
    rastreador(f'Rastreador {i}', Vector((-.18 + i * .36, 0, 0)) + n * (ap + .02), d, raiz, 1.1, NEGRO)
# --- SAR activo de banda X, hacia la Tierra: 12 tableros en fila
caja('SAR marco', (0, 0, -ap - .075), (4.74, .92, .09), ALUMINIO, raiz, .008)
for i in range(12):
    caja(f'SAR tablero {i}', ((i - 5.5) * .391, 0, -ap - .125), (.380, .86, .016), BLANCO, raiz, .003)
V, F = [], []
for i in range(12):
    for r in range(32):
        y, k = (r - 15.5) * .0262, len(V)
        for x0, x1 in ((-.175, -.01), (.01, .175)):
            k, c = len(V), (i - 5.5) * .391
            V += [(c + x0, y - .0035, 0), (c + x1, y - .0035, 0), (c + x1, y + .0035, 0), (c + x0, y + .0035, 0)]
            F.append((k, k + 3, k + 2, k + 1))
m = bpy.data.meshes.new('SAR ranuras')
m.from_pydata(V, [], F)
objeto('SAR ranuras', m, NEGRO, raiz).location = (0, 0, -ap - .1345)
# --- extremos: aro del lanzador atrás, tapa circular adelante
aro_y_propulsores(raiz, -L / 2 - .03, .58, .55, .62)
torno('Costura frontal', [(.70, 0), (.735, 0), (.735, .012), (.70, .012)], CINTA, raiz, 96, c=(L / 2 + .030, 0, 0), dir=(1, 0, 0))
for i, a in enumerate((.9, 2.6, 4.2, 5.6)):
    caja(f'Caja frontal {i}', (L / 2 + .06, .42 * math.cos(a), .42 * math.sin(a)), (.09, .16, .13), (ALUMINIO, NEGRO, ALUMINIO, CARBONO)[i], raiz)
torno('Sensor frontal', [(0, .10), (.06, .10), (.075, 0), (0, 0)], ALUMINIO, raiz, 32, c=(L / 2 + .03, .02, .05), dir=(1, 0, 0))
for i, z in enumerate((-1, 1)):
    torno(f'Antena enlace {i}', [(0, .16), (.03, .15), (.055, .02), (.07, 0), (0, 0)], BLANCO, raiz, 32, c=(L / 2 + .02, z * .72, .45), dir=(1, z * .5, .3))
# --- brazo con la antena de descarga en la punta, hacia abajo y al costado
b0, bd = Vector((.55, -.86, -.55)), Vector((-.52, -.66, -.55)).normalized()
b1 = b0 + bd * 3.3
torno('Brazo raíz', [(0, 0), (.10, 0), (.10, .16), (.06, .20), (0, .20)], TITANIO, raiz, 40, c=b0 - bd * .06, dir=bd)
barra('Brazo', b0, b1, .048, ORO, raiz, 24)
for i in range(1, 9):
    torno(f'Brazo anillo {i}', [(.049, 0), (.054, 0), (.054, .03), (.049, .03)], CINTA, raiz, 28, c=b0 + bd * (i * .37), dir=bd)
caja('Punta', b1, (.15, .15, .15), ALUMINIO, raiz)
plato('Antena de descarga', b1 + Vector((0, 0, -.08)), (0, 0, -1), .20, raiz, CARBONO)
plato('Antena de descarga 2', b1 + Vector((-.10, -.08, 0)), (-.6, -.8, 0), .12, raiz, CARBONO)
for i, x in enumerate((-.9, .9)):
    torno(f'GPS {i}', [(0, .08), (.085, .07), (.092, .035), (.13, .03), (.13, 0), (0, 0)], BLANCO, raiz, 40, c=Vector((x * 2.45, 0, 0)) + cara(0) * (ap + .03), dir=cara(0))

terminar('tandemx', raiz, [], {
    'frente': (240, (6.6, -7.4, 3.0), (-.1, -.5, -.25), 38),
    'cerca': (240, (5.8, 3.2, 1.6), (.5, 0, 0), 38),
    'abajo': (240, (5.6, -4.8, -4.6), (-.2, -.5, -.4), 36),
}, (((7.6, -8.0, 3.2), (-.1, -.6, -.2)), ((8.6, .8, 2.6), (.1, -.3, -.1)), ((4.6, 6.8, 2.0), (0, 0, 0))))
