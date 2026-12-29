"""Sentinel-1, modelado desde cero (antena SAR de 12.3 m en cinco tramos y dos alas de cinco paneles)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comun import *  # noqa: E402,F403

raiz = raiz_de('Sentinel-1')
BX, BY, BZ, Z0 = 1.42, 1.36, 2.75, 0.55
manta('Plataforma', (0, 0, Z0), (BX, BY, BZ), ORO, raiz, semilla=3, paso=.032, bulto=.026, arruga=.02)
for i, z in enumerate((-.35, .55, 1.25)):
    for s in (-1, 1):
        caja(f'Costura {i}{s}', (s * (BX / 2 + .026), 0, z), (.004, BY * .98, .035), CINTA, raiz, .001)
placa('Radiador frente', (BX / 2 + .045, .05, 1.0), .98, .74, (1, 0, 0), RADIADOR, raiz)
placa('Radiador frente 2', (BX / 2 + .045, .05, -.02), .98, .60, (1, 0, 0), ESPEJO, raiz)
placa('Radiador atrás', (-BX / 2 - .045, 0, .55), 1.0, 1.5, (-1, 0, 0), RADIADOR, raiz)
techo = Z0 + BZ / 2 + .03
# --- techo: aro, terminal láser y propulsores
torno('Aro del lanzador', [(.48, 0), (.52, 0), (.52, .03), (.465, .05), (.465, .12), (.53, .14), (.53, .17), (.42, .17), (.42, 0)], ALUMINIO, raiz, 96, c=(0, 0, techo - .03))
torno('Láser base', [(0, .10), (.17, .10), (.19, .08), (.19, 0), (0, 0)], ORO, raiz, 48, c=(.52, .44, techo - .01))
torno('Láser telescopio', [(0, 0), (.115, 0), (.125, .02), (.125, .25), (.110, .25), (.105, .05), (0, .05)], ORO, raiz, 48, c=(.46, .44, techo + .22), dir=(.6, .3, .5))
torno('Láser óptica', [(0, .19), (.104, .19)], VIDRIO, raiz, 40, c=(.46, .44, techo + .22), dir=(.6, .3, .5))
for s in (-1, 1):
    caja(f'Láser horquilla {s}', (.52 + s * .06, .44 - s * .14, techo + .19), (.12, .04, .24), ALUMINIO, raiz, .01, (0, 0, .5))
for i, (x, y) in enumerate(((-.55, .5), (-.55, -.5))):
    torno(f'Propulsor {i}', [(.007, 0), (.010, .035), (.030, .11), (.027, .11), (.006, .03)], TITANIO, raiz, 24, c=(x, y, techo), dir=(-.2, 0, 1))
for i, d in enumerate(((-.7, .6, .5), (-.8, 0, .6), (-.7, -.6, .5))):
    rastreador(f'Rastreador {i}', (-BX / 2 - .03, .36 - .36 * i, 1.55), d, raiz, 1.0, NEGRO)
for i, y in enumerate((-.2, .2)):
    torno(f'GPS {i}', [(0, .09), (.045, .088), (.085, .07), (.092, .035), (.13, .03), (.13, 0), (0, 0)], BLANCO, raiz, 40, c=(-.32, y - .3, techo))
barra('Mástil S', (.55, -.5, techo - .02), (.55, -.5, techo + .24), .018, CARBONO, raiz)
helice('Antena S', (.55, -.5, techo + .23), (0, 0, 1), raiz)

# --- antena SAR: cinco tramos a lo largo del vuelo, cara blanca ranurada hacia la Tierra
AZ, ANCHO, TRAMO = Z0 - BZ / 2 - .30, .92, 2.44
for i in range(5):
    x = (i - 2) * (TRAMO + .025)
    manta(f'SAR dorso {i}', (x, 0, AZ + .07), (TRAMO, ANCHO, .12), ORO, raiz, semilla=20 + i, paso=.035, bulto=.010, arruga=.013)
    caja(f'SAR marco {i}', (x, 0, AZ), (TRAMO, ANCHO + .02, .05), CARBONO, raiz, .004)
    caja(f'SAR cara {i}', (x, 0, AZ - .032), (TRAMO - .05, ANCHO - .05, .014), BLANCO, raiz, .002)
    V, F = [], []                                                     # ranuras de las guías de onda
    for r in range(18):
        y = (r - 8.5) * (ANCHO - .08) / 18
        for q in range(12):
            xx, k = (q - 5.5) * (TRAMO - .1) / 12, len(V)
            V += [(xx - .085, y - .006, 0), (xx + .085, y - .006, 0), (xx + .085, y + .006, 0), (xx - .085, y + .006, 0)]
            F.append((k, k + 3, k + 2, k + 1))
    m = bpy.data.meshes.new(f'SAR ranuras {i}')
    m.from_pydata(V, [], F)
    objeto(f'SAR ranuras {i}', m, NEGRO, raiz).location = (x, 0, AZ - .0405)
    for s in (-1, 1):                                                 # postes de sujeción, como los del original
        barra(f'SAR poste {i}{s}', (x + s * .72, .30, AZ + .13), (x + s * .72, .30, AZ + .32), .020, ORO, raiz)
    if i < 4:
        for y in (-.32, .32):
            caja(f'SAR bisagra {i}{y}', (x + TRAMO / 2 + .0125, y, AZ + .10), (.16, .09, .10), TITANIO, raiz, .008)
for s in (-1, 1):                                                     # tirantes entre el cuerpo y la antena
    for y in (-.45, .45):
        barra(f'Tirante {s}{y}', (s * .62, y, Z0 - .75), (s * 1.9, y * .8, AZ + .10), .020, CARBONO, raiz)
        barra(f'Pata {s}{y}', (s * .5, y, Z0 - BZ / 2 + .05), (s * .55, y * .85, AZ + .10), .032, TITANIO, raiz)
barra('Brazo X', (.62, -.60, -.55), (1.02, -.82, -.62), .025, ALUMINIO, raiz)
plato('Antena X', (1.02, -.82, -.62), (.2, -.2, -1), .17, raiz)

# --- dos alas de cinco paneles
alas = []
for s in (-1, 1):
    a = eje_de_ala(f'Ala {s}', raiz, (0, s * (BY / 2 + .03), 1.05))
    yugo_y_paneles(raiz, a, s, 2.05, 1.62, 5, f'Ala {s}', y0=1.15)
    alas.append(a)

terminar('sentinel1', raiz, alas, {
    'frente': (240, (17.5, -14.5, 6.6), (0.3, -.6, -.1), 34),
    'cerca': (240, (5.6, 4.4, 2.6), (.1, 0, .45), 36),
    'abajo': (240, (9.2, -6.4, -6.4), (.4, -.4, -.3), 32),
}, (((18.5, -15.5, 7.2), (0, -.5, 0)), ((16, 2.4, 5.6), (.2, 0, 0)), ((7.4, 8.6, 3.6), (.2, .3, .3))))
