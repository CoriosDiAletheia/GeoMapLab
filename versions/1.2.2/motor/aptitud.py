"""Aptitud agrícola y ganadera, dificultad para cimentar y exposición a contaminación. Índices de 0 a 100 con reglas a la vista."""
from __future__ import annotations
from .idioma import i18n
import numpy as np

# rangos orientativos (mínimo, óptimo desde, óptimo hasta, máximo): pH, lluvia anual mm, temperatura media °C; pendiente óptima y máxima en %; días al año que aguanta encharcado
CULTIVOS = {
    'Maíz': ((5, 5.8, 7, 8.2), (500, 700, 1500, 2800), (14, 18, 30, 36), (8, 30), 10), 'Sorgo': ((5, 5.8, 7.8, 8.7), (350, 500, 1000, 2200), (16, 22, 33, 38), (8, 25), 25),
    'Frijol': ((5, 5.8, 7, 8), (350, 600, 1300, 2400), (13, 17, 26, 32), (8, 30), 5), 'Arroz': ((4.5, 5.5, 7, 8.5), (900, 1300, 3000, 4500), (17, 22, 32, 37), (2, 8), 300),
    'Caña de azúcar': ((4.5, 5.5, 7.5, 8.5), (900, 1300, 2500, 4000), (18, 22, 32, 37), (8, 25), 40), 'Palma de coco': ((4.5, 5.5, 7.5, 8.5), (900, 1300, 2500, 4000), (20, 25, 31, 36), (10, 35), 30),
    'Palma de aceite': ((4, 5, 6.5, 7.5), (1400, 1900, 3200, 5000), (20, 24, 30, 35), (12, 30), 40), 'Cítricos': ((4.8, 5.5, 7.2, 8.3), (700, 1100, 2200, 3500), (15, 20, 29, 36), (12, 35), 8),
    'Mango': ((4.8, 5.5, 7.2, 8.3), (500, 800, 1800, 3200), (18, 23, 31, 38), (12, 40), 15), 'Papaya': ((4.8, 5.8, 7, 8), (800, 1200, 2200, 3500), (18, 22, 31, 36), (8, 25), 3),
    'Cacao': ((4.5, 5.5, 7, 8), (1100, 1500, 2700, 4500), (19, 22, 29, 33), (15, 40), 20), 'Sandía y melón': ((5, 6, 7.2, 8.2), (350, 500, 900, 2000), (18, 22, 31, 37), (5, 15), 3),
}
GANADO = ((4.2, 5.2, 7.8, 8.8), (450, 900, 2500, 4500), (8, 17, 27, 34), (15, 50), 45)


def trapecio(x, a, b, c, d):
    x = np.asarray(x, 'f4')
    return np.clip(np.minimum((x - a) / (b - a), (d - x) / (d - c)), 0, 1)


def factores(req, ph, lluvia, temp, pend, encharcado, carbono, arcilla, arena):
    p, ll, t, s, dias = req
    enc = np.clip(1 - np.maximum(encharcado - dias, 0) / 180, .02, 1)          # medio año de más lo deja casi inservible
    textura = np.minimum(np.clip((95 - arena) / 25, .2, 1), np.clip((75 - arcilla) / 25, .3, 1))
    return {i18n('acidez del suelo'): trapecio(ph, *p), i18n('lluvia'): trapecio(lluvia, *ll), i18n('temperatura'): trapecio(temp, *t), i18n('pendiente'): np.clip((s[1] - pend) / (s[1] - s[0]), 0, 1),
            i18n('encharcamiento'): enc, i18n('textura'): textura, i18n('materia orgánica'): np.clip(.5 + carbono / 40, .5, 1)}


def puntaje(f):
    """Ley del mínimo suavizada: raíz de (peor factor × media geométrica)."""
    m = np.stack(list(f.values()))
    return 100 * np.sqrt(m.min(0) * np.exp(np.log(np.maximum(m, 1e-6)).mean(0)))


def cimentacion(arcilla, carbono_hondo, densidad, encharcado, pend_grados, altura):
    """Dificultad para construir: 0 favorable, 100 muy desfavorable."""
    c = {i18n('suelo blando u orgánico'): .8 * np.clip((carbono_hondo - 10) / 50, 0, 1), i18n('densidad baja'): .6 * np.clip((1.35 - densidad) / .5, 0, 1), i18n('arcilla que se expande'): .5 * np.clip((arcilla - 25) / 30, 0, 1),
         i18n('agua cerca de la superficie'): .7 * np.clip(encharcado / 180, 0, 1), i18n('ladera'): .8 * np.clip((pend_grados - 8) / 22, 0, 1), i18n('terreno muy bajo'): .6 * np.clip((3 - altura) / 3, 0, 1)}
    m = np.stack(list(c.values()))
    return 100 * (1 - np.prod(1 - m, 0)), c


# fuentes posibles de contaminación: (peso, alcance en m)
FOCOS = {'ductos': (.8, 150), 'petroleo': (.9, 250), 'industria': (.8, 500), 'residuos': (.9, 700), 'mineria': (.9, 700), 'drenaje': (.6, 200)}


def exposicion(distancias, arena):
    """distancias: {categoría: metros}. Combina las fuentes y sube donde el suelo es más arenoso."""
    libre = 1.0
    for k, d in distancias.items():
        w, a = FOCOS[k]
        libre = libre * (1 - w * np.exp(-d / a))
    return 100 * (1 - libre) * (.75 + .25 * np.clip(arena / 80, 0, 1))
