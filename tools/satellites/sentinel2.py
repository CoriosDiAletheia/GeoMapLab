"""Sentinel-2, modelado desde cero (medidas públicas: 3.4 x 1.8 x 2.35 m, un ala de tres paneles, 7.1 m2)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comun import *  # noqa: E402,F403

# ============================================================ el satélite
raiz = raiz_de('Sentinel-2')

# --- plataforma, atrás
BX, BY, BZ = 1.98, 1.72, 1.78
bus = manta('Plataforma', (-0.70, 0, 0), (BX, BY, BZ), ORO, raiz, semilla=1)
for i, z in enumerate((-0.30, 0.34)):                                 # costuras con cinta
    for lado in (-1, 1):
        caja(f'Costura {i}{lado}', (-0.70, lado * (BY / 2 + 0.024), z), (BX * 0.985, 0.004, 0.035), CINTA, raiz, 0.001)
# radiadores: el costado frío lleva los grandes
placa('Radiador grande', (-0.36, BY / 2 + 0.040, 0.08), 1.02, 1.18, (0, 1, 0), RADIADOR, raiz)
placa('Radiador batería', (-1.26, BY / 2 + 0.040, -0.36), 0.62, 0.70, (0, 1, 0), ESPEJO, raiz)
placa('Radiador chico', (-1.27, BY / 2 + 0.040, 0.42), 0.44, 0.40, (0, 1, 0), RADIADOR, raiz)
placa('Radiador nadir', (-0.95, 0.32, -BZ / 2 - 0.040), 0.84, 0.62, (0, 0, -1), ESPEJO, raiz)
placa('Radiador sol', (-1.22, -BY / 2 - 0.040, -0.48), 0.52, 0.44, (0, -1, 0), RADIADOR, raiz)
# aro del lanzador y propulsores
torno('Aro del lanzador', [(0.56, 0), (0.60, 0), (0.60, 0.03), (0.545, 0.05), (0.545, 0.15), (0.61, 0.17), (0.61, 0.20), (0.50, 0.20), (0.50, 0)], ALUMINIO, raiz, 96, c=(-1.69, 0, 0), dir=(-1, 0, 0))
torno('Tapa del aro', [(0, 0.03), (0.50, 0.03)], ORO, raiz, 64, c=(-1.71, 0, 0), dir=(-1, 0, 0))
for y in (-1, 1):
    for z in (-1, 1):
        caja(f'Soporte propulsor {y}{z}', (-1.74, y * 0.66, z * 0.68), (0.07, 0.15, 0.11), TITANIO, raiz)
        for dy in (-0.035, 0.035):
            torno(f'Propulsor {y}{z}{dy}', [(0.007, 0), (0.007, 0.025), (0.010, 0.035), (0.021, 0.075), (0.019, 0.075), (0.006, 0.03)], TITANIO, raiz, 24, c=(-1.775, y * 0.66 + dy, z * 0.68), dir=(-1, y * 0.25, z * 0.25))

# --- cuello entre plataforma e instrumento
caja('Cuello', (0.36, 0, 0), (0.16, 1.40, 1.46), CARBONO, raiz)
for y in (-0.5, 0, 0.5):
    for z in (-1, 1):
        barra(f'Bípode {y}{z}a', (0.27, y - 0.10, z * 0.76), (0.47, y, z * 0.72), 0.014, TITANIO, raiz)
        barra(f'Bípode {y}{z}b', (0.27, y + 0.10, z * 0.76), (0.47, y, z * 0.72), 0.014, TITANIO, raiz)

# --- instrumento MSI, al frente
MX, MY, MZ = 1.22, 1.62, 1.50
MC = Vector((1.06, 0, 0.02))
corte = [((0.78, 0, 0.62), 0.78 * 0.28 + 0.62 * 0.75), ((0.80, 0, -0.60), 0.80 * 0.47 + 0.60 * 0.75)]
msi = manta('MSI', MC, (MX, MY, MZ), ORO, raiz, semilla=4, arruga=0.019, cortes=corte)
placa('Radiador SWIR', (1.02, MY / 2 + 0.040, 0.14), 0.62, 0.66, (0, 1, 0), RADIADOR, raiz)
placa('Radiador VNIR', (0.98, MY / 2 + 0.040, -0.46), 0.52, 0.30, (0, 1, 0), ESPEJO, raiz)
manta('Tapa del MSI', (0.98, -MY / 2 - 0.05, 0.12), (0.66, 0.07, 0.86), PLATA, raiz, semilla=8, bulto=0.012, arruga=0.008)


base_msi = MC.z - MZ / 2
embudo('Parasol', (0.90, 0, base_msi + 0.01), (0.66, 1.12), (0.52, 0.94), 0.34, CARBONO, NEGRO, raiz)
for k in range(3):                                                    # aletas negras por dentro
    embudo(f'Aleta {k}', (0.90, 0, base_msi - 0.05 - k * 0.08), (0.54 + k * 0.025, 0.96 + k * 0.03), (0.44 + k * 0.025, 0.84 + k * 0.03), 0.012, NEGRO, NEGRO, raiz)
caja('Fondo del telescopio', (0.90, 0, base_msi - 0.005), (0.50, 0.92, 0.01), NEGRO, raiz, 0)
caja('Espejo M1', (0.90, 0, base_msi - 0.014), (0.19, 0.44, 0.012), VIDRIO, raiz, 0.004)
caja('Obturador', (1.27, 0, base_msi - 0.03), (0.05, 0.86, 0.30), PLATA, raiz, 0.008, (0, math.radians(27), 0))
barra('Eje del obturador', (1.19, -0.46, base_msi + 0.03), (1.19, 0.46, base_msi + 0.03), 0.020, TITANIO, raiz)

# --- rastreadores de estrellas, sobre el instrumento
techo = MC.z + MZ / 2
manta('Base de rastreadores', (0.74, 0.12, techo + 0.10), (0.36, 0.50, 0.16), PLATA, raiz, semilla=11, paso=0.02, bulto=0.01, arruga=0.008)
for i, d in enumerate(((-0.35, 0.75, 0.75), (0.30, 0.10, 1.0), (-0.25, -0.75, 0.80))):
    d = Vector(d).normalized()
    p = Vector((0.74, 0.12 + (0.17, 0, -0.17)[i], techo + 0.20))
    torno(f'Rastreador {i + 1}', [(0, 0), (0.062, 0), (0.062, 0.11), (0.052, 0.12), (0.052, 0.15), (0.088, 0.31), (0.084, 0.31), (0.048, 0.15), (0, 0.15)], [NEGRO if i == 1 else ALUMINIO], raiz, 40, c=p, dir=d)
    torno(f'Lente {i + 1}', [(0, 0.155), (0.044, 0.152)], VIDRIO, raiz, 32, c=p, dir=d)
    torno(f'Aro rastreador {i + 1}', [(0.064, 0.03), (0.072, 0.03), (0.072, 0.05), (0.064, 0.05)], TITANIO, raiz, 40, c=p, dir=d)
caja('Giróscopos', (0.60, -0.36, techo + 0.09), (0.24, 0.24, 0.14), ALUMINIO, raiz)

# --- cara cenital de la plataforma
alto_bus = BZ / 2 + 0.03
for i, y in enumerate((0.40, 0.02)):                                  # antenas GPS
    torno(f'GPS {i}', [(0, 0.09), (0.045, 0.088), (0.085, 0.07), (0.092, 0.05), (0.092, 0.035), (0.13, 0.03), (0.13, 0), (0, 0)], BLANCO, raiz, 48, c=(-0.18 - i * 0.02, y, alto_bus))
# terminal láser: base, horquilla y telescopio
torno('Láser base', [(0, 0.12), (0.20, 0.12), (0.22, 0.10), (0.22, 0), (0, 0)], ORO, raiz, 56, c=(-1.12, 0.10, alto_bus - 0.01))
for y in (-1, 1):
    caja(f'Láser horquilla {y}', (-1.12, 0.10 + y * 0.17, alto_bus + 0.24), (0.15, 0.045, 0.30), ALUMINIO, raiz, 0.012)
torno('Láser telescopio', [(0, 0), (0.125, 0), (0.135, 0.02), (0.135, 0.27), (0.120, 0.27), (0.115, 0.05), (0, 0.05)], ORO, raiz, 56, c=(-1.24, 0.10, alto_bus + 0.24), dir=(0.80, 0.05, 0.42))
torno('Láser óptica', [(0, 0.20), (0.113, 0.20)], VIDRIO, raiz, 48, c=(-1.24, 0.10, alto_bus + 0.24), dir=(0.80, 0.05, 0.42))


barra('Mástil S cenit', (-0.05, -0.52, alto_bus - 0.02), (-0.05, -0.52, alto_bus + 0.22), 0.018, CARBONO, raiz)
helice('Antena S cenit', (-0.05, -0.52, alto_bus + 0.21), (0, 0, 1), raiz)
barra('Mástil S nadir', (-0.12, -0.50, -alto_bus + 0.02), (-0.12, -0.50, -alto_bus - 0.16), 0.018, CARBONO, raiz)
helice('Antena S nadir', (-0.12, -0.50, -alto_bus - 0.15), (0, 0, -1), raiz)
# antena de banda X, hacia la Tierra
torno('Banda X base', [(0, 0), (0.10, 0), (0.10, 0.10), (0, 0.10)], ALUMINIO, raiz, 40, c=(-0.30, 0.10, -alto_bus), dir=(0, 0, -1))
torno('Banda X', [(0.03, 0.08), (0.05, 0.12), (0.12, 0.17), (0.19, 0.20), (0.20, 0.205), (0.20, 0.215), (0.19, 0.215), (0.11, 0.19), (0.045, 0.15), (0, 0.145)], BLANCO, raiz, 64, c=(-0.30, 0.10, -alto_bus), dir=(0, 0, -1))
# sensores de Tierra y sol, magnetómetros, tapas y cables
for i, (p, d) in enumerate((((-1.55, 0.70, alto_bus), (0, .4, 1)), ((1.55, 0.55, 0.30), (1, 0, 0.3)), ((-1.55, -0.70, -alto_bus), (0, -.4, -1)))):
    torno(f'Sensor solar {i}', [(0, 0.045), (0.035, 0.045), (0.05, 0.015), (0.05, 0), (0, 0)], ALUMINIO, raiz, 32, c=p, dir=d)
caja('Magnetómetro', (-0.62, 0.62, alto_bus + 0.045), (0.16, 0.10, 0.09), ALUMINIO, raiz)
placa('Tapa cenit', (-0.62, -0.18, alto_bus + 0.004), 0.42, 0.34, (0, 0, 1), RADIADOR, raiz)
cable('Arnés 1', [(-0.62, 0.62, alto_bus + 0.06), (-0.40, 0.66, alto_bus + 0.035), (-0.05, 0.58, alto_bus + 0.03), (0.28, 0.44, 0.80), (0.56, 0.30, techo + 0.05)], 0.011, CABLE, raiz)
cable('Arnés 2', [(-0.18, 0.40, alto_bus + 0.03), (0.02, 0.36, alto_bus + 0.025), (0.28, 0.36, 0.81), (0.58, 0.22, techo + 0.05)], 0.009, CABLE, raiz)
cable('Arnés 3', [(-1.0, -0.05, alto_bus + 0.03), (-0.9, -0.42, alto_bus + 0.03), (-0.4, -0.56, alto_bus + 0.03), (-0.08, -0.54, alto_bus + 0.03)], 0.009, CABLE, raiz)

# ============================================================ ala solar: gira sobre Y para mirar al sol
ala = eje_de_ala('Ala solar', raiz, (-0.30, -BY / 2 - 0.03, 0.30))
yugo_y_paneles(raiz, ala, -1, 1.66, 1.43, 3, 'Ala')

terminar('sentinel2', raiz, [ala], {
    'frente': (240, (8.4, -7.0, 3.6), (0.0, -2.1, 0.05), 38),
    'frio': (240, (5.0, 5.4, 2.1), (0.0, -0.4, 0.0), 42),
    'abajo': (240, (4.6, 3.6, -3.6), (0.2, -0.6, -0.1), 40),
    'cerca': (240, (2.9, -1.9, 2.3), (0.45, 0.0, 0.55), 45),
}, (((8.6, -7.4, 3.6), (0, -1.6, 0.1)), ((7.2, 1.8, 3.2), (0.1, -1.3, 0)), ((3.4, 6.6, 1.7), (0.2, -0.7, 0))))
