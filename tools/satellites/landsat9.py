"""Landsat 9, modelado desde cero (cuerpo de unos 4.6 x 3 x 3 m; un ala de un tramo corto y tres paneles; OLI-2 y TIRS-2)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comun import *  # noqa: E402,F403

raiz = raiz_de('Landsat 9')
# --- plataforma hexagonal, atrás
HEX = poligono(6, 1.12)
prisma('Plataforma', HEX, 2.2, GRIS, raiz, c=(-1.05, 0, 0), semilla=2)
aro_y_propulsores(raiz, -2.18, 0.60, 0.78, 0.62)
ap = 1.12 * math.cos(math.pi / 6)
for k in range(6):                                                    # tapas de equipo y radiadores en las seis caras
    a = math.radians(30 + 60 * k)
    n = Vector((0, math.cos(a), math.sin(a)))
    if k == 5:
        continue                                                      # cara del ala
    placa(f'Tapa {k}a', Vector((-1.52, 0, 0)) + n * (ap + .036), 0.78, 0.84, n, (RADIADOR, ESPEJO, ALUMINIO)[k % 3], raiz)
    placa(f'Tapa {k}b', Vector((-0.55, 0, 0)) + n * (ap + .036), 0.74, 0.84, n, (LAMINA_NEGRA, RADIADOR, ESPEJO)[k % 3], raiz)
# --- cubierta de instrumentos
caja('Banco óptico', (0.17, 0, 0), (0.16, 2.0, 1.9), CARBONO, raiz, 0.012)
for y in (-.7, .7):
    for z in (-.7, .7):
        barra(f'Montante {y}{z}', (0.05, y, z), (0.40, y * .8, z * .8), .022, TITANIO, raiz)
# --- OLI-2: caja plateada con la boca hacia la Tierra y su parasol inclinado
manta('OLI-2', (1.22, 0.16, 0.10), (1.75, 1.62, 1.70), PLATA, raiz, semilla=5, bulto=.03, arruga=.024, paso=.032,
      cortes=(((.8, 0, .6), .8 * .45 + .6 * .85), ((0, .75, .66), .75 * .55 + .66 * .85)))
embudo('OLI-2 parasol', (1.30, 0.16, -0.72), (1.30, 1.30), (0.98, 1.06), 0.62, PLATA, NEGRO, raiz)
for k in range(4):
    embudo(f'OLI-2 aleta {k}', (1.30, 0.16, -0.80 - k * .12), (1.02 + k * .055, 1.09 + k * .045), (0.80 + k * .055, 0.90 + k * .045), .014, NEGRO, NEGRO, raiz)
caja('OLI-2 fondo', (1.30, 0.16, -0.745), (0.96, 1.04, .02), NEGRO, raiz, 0)
caja('OLI-2 espejo', (1.30, 0.16, -0.765), (0.30, 0.52, .02), VIDRIO, raiz, .006)
caja('OLI-2 visera', (2.10, 0.16, -1.16), (.03, 1.42, 1.05), GRIS, raiz, .004, (0, math.radians(-28), 0))
placa('OLI-2 radiador', (1.05, 1.02, -0.18), 0.92, 0.80, (0, 1, 0), RADIADOR, raiz)
torno('OLI-2 difusor solar', [(0, 0), (.21, 0), (.21, .24), (.185, .24), (.17, .05), (0, .05)], ALUMINIO, raiz, 56, c=(2.02, .20, .30), dir=(1, 0, .25))
torno('OLI-2 difusor fondo', [(0, .06), (.168, .06)], BLANCO, raiz, 40, c=(2.02, .20, .30), dir=(1, 0, .25))
# --- TIRS-2: caja negra al costado, con su escudo térmico
manta('TIRS-2', (0.86, -1.02, -0.36), (0.86, 0.62, 0.86), LAMINA_NEGRA, raiz, semilla=9, bulto=.014, arruga=.01)
torno('TIRS-2 boca', [(.15, 0), (.26, .30), (.245, .30), (.13, 0)], ALUMINIO, raiz, 56, c=(0.86, -1.02, -0.78), dir=(0, 0, -1))
torno('TIRS-2 lente', [(0, .02), (.145, .02)], VIDRIO, raiz, 40, c=(0.86, -1.02, -0.78), dir=(0, 0, -1))
placa('TIRS-2 escudo', (0.86, -1.42, -0.12), 0.96, 0.92, (0, -.96, .28), ESPEJO, raiz)
# --- techo: rastreadores, GPS, antenas
for i, d in enumerate(((-.4, .7, .8), (-.4, -.1, 1), (-.4, -.8, .7))):
    rastreador(f'Rastreador {i}', (0.16, .5 - .5 * i, .97), d, raiz, 1.15, ALUMINIO)
for i, y in enumerate((-.22, .22)):
    torno(f'GPS {i}', [(0, .09), (.045, .088), (.085, .07), (.092, .035), (.13, .03), (.13, 0), (0, 0)], BLANCO, raiz, 40, c=(-1.95, y, ap + .03))
barra('Mástil S', (-0.05, .30, ap), (-0.05, .30, ap + .30), .018, CARBONO, raiz)
helice('Antena S', (-0.05, .30, ap + .29), (0, 0, 1), raiz)
barra('Brazo X', (-.95, .1, -ap), (-.95, .1, -ap - .26), .035, ALUMINIO, raiz)
torno('Antena X', [(0, .05), (.16, .05), (.24, .02), (.24, 0), (0, 0)], BLANCO, raiz, 56, c=(-.95, .1, -ap - .25), dir=(0, 0, -1))
cable('Arnés 1', [(-1.9, .3, ap + .05), (-1.0, .42, ap + .05), (-.3, .40, ap + .05), (.10, .30, 1.0)], .012, CABLE, raiz)
cable('Arnés 2', [(-1.9, -.3, ap + .05), (-1.2, -.36, ap + .05), (-.4, -.30, ap + .05), (.10, -.2, 1.0)], .010, CABLE, raiz)
# --- ala: tramo corto plateado y tres paneles largos
ala = eje_de_ala('Ala solar', raiz, (-0.95, -1.03, -0.10))
yugo_y_paneles(raiz, ala, -1, 2.25, 2.35, 3, 'Ala', y0=1.62)
manta('Ala tramo plateado', (0, -1.24, -.012), (2.25, .62, .05), PLATA, ala, semilla=14, paso=.03, bulto=.006, arruga=.010)

terminar('landsat9', raiz, [ala], {
    'frente': (240, (14.2, -11.6, 5.0), (0.1, -3.9, 0), 38),
    'cerca': (240, (6.2, 3.4, 1.4), (0.35, -.2, -.2), 38),
    'abajo': (240, (5.6, -4.2, -4.0), (0.4, -.8, -.3), 36),
}, (((12.8, -11.2, 4.8), (0, -3, 0)), ((10.6, 1.8, 3.6), (.2, -2.4, 0)), ((5.2, 6.6, 2.0), (.3, -.9, 0))))
