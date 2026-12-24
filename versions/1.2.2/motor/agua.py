"""Balance diario de agua del suelo por clases de terreno: lluvia = escurrimiento + evapotranspiración + salida subterránea + cambio de almacén."""
from __future__ import annotations
import numpy as np

# cobertura WorldCover: número de curva por grupo hidrológico A-D, coeficiente de cultivo y profundidad de raíces (m)
CUBIERTA = {10: ((36, 60, 73, 79), 1.0, 1.2), 20: ((35, 56, 70, 77), .8, .8), 30: ((49, 69, 79, 84), .85, .5), 40: ((67, 78, 85, 89), .9, .8), 50: ((77, 85, 90, 92), .3, .2),
            60: ((77, 86, 91, 94), .3, .2), 90: ((78, 82, 85, 88), 1.15, .6), 95: ((78, 82, 85, 88), 1.1, .6), 100: ((49, 69, 79, 84), .6, .2)}
FONDO_M = 2.0                                                         # espesor del almacén bajo las raíces
AMORTIGUA = .5                                                        # fracción de agotamiento sin estrés


def ksat_mm_dia(arena, arcilla):
    """Cosby et al. (1984), a partir de la textura en %."""
    return 10 ** (-.6 + .0126 * arena - .0064 * arcilla) * 25.4 * 24


def grupo(arcilla):
    return np.digitize(arcilla, [10, 20, 40])


def vaciado(pend_tan, altura):
    """Fracción del almacén que sale por día. Casi nula en llanos costeros a menos de 2 m del mar. Supuesto, sin calibrar."""
    k = .002 + .06 * np.clip(pend_tan / .10, 0, 1)
    return np.where(altura < 2, .0005, k)


def simular(lluvia, et0, cn2, kc, taw, smax, gmax, ksat, kb, calienta=365):
    """Todos los parámetros son arreglos [clase]; lluvia y et0, [día]. Devuelve sumas diarias [día, clase] en mm."""
    lluvia, et0 = np.nan_to_num(lluvia), np.nan_to_num(et0)
    cn2, kc, taw, smax, gmax, ksat, kb = (np.asarray(x, 'f8') for x in (cn2, kc, taw, smax, gmax, ksat, kb))
    n, K = len(lluvia), len(cn2)
    cn1, cn3 = cn2 / (2.281 - .01281 * cn2), cn2 / (.427 + .00573 * cn2)
    S, G = taw.copy(), gmax * .5
    r = {k: np.zeros((n, K), 'f4') for k in ('escurre', 'evapora', 'subterranea', 'suelo', 'fondo')}
    ini = None
    for d in range(n):
        if d == calienta:
            ini = S + G
        h = np.clip(S / smax, 0, 1)
        cn = np.where(h < .5, cn1 + (cn2 - cn1) * h * 2, cn2 + (cn3 - cn2) * (h - .5) * 2)
        ret = 25400 / cn - 254
        P = lluvia[d]
        Q = np.where(P > .2 * ret, (P - .2 * ret) ** 2 / (P + .8 * ret), 0) if P > 0 else np.zeros(K)
        S = S + P - Q
        E = np.minimum(kc * et0[d] * np.clip(S / np.maximum((1 - AMORTIGUA) * taw, 1e-6), 0, 1), S)
        S = S - E
        baja = np.minimum(np.minimum(np.maximum(S - taw, 0), ksat), gmax - G)
        S, G = S - baja, G + baja
        sube = np.minimum(np.minimum(np.maximum(taw - S, 0), G), 3 * G / gmax)          # ascenso capilar, hasta 3 mm al día
        S, G = S + sube, G - sube
        B = kb * G
        G = G - B
        exc = np.maximum(S - smax, 0)
        S = S - exc
        r['escurre'][d], r['evapora'][d], r['subterranea'][d], r['suelo'][d], r['fondo'][d] = Q + exc, E, B, S, G
    r = {k: x[calienta:] for k, x in r.items()}
    r['lluvia'] = lluvia[calienta:]
    r['inicio'] = ini if ini is not None else taw + gmax * .5
    return r


def resumen(r, taw, smax):
    """Medias anuales por clase, días encharcados al año y error de cierre (mm)."""
    n = len(r['lluvia'])
    k = 365.25 / n
    enc = (r['suelo'] > taw + .5 * (smax - taw)).sum(0) * k
    cierre = r['lluvia'].sum() - r['escurre'].sum(0, dtype='f8') - r['evapora'].sum(0, dtype='f8') - r['subterranea'].sum(0, dtype='f8') - (r['suelo'][-1] + r['fondo'][-1] - r['inicio'])
    return {'lluvia': r['lluvia'].sum() * k, 'escurre': r['escurre'].sum(0) * k, 'evapora': r['evapora'].sum(0) * k, 'subterranea': r['subterranea'].sum(0) * k, 'encharcado': enc, 'cierre': cierre}
