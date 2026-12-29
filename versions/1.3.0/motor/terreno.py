"""Cálculos de los estudios de riesgo y planeación. Matrices con la fila 0 al norte; dx y dy en metros, por fila.
Cada función dice de dónde sale su método. Nada aquí lee archivos ni red: se comprueba con superficies de solución conocida (pruebas/test_terreno.py)."""
from __future__ import annotations
import heapq
import math

import numpy as np
from numba import njit, prange


# ---------------------------------------------------------------- sol
@njit(cache=True)
def sombra(z, fr, fc, baja):
    """Altura de la sombra que echa el relieve. (fr, fc): paso de celda hacia el sol, con uno de los dos igual a ±1; baja: metros que desciende el rayo por paso."""
    h, w = z.shape
    s = np.full((h, w), -1e9, np.float32)
    if abs(fr) >= abs(fc):
        r0, r1, d = (1, h, 1) if fr < 0 else (h - 2, -1, -1)
        for r in range(r0, r1, d):
            a = r + (-1 if fr < 0 else 1)
            for c in range(w):
                x = c + fc
                i = int(math.floor(x))
                if i < 0 or i + 1 >= w:
                    continue
                t = x - i
                u, v = max(z[a, i], s[a, i]), max(z[a, i + 1], s[a, i + 1])
                s[r, c] = u * (1 - t) + v * t - baja
    else:
        c0, c1, d = (1, w, 1) if fc < 0 else (w - 2, -1, -1)
        for c in range(c0, c1, d):
            a = c + (-1 if fc < 0 else 1)
            for r in range(h):
                x = r + fr
                i = int(math.floor(x))
                if i < 0 or i + 1 >= h:
                    continue
                t = x - i
                u, v = max(z[i, a], s[i, a]), max(z[i + 1, a], s[i + 1, a])
                s[r, c] = u * (1 - t) + v * t - baja
    return s


@njit(cache=True, parallel=True)
def _suma_hora(tot, z, s, cb, sb, ori, ib, id_, i, cz, sz, az):
    h, w = z.shape
    for r in prange(h):
        for c in range(w):
            b = cb[r, c]
            x = id_ * (1 + b) / 2 + .2 * i * (1 - b) / 2
            if s[r, c] <= z[r, c] + .5:
                ct = cz * b + sz * sb[r, c] * math.cos(az - ori[r, c])
                if ct > 0:
                    x += ib * ct / cz
            tot[r, c] += x


def solar(z, pend, ori, dx, dy, lat, ghi_mes, avanza=lambda: None):
    """Energía solar anual por m² de ladera, en kWh. ghi_mes: 12 medias de radiación global horizontal en MJ/m²/día.
    Reparto difuso de Collares-Pereira y Rabl (1979), reparto horario de Collares-Pereira y Rabl / Liu y Jordan (1960), cielo isótropo; el relieve echa sombra."""
    z = np.where(np.isfinite(z), z, np.nanmin(z)).astype('f4')
    b, o = np.radians(np.nan_to_num(pend)).astype('f4'), np.radians(np.nan_to_num(ori)).astype('f4')
    cb, sb = np.cos(b), np.sin(b)
    dxm, dym, fi = float(np.mean(dx)), float(np.mean(dy)), math.radians(lat)
    anual = np.zeros(z.shape, 'f4')
    dias, medio = (31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), (17, 47, 75, 105, 135, 162, 198, 228, 258, 288, 318, 344)
    for m in range(12):
        dec = math.radians(23.45 * math.sin(math.radians(360 * (284 + medio[m]) / 365)))
        cw = -math.tan(fi) * math.tan(dec)
        if cw >= 1 or not ghi_mes[m] > 0:                             # noche polar
            avanza()
            continue
        ws = math.acos(max(-1.0, cw))
        h0 = 24 * 3.6 / math.pi * 1.367 * (1 + .033 * math.cos(2 * math.pi * medio[m] / 365)) * (math.cos(fi) * math.cos(dec) * math.sin(ws) + ws * math.sin(fi) * math.sin(dec))
        kt = min(.8, max(.05, ghi_mes[m] / h0))
        kd = min(1.0, max(.1, 1.391 - 3.560 * kt + 4.189 * kt ** 2 - 2.137 * kt ** 3 if ws <= math.radians(81.4) else 1.311 - 3.022 * kt + 3.427 * kt ** 2 - 1.821 * kt ** 3))
        a_, b_ = .409 + .5016 * math.sin(ws - math.pi / 3), .6609 - .4767 * math.sin(ws - math.pi / 3)
        horas = [math.radians(15 * (q + .5)) for q in range(-12, 12) if abs(math.radians(15 * (q + .5))) < ws]
        base = [max(0.0, math.cos(w) - math.cos(ws)) for w in horas]
        rt = np.array([(a_ + b_ * math.cos(w)) * q for w, q in zip(horas, base)])
        rt, rd = rt / rt.sum(), np.array(base) / sum(base)            # las horas suman exactamente el día
        dia = np.zeros(z.shape, 'f4')
        for w, p, q in zip(horas, rt, rd):
            cz = math.sin(fi) * math.sin(dec) + math.cos(fi) * math.cos(dec) * math.cos(w)
            if cz < .03:
                continue
            sz = math.sqrt(1 - cz * cz)
            ca = (math.sin(dec) - math.sin(fi) * cz) / (math.cos(fi) * sz) if abs(math.cos(fi) * sz) > 1e-9 else 1.0
            az = math.acos(min(1, max(-1, ca)))
            az = az if w < 0 else 2 * math.pi - az                    # desde el norte hacia el este
            e, n = math.sin(az) / dxm, -math.cos(az) / dym
            k = max(abs(e), abs(n))
            i_, d_ = p * ghi_mes[m], q * kd * ghi_mes[m]
            s = sombra(z, n / k, e / k, cz / sz / k)
            _suma_hora(dia, z, s, cb, sb, o, max(0.0, i_ - d_), min(d_, i_), i_, cz, sz, az)
        anual += dia * dias[m] / 3.6
        avanza()
    return anual


# ---------------------------------------------------------------- vista
@njit(cache=True, parallel=True)
def visible(z, f0, c0, ojo, dx, dy, blanco=0.0):
    """Qué celdas se ven desde (f0, c0) con los ojos a «ojo» metros del suelo. Rayos a todo el borde (Franklin y Ray, 1994), con curvatura de la Tierra y refracción normal (k = 0.13)."""
    h, w = z.shape
    r = np.zeros((h, w), np.uint8)
    r[f0, c0] = 1
    alto = z[f0, c0] + ojo
    n = 2 * (h + w) - 4
    for q in prange(n):
        if q < w:
            f1, c1 = 0, q
        elif q < 2 * w:
            f1, c1 = h - 1, q - w
        elif q < 2 * w + h - 2:
            f1, c1 = q - 2 * w + 1, 0
        else:
            f1, c1 = q - 2 * w - h + 3, w - 1
        pasos = max(abs(f1 - f0), abs(c1 - c0))
        peor = -1e18
        for i in range(1, pasos + 1):
            f, c = f0 + int(round((f1 - f0) * i / pasos)), c0 + int(round((c1 - c0) * i / pasos))
            if not np.isfinite(z[f, c]):
                continue
            d = math.hypot((f - f0) * dy, (c - c0) * dx)
            cae = .87 * d * d / (2 * 6371000.0)
            if (z[f, c] + blanco - cae - alto) / d >= peor:
                r[f, c] = 1
            t = (z[f, c] - cae - alto) / d
            if t > peor:
                peor = t
    return r


# ---------------------------------------------------------------- ruta
@njit(cache=True)
def _ruta(z, peso, dx, dy, ini, fin, suave, tope):
    h, w = z.shape
    n = h * w
    costo = np.full(n, np.inf)
    de = np.full(n, -1, np.int64)
    hecho = np.zeros(n, np.uint8)
    costo[ini] = 0.0
    monton = [(0.0, np.int64(ini))]
    df, dc = np.array([-1, -1, -1, 0, 0, 1, 1, 1, -2, -2, -1, -1, 1, 1, 2, 2]), np.array([-1, 0, 1, -1, 1, -1, 0, 1, -1, 1, -2, 2, -2, 2, -1, 1])      # también saltos de caballo: el trazo no se ata a 45°
    while len(monton):
        c0, i = heapq.heappop(monton)
        if hecho[i]:
            continue
        hecho[i] = 1
        if i == fin:
            break
        f, c = i // w, i % w
        for v in range(16):
            a, b = f + df[v], c + dc[v]
            if a < 0 or a >= h or b < 0 or b >= w:
                continue
            j = a * w + b
            if hecho[j] or not np.isfinite(z[a, b]):
                continue
            d = math.hypot(df[v] * dy, dc[v] * dx)
            g = abs(z[a, b] - z[f, c]) / d
            k = 1 + (g / suave) ** 2
            if g > tope:
                k *= 1 + 25 * (g - tope) / tope
            p = .5 * (peso[a, b] + peso[f, c])
            if v >= 8:                                                # el salto pasa entre dos celdas: también se pagan, o cruzaría un río sin tocarlo
                e1, e2 = int(df[v] / 2), int(dc[v] / 2)
                f1, c1 = f + e1, c + e2
                f2, c2 = f + (df[v] - e1 if abs(df[v]) == 2 else df[v]), c + (dc[v] - e2 if abs(dc[v]) == 2 else dc[v])
                if not (np.isfinite(z[f1, c1]) and np.isfinite(z[f2, c2])):
                    continue
                p = max(p, peso[f1, c1], peso[f2, c2])
            nuevo = c0 + d * k * p
            if nuevo < costo[j]:
                costo[j] = nuevo
                de[j] = i
                heapq.heappush(monton, (nuevo, np.int64(j)))
    return de, costo[fin]


def ruta(z, peso, dx, dy, ini, fin, suave=.06, tope=.15):
    """Camino de menor esfuerzo entre dos celdas (Dijkstra en 16 direcciones). «suave» es la pendiente que duplica el costo; arriba de «tope» se encarece mucho más."""
    w = z.shape[1]
    de, c = _ruta(z.astype('f8'), peso.astype('f8'), float(np.mean(dx)), float(np.mean(dy)), ini[0] * w + ini[1], fin[0] * w + fin[1], suave, tope)
    if not np.isfinite(c):
        return None
    r, i = [], fin[0] * w + fin[1]
    while i >= 0:
        r.append((i // w, i % w))
        i = de[i]
    return np.array(r[::-1])


# ---------------------------------------------------------------- presas
@njit(cache=True)
def _donantes(rec):
    n = len(rec)
    ini = np.zeros(n + 1, np.int64)
    for i in range(n):
        if rec[i] >= 0:
            ini[rec[i] + 1] += 1
    for i in range(n):
        ini[i + 1] += ini[i]
    pos, lista = ini.copy(), np.empty(ini[n], np.int64)
    for i in range(n):
        if rec[i] >= 0:
            lista[pos[rec[i]]] = i
            pos[rec[i]] += 1
    return ini, lista


@njit(cache=True)
def _vaso(z, area, ini, lista, sitio, nivel, tope):
    """Celdas aguas arriba del sitio que quedan bajo el nivel. Devuelve (celdas, m², m³)."""
    pila, r = [sitio], []
    m2 = m3 = 0.0
    w = z.shape[1]
    while len(pila):
        i = pila.pop()
        zi = z[i // w, i % w]
        r.append(i)
        a = area[i // w]
        m2 += a
        m3 += a * max(0.0, nivel - zi)
        if len(r) > tope:
            break
        for k in range(ini[i], ini[i + 1]):
            j = lista[k]
            if z[j // w, j % w] < nivel:
                pila.append(j)
    return np.array(r), m2, m3


@njit(cache=True)
def _cortina(z, f, c, uf, uc, nivel, dx, dy, largo):
    """Largo de la cortina: de una ladera a la otra, perpendicular al cauce. -1 si el valle no cierra."""
    tot = 0.0
    h, w = z.shape
    paso = math.hypot(uf * dy, uc * dx)
    for s in (-1, 1):
        k = 0.0
        while True:
            k += .5
            a, b = int(round(f + s * uf * k)), int(round(c + s * uc * k))
            if a < 0 or a >= h or b < 0 or b >= w or k * paso > largo:
                return -1.0
            if z[a, b] >= nivel:
                break
        tot += k * paso
    return tot


def presas(z, rec, acum, dx, dy, alto, cuenca_min, cuenca_max, largo_max=400.0, cuantas=10, separa=600.0, revisar=lambda: None):
    """Sitios donde un bordo de «alto» metros guarda más agua por metro cúbico de cortina (sección trapecial, taludes 2:1 y corona de 4 m)."""
    h, w = z.shape
    zz = np.where(np.isfinite(z), z, 1e9).astype('f8')
    ini, lista = _donantes(rec)
    area = np.asarray(dx, 'f8') * np.asarray(dy, 'f8')
    dxm, dym = float(np.mean(dx)), float(np.mean(dy))
    cand = np.flatnonzero((acum.ravel() >= cuenca_min) & (acum.ravel() <= cuenca_max) & (rec >= 0))
    if len(cand) > 6000:
        cand = cand[np.linspace(0, len(cand) - 1, 6000).astype(int)]
    r = []
    for q, i in enumerate(cand):
        if q % 500 == 0:
            revisar()
        j = i
        for _ in range(4):                                            # rumbo del cauce: hasta cuatro celdas aguas abajo
            j = rec[j] if rec[j] >= 0 else j
        f, c = divmod(int(i), w)
        vf, vc = (j // w - f) * dym, (j % w - c) * dxm
        n = math.hypot(vf, vc)
        if not n:
            continue
        nivel, uf, uc = zz[f, c] + alto, -vc / n / dym, vf / n / dxm  # perpendicular, en celdas por metro
        k = max(abs(uf), abs(uc))
        L = _cortina(zz, f, c, uf / k, uc / k, nivel, dxm, dym, largo_max)
        if L <= 0:
            continue
        celdas, m2, m3 = _vaso(zz, area, ini, lista, int(i), nivel, 200000)
        if len(celdas) < 4 or len(celdas) > 200000:
            continue
        cuerpo = L * alto * (4 + 2 * alto) * .6                       # el valle no es un rectángulo: 0.6 de la sección máxima
        r.append((m3 / cuerpo, f, c, L, m2, m3, cuerpo, float(acum.flat[i]), celdas))
    r.sort(key=lambda q: -q[0])
    buenos = []
    for s in r:
        if all(math.hypot((s[1] - b['fila']) * dym, (s[2] - b['col']) * dxm) > separa for b in buenos):
            buenos.append(dict(fila=s[1], col=s[2], rinde=s[0], largo_m=s[3], area_m2=s[4], volumen_m3=s[5], cuerpo_m3=s[6], cuenca_km2=s[7], celdas=s[8]))
        if len(buenos) >= cuantas:
            break
    return buenos


# ---------------------------------------------------------------- suelo y laderas
def erosividad(lluvia):
    """Factor R de la RUSLE con la lluvia anual en mm (Renard y Freimund, 1994), en MJ·mm/(ha·h·año)."""
    p = np.asarray(lluvia, 'f4')
    return np.where(p < 850, .0483 * np.maximum(p, 0) ** 1.61, 587.8 - 1.219 * p + .004105 * p ** 2)


def erodabilidad(arena, arcilla, carbono):
    """Factor K (Williams, 1995; EPIC) en unidades del SI. arena y arcilla en %, carbono en g/kg."""
    a, c = np.asarray(arena, 'f4'), np.asarray(arcilla, 'f4')
    l, co, s1 = np.maximum(100 - a - c, 1), np.asarray(carbono, 'f4') / 10, 1 - a / 100
    k = (.2 + .3 * np.exp(-.0256 * a * (1 - l / 100))) * (l / (c + l)) ** .3 * (1 - .25 * co / (co + np.exp(3.72 - 2.95 * co))) * (1 - .7 * s1 / (s1 + np.exp(-5.51 + 22.9 * s1)))
    return .1317 * k


def largo_pendiente(acum_km2, pend, dx, dy, tope_m=180.0):
    """Factor LS (Moore y Burch, 1986) con el área que drena por metro. El largo de ladera se corta en «tope_m»: más allá el agua ya va en cauce."""
    ancho = np.sqrt(np.asarray(dx) * np.asarray(dy))[:, None]
    a = np.minimum(np.maximum(acum_km2 * 1e6, ancho ** 2) / ancho, tope_m)
    return ((a / 22.13) ** .4 * (np.sin(np.radians(pend)) / .0896) ** 1.3).astype('f4')


# factor C de cobertura, valores medios de la bibliografía por clase de ESA WorldCover
FACTOR_C = {10: .003, 20: .05, 30: .04, 40: .24, 50: .01, 60: .45, 70: 0.0, 90: .003, 95: .003, 100: .05}
# qué tanto favorece el deslizamiento cada cobertura: las raíces amarran, lo desnudo y lo cortado no
FACTOR_LADERA = {10: .25, 20: .5, 30: .7, 40: .8, 50: .7, 60: 1.0, 70: .6, 90: .4, 95: .3, 100: .7}


def por_clase(cub, tabla, otro=np.nan):
    t = np.full(256, otro, 'f4')
    for k, v in tabla.items():
        t[k] = v
    return t[cub]


def deslizamiento(pend, junta, arcilla, lluvia, cobertura):
    """Susceptibilidad de 0 a 100 por combinación ponderada. La pendiente manda: sin ladera no hay deslizamiento, por mucho que llueva."""
    fp = np.interp(pend, [5, 15, 25, 35, 45, 60, 80], [0, .25, .65, 1, 1, .85, .6])
    fj = np.clip((junta - 4) / 8, 0, 1)                               # índice topográfico de humedad
    fa = np.clip((arcilla - 10) / 35, 0, 1)
    fl = np.clip(np.log(np.maximum(lluvia, 1) / 300) / math.log(10), 0, 1)
    return (100 * fp * (.35 + .65 * (.32 * fl + .28 * cobertura + .22 * fj + .18 * fa))).astype('f4')
