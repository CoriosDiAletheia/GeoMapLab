"""WorldView-3, modelado desde cero (5.7 m de alto, 2.5 m de cuerpo, 7.1 m con las alas; telescopio de 1.1 m)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comun import *  # noqa: E402,F403

raiz = raiz_de('WorldView-3')
OCT = poligono(8, .86, math.pi / 8)
apT = .86 * math.cos(math.pi / 8)
# --- telescopio: tubo octogonal abierto hacia la Tierra
ZT, LT = -1.15, 3.0
prisma('Tubo', OCT, LT, GRIS, raiz, 'Z', (0, 0, ZT), semilla=7, paso=.045, bulto=.010, arruga=.009, tapas=(False, True))
boca = ZT - LT / 2
prisma('Tubo interior', [(x * .93, y * .93) for x, y in OCT][::-1], LT - .1, NEGRO, raiz, 'Z', (0, 0, ZT), paso=.12, bulto=0, arruga=0, tapas=(False, False))
torno('Boca', [(.70, -.02), (.89, -.02), (.89, .05), (.70, .05), (.70, -.02)], BLANCO, raiz, 8, c=(0, 0, boca), dir=(0, 0, -1)).rotation_euler.rotate_axis('Z', math.pi / 8)
for k in range(8):                                                    # esquineros y herrajes del tubo
    a = math.pi / 8 + k * math.pi / 4
    x, y = .875 * math.cos(a), .875 * math.sin(a)
    barra(f'Esquinero {k}', (x, y, boca + .05), (x, y, ZT + LT / 2 - .04), .016, ALUMINIO, raiz, 10)
    b = k * math.pi / 4
    for z in (-1.75, -.55):
        caja(f'Herraje {k}{z}', ((apT + .02) * math.cos(b), (apT + .02) * math.sin(b), z), (.045, .13, .07), TITANIO, raiz, .004, (0, 0, b))
torno('Espejo primario', [(.10, .055), (.25, .045), (.40, .025), (.55, 0)], ESPEJO, raiz, 96, c=(0, 0, .02), dir=(0, 0, -1))
torno('Espejo aro', [(.55, 0), (.60, 0), (.60, .06), (.55, .06)], NEGRO, raiz, 96, c=(0, 0, .02), dir=(0, 0, -1))
torno('Deflector central', [(.085, 0), (.10, 0), (.075, .75), (.065, .75)], NEGRO, raiz, 48, c=(0, 0, .05), dir=(0, 0, -1))
torno('Secundario', [(0, 0), (.16, 0), (.16, .22), (.13, .26), (0, .26)], NEGRO, raiz, 56, c=(0, 0, boca + .60), dir=(0, 0, -1))
for k in range(4):
    a = math.pi / 4 + k * math.pi / 2
    caja(f'Araña {k}', (.47 * math.cos(a), .47 * math.sin(a), boca + .50), (.66, .014, .10), CARBONO, raiz, .002, (0, 0, a))
# puerta de la boca, abierta hacia un costado
pu = prisma('Puerta', poligono(8, .84, math.pi / 8), .03, GRIS, raiz, 'Z', (0, 0, 0), paso=.07, bulto=.004, arruga=.004)
pu.location, pu.rotation_euler = (-1.02, 0, boca + .80), (0, math.radians(78), 0)
caja('Puerta bisagra', (-.90, 0, boca + .05), (.12, .34, .08), TITANIO, raiz)
# --- collarín y plataforma con cajas negras
torno('Collarín', [(.92, 0), (1.16, 0), (1.16, .10), (.92, .10), (.92, 0)], BLANCO, raiz, 6, c=(0, 0, ZT + LT / 2 - .03))
BZ0, BH = .50, 1.92
prisma('Plataforma', poligono(6, 1.02), BH, LAMINA_NEGRA, raiz, 'Z', (0, 0, BZ0 + BH / 2), semilla=12, paso=.05, bulto=.018, arruga=.014)
apB = 1.02 * math.cos(math.pi / 6)
rnd = random.Random(5)
for k in range(6):
    a = math.radians(30 + 60 * k)
    n = Vector((math.cos(a), math.sin(a), 0))
    if k in (1, 4):                                                   # caras de las alas (±Y)
        continue
    placa(f'Radiador bus {k}', n * (apB + .035) + Vector((0, 0, BZ0 + 1.42)), .78, .74, n, (ESPEJO, RADIADOR)[k % 2], raiz)
    for j in range(3):
        t = Vector((-n.y, n.x, 0)) * ((j - 1) * .29)
        s = (.10 + rnd.random() * .12, .24, .30 + rnd.random() * .34)
        caja(f'Equipo {k}{j}', n * (apB + .02 + s[0] / 2) + t + Vector((0, 0, BZ0 + .30 + s[2] / 2)), s, (NEGRO, ALUMINIO, CARBONO, GRIS)[(k + j) % 4], raiz, .010, (0, 0, a))
    cable(f'Arnés {k}', [n * (apB + .06) + Vector((-n.y, n.x, 0)) * .40 + Vector((0, 0, BZ0 + z)) for z in (.10, .60, 1.1, 1.8)], .009, CARBONO, raiz)
tz = BZ0 + BH + .02
torno('Aro del lanzador', [(.56, 0), (.60, 0), (.60, .03), (.545, .05), (.545, .15), (.61, .17), (.61, .20), (.50, .20), (.50, 0)], ALUMINIO, raiz, 96, c=(0, 0, tz))
for k in range(4):
    a = math.pi / 4 + k * math.pi / 2
    torno(f'Propulsor {k}', [(.01, 0), (.014, .05), (.045, .16), (.041, .16), (.009, .04)], TITANIO, raiz, 28, c=(.30 * math.cos(a), .30 * math.sin(a), tz + .02))
for i, y in enumerate((-.3, .3)):
    torno(f'GPS {i}', [(0, .09), (.045, .088), (.085, .07), (.092, .035), (.13, .03), (.13, 0), (0, 0)], BLANCO, raiz, 40, c=(.72, y, tz))
# --- rastreadores grandes en su soporte, sobre el tubo
caja('Soporte rastreadores', (.96, 0, -.02), (.18, .56, .34), CARBONO, raiz, .012, (0, math.radians(20), 0))
for i, s in enumerate((-1, 1)):
    rastreador(f'Rastreador {i}', (1.04, s * .20, .04), (.72, s * .62, .42), raiz, 1.75, NEGRO)
    for q in (-.08, .08):
        barra(f'Tirante {i}{q}', (.84, s * .2 + q, -.45), (.98, s * .2 + q, -.10), .014, CINTA, raiz)
# --- antenas orientables junto a la boca
for i, (a, z) in enumerate(((.5, -1.55), (2.3, -1.75), (4.0, -1.6))):
    n = Vector((math.cos(a), math.sin(a), 0))
    p, q = n * (apT + .03) + Vector((0, 0, z)), n * (apT + .55) + Vector((0, 0, z - .62))
    torno(f'Antena raíz {i}', [(0, 0), (.07, 0), (.07, .08), (0, .08)], TITANIO, raiz, 32, c=p, dir=n)
    barra(f'Antena brazo {i}', p, q, .032, BLANCO, raiz)
    caja(f'Antena codo {i}', q, (.12, .12, .14), ALUMINIO, raiz)
    plato(f'Antena {i}', q + Vector((0, 0, -.06)), n * .25 + Vector((0, 0, -1)), .19, raiz)
# --- dos alas: tres paneles uno junto a otro, con el lado largo hacia afuera
alas = []
for s in (-1, 1):
    a = eje_de_ala(f'Ala {s}', raiz, (0, s * (1.02 * math.cos(math.pi / 6) + .02), BZ0 + 1.30))
    torno(f'Ala {s} motor', [(0, .16), (.08, .16), (.08, .10), (.13, .09), (.13, 0), (0, 0)], ALUMINIO, raiz, 48, c=a.location, dir=(0, s, 0))
    barra(f'Ala {s} eje', (0, s * .12, 0), (0, s * .46, 0), .045, TITANIO, a)
    barra(f'Ala {s} travesaño', (-1.25, s * .44, -.01), (1.25, s * .44, -.01), .026, CARBONO, a)
    for i in range(3):
        x = (i - 1) * .93
        panel(f'Ala {s} {i}', a, x, s * (.47 + 1.06), .90, 2.12, 2, i)
        for y in (.75, 2.2):
            if i < 2:
                caja(f'Ala {s} bisagra {i}{y}', (x + .465, s * y, 0), (.09, .07, .05), TITANIO, a, .004)
    alas.append(a)

terminar('worldview3', raiz, alas, {
    'frente': (240, (9.6, -7.6, 3.2), (0, -.2, .1), 40),
    'cerca': (240, (5.0, 2.6, 2.6), (.1, 0, .55), 38),
    'abajo': (240, (4.6, -3.2, -6.0), (0, 0, -.5), 38),
}, (((10.4, -8.4, 3.6), (0, -.2, 0)), ((9.8, 1.6, 2.4), (0, 0, 0)), ((7.6, 9.4, .6), (0, .1, .1))))
