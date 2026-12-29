"""Análisis del relieve. Las matrices van con la fila 0 al norte; dx puede variar por fila (celdas geográficas)."""
from __future__ import annotations
from .idioma import i18n
import heapq
import math

import numpy as np
from numba import njit, prange
from scipy.ndimage import binary_dilation, binary_erosion, gaussian_filter, label, sobel


def pendiente_orientacion(z, dx, dy):
    """Horn (1981). z trae un margen de 1 celda; dx y dy son por fila de la salida. Pendiente en grados, orientación hacia donde baja (0 = norte)."""
    e = (z[:-2, 2:] + 2 * z[1:-1, 2:] + z[2:, 2:] - z[:-2, :-2] - 2 * z[1:-1, :-2] - z[2:, :-2]) / (8 * np.asarray(dx)[:, None])
    s = (z[2:, :-2] + 2 * z[2:, 1:-1] + z[2:, 2:] - z[:-2, :-2] - 2 * z[:-2, 1:-1] - z[:-2, 2:]) / (8 * np.asarray(dy)[:, None])
    pend = np.degrees(np.arctan(np.hypot(e, s)))
    ori = (np.degrees(np.arctan2(-e, s)) + 360) % 360
    return pend.astype('f4'), ori.astype('f4')


def sombreado(z, dx, dy, azimut=315, altura=45, exageracion=1.0):
    pend, ori = pendiente_orientacion(z * exageracion if exageracion != 1 else z, dx, dy)
    p, a = np.radians(pend), math.radians(altura)
    return np.clip(math.sin(a) * np.cos(p) + math.cos(a) * np.sin(p) * np.cos(np.radians(azimut - ori)), 0, 1).astype('f4')


def con_margen(z):
    """Repite el borde una celda, para derivar también en la orilla."""
    return np.pad(z, 1, mode='edge')


# ------------------------------------------------------------------ agua
@njit(cache=True)
def _d8(alt, dx, dy, mar):
    """Inundación por prioridad desde los bordes (Barnes et al., 2014) con dirección D8 de máxima pendiente. receptor = -1 en la salida."""
    h, w = alt.shape
    n = h * w
    receptor = np.full(n, -1, np.int64)
    orden = np.empty(n, np.int64)
    visto = np.zeros(n, np.uint8)
    sale = np.zeros(n, np.uint8)
    df = np.array([-1, -1, -1, 0, 0, 1, 1, 1])
    dc = np.array([-1, 0, 1, -1, 1, -1, 0, 1])
    monton = [(0.0, np.int64(0), np.int64(0))]
    monton.pop()
    turno = 0                                                   # desempata por llegada: el receptor siempre sale antes que quien drena en él
    for f in range(h):
        for c in range(w):
            i = f * w + c
            if f == 0 or c == 0 or f == h - 1 or c == w - 1 or mar[f, c]:
                visto[i] = 1
                sale[i] = 1
                turno += 1
                heapq.heappush(monton, (float(alt[f, c]), np.int64(turno), np.int64(i)))
    k = 0
    while len(monton):
        clave, _, i = heapq.heappop(monton)
        orden[k] = i
        k += 1
        f, c = i // w, i % w
        for v in range(8):
            nf, nc = f + df[v], c + dc[v]
            if nf < 0 or nf >= h or nc < 0 or nc >= w:
                continue
            j = nf * w + nc
            if visto[j]:
                continue
            visto[j] = 1
            zj = alt[nf, nc]
            mejor, destino = 0.0, i
            for u in range(8):
                a, b = nf + df[u], nc + dc[u]
                if a < 0 or a >= h or b < 0 or b >= w:
                    continue
                m = a * w + b
                if not sale[m]:
                    continue
                baja = (zj - alt[a, b]) / math.hypot(df[u] * dy[nf], dc[u] * dx[nf])
                if baja > mejor:
                    mejor, destino = baja, m
            receptor[j] = destino
            sale[j] = 1
            turno += 1
            heapq.heappush(monton, (max(float(zj), clave), np.int64(turno), np.int64(j)))
    return receptor, orden


@njit(cache=True)
def _acumular(receptor, orden, area):
    """Suma el área aguas arriba. El orden de inundación garantiza que cada celda va después de su receptor."""
    acum = area.copy()
    for k in range(len(orden) - 1, -1, -1):
        i = orden[k]
        r = receptor[i]
        if r >= 0:
            acum[r] += acum[i]
    return acum


@njit(cache=True)
def _aguas_arriba(receptor, orden, salida):
    m = np.zeros(len(receptor), np.uint8)
    m[salida] = 1
    for k in range(len(orden)):
        r = receptor[orden[k]]
        if r >= 0 and m[r]:
            m[orden[k]] = 1
    return m


def flujo(z, dx, dy):
    """Devuelve receptor, orden y área drenada en km². Las celdas sin dato (mar) son salidas."""
    mar = ~np.isfinite(z)
    base = float(np.nanmin(z)) if (~mar).any() else 0.0
    alt = np.where(mar, base - 1, z).astype('f8')
    dx, dy = np.asarray(dx, 'f8'), np.asarray(dy, 'f8')
    receptor, orden = _d8(alt, dx, dy, mar)
    area = np.repeat(dx * dy / 1e6, z.shape[1])
    area[mar.ravel()] = 0
    return receptor, orden, _acumular(receptor, orden, area).reshape(z.shape)


def cuenca(receptor, orden, acum, fila, columna, radio=4):
    """Cuenca que drena al cauce más cercano a la celda (busca la mayor acumulación a «radio» celdas)."""
    h, w = acum.shape
    f0, f1, c0, c1 = max(fila - radio, 0), min(fila + radio + 1, h), max(columna - radio, 0), min(columna + radio + 1, w)
    v = acum[f0:f1, c0:c1]
    a, b = np.unravel_index(np.argmax(v), v.shape)
    sf, sc = f0 + a, c0 + b
    m = _aguas_arriba(receptor, orden, sf * w + sc).reshape(h, w).astype(bool)
    toca = bool(m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any())
    return m, (int(sf), int(sc)), toca


@njit(cache=True)
def _strahler(receptor, orden, cauce):
    n = len(receptor)
    mayor = np.zeros(n, np.int16)
    veces = np.zeros(n, np.int16)
    s = np.zeros(n, np.int16)
    for k in range(n - 1, -1, -1):
        i = orden[k]
        if not cauce[i]:
            continue
        s[i] = 1 if mayor[i] == 0 else (mayor[i] + 1 if veces[i] > 1 else mayor[i])
        r = receptor[i]
        if r >= 0 and cauce[r]:
            if s[i] > mayor[r]:
                mayor[r], veces[r] = s[i], 1
            elif s[i] == mayor[r]:
                veces[r] += 1
    return s


def red_drenaje(receptor, orden, acum, umbral_km2):
    """Tramos de cauce: listas de celdas desde cada nacimiento o confluencia hasta la siguiente, con su orden de Strahler."""
    h, w = acum.shape
    cauce = (acum >= umbral_km2).ravel()
    s = _strahler(receptor, orden, cauce)
    idx = np.flatnonzero(cauce)
    rec = receptor[idx]
    ok = rec >= 0
    entran = np.bincount(rec[ok], minlength=h * w)
    tramos = []
    for i in idx[(entran[idx] != 1)]:                              # nacimientos (0) y confluencias (2 o más)
        celdas = [i]
        j = receptor[i]
        while j >= 0 and cauce[j]:
            celdas.append(j)
            if entran[j] != 1:
                break
            j = receptor[j]
        if len(celdas) > 1:
            c = np.array(celdas)
            tramos.append((np.c_[c // w, c % w], int(s[i]), float(acum.flat[celdas[-2]])))
    return tramos


def humedad_topografica(acum_km2, pend, dx, dy):
    """TWI = ln(a / tan β), con a = área drenada por metro de contorno (Beven y Kirkby, 1979)."""
    ancho = np.sqrt(np.asarray(dx) * np.asarray(dy))[:, None]
    a = np.maximum(acum_km2 * 1e6, ancho ** 2) / ancho
    return np.log(a / np.maximum(np.tan(np.radians(pend)), .001)).astype('f4')


def rugosidad(z):
    """TRI de Riley (1999): raíz de la suma de diferencias al cuadrado con las 8 vecinas. z con margen de 1."""
    c = z[1:-1, 1:-1]
    s = np.zeros_like(c)
    for f in (0, 1, 2):
        for k in (0, 1, 2):
            if f != 1 or k != 1:
                s += (z[f:z.shape[0] - 2 + f, k:z.shape[1] - 2 + k] - c) ** 2
    return np.sqrt(s).astype('f4')


# ------------------------------------------------------------------ estructuras
def lineamientos(z, dx, dy, largo_min_m=300.0):
    """Candidatos a lineamiento: bordes alargados y rectos del sombreado desde cuatro azimuts. Extremos en (fila, columna)."""
    dxm, dym = float(np.mean(dx)), float(np.mean(dy))
    suave = gaussian_filter(np.nan_to_num(z, nan=float(np.nanmean(z))), 1.2)
    bordes = np.zeros(z.shape, bool)
    for az in (0, 45, 90, 135):
        s = sombreado(con_margen(suave), dx, dy, az, 35)
        fuerza = np.hypot(sobel(s, 0), sobel(s, 1))
        bordes |= fuerza > np.percentile(fuerza[::max(1, fuerza.shape[0] // 1500), ::max(1, fuerza.shape[1] // 1500)], 93)
    bordes &= ~binary_erosion(bordes)
    et, n = label(binary_dilation(bordes), structure=np.ones((3, 3)))
    if not n:
        return []
    f, c = np.nonzero(et)
    e = et[f, c]
    x, y = c * dxm, -f * dym
    k = np.bincount(e, minlength=n + 1).astype('f8')
    k[k == 0] = 1
    mx, my = np.bincount(e, x, n + 1) / k, np.bincount(e, y, n + 1) / k
    ux, uy = x - mx[e], y - my[e]
    sxx, syy, sxy = (np.bincount(e, q, n + 1) / k for q in (ux * ux, uy * uy, ux * uy))
    raiz = np.sqrt(((sxx - syy) / 2) ** 2 + sxy ** 2)
    l1, l2 = (sxx + syy) / 2 + raiz, (sxx + syy) / 2 - raiz
    ang = .5 * np.arctan2(2 * sxy, sxx - syy)
    vx, vy = np.cos(ang), np.sin(ang)
    t = ux * vx[e] + uy * vy[e]
    tmin, tmax = np.full(n + 1, np.inf), np.full(n + 1, -np.inf)
    np.minimum.at(tmin, e, t)
    np.maximum.at(tmax, e, t)
    salida = []
    with np.errstate(divide='ignore', invalid='ignore'):
        buenos = np.flatnonzero((k >= 12) & (l2 > 0) & (np.sqrt(l1 / l2) >= 4) & (tmax - tmin >= largo_min_m))
    for i in buenos:
        if i == 0:
            continue
        ext = [(-(my[i] + vy[i] * q) / dym, (mx[i] + vx[i] * q) / dxm) for q in (tmin[i], tmax[i])]
        salida.append({'extremos': ext, 'largo_m': float(tmax[i] - tmin[i]), 'azimut': math.degrees(math.atan2(vx[i], vy[i])) % 180})
    return sorted(salida, key=lambda q: -q['largo_m'])


def volumen(z, dentro, dx, dy):
    """Volumen sobre y bajo el plano ajustado al contorno del polígono."""
    borde = dentro & ~binary_erosion(dentro) & np.isfinite(z)
    f, c = np.nonzero(borde)
    if len(f) < 3:
        raise ValueError(i18n('El polígono es más pequeño que unas pocas celdas del relieve.'))
    dxm, dym = float(np.mean(dx)), float(np.mean(dy))
    A = np.c_[c * dxm, f * dym, np.ones(len(f))]
    k = np.linalg.lstsq(A, z[f, c], rcond=None)[0]
    ff, cc = np.nonzero(dentro & np.isfinite(z))
    dif = z[ff, cc] - (k[0] * cc * dxm + k[1] * ff * dym + k[2])
    cel = (np.asarray(dx) * np.asarray(dy))[ff]
    return {'area_m2': float(cel.sum()), 'sobre_m3': float((dif * cel)[dif > 0].sum()), 'bajo_m3': float(-(dif * cel)[dif < 0].sum())}


def stl(z, dx, dy, exageracion=1.5, tamano_mm=150.0, base_mm=3.0):
    """STL binario cerrado (superficie, paredes y base)."""
    h, w = z.shape
    dxm, dym = float(np.mean(dx)), float(np.mean(dy))
    zmin = float(np.nanmin(z))
    k = tamano_mm / max((w - 1) * dxm, (h - 1) * dym)
    alto = base_mm + (np.nan_to_num(z, nan=zmin) - zmin) * k * exageracion
    X, Y = np.meshgrid(np.arange(w) * dxm * k, (h - 1 - np.arange(h)) * dym * k)
    sup = np.stack([X, Y, alto], -1).astype('f4')
    inf = np.stack([X, Y, np.zeros_like(X)], -1).astype('f4')

    def caras(a, b, c, d):                                         # a-b arriba, c-d abajo; dos triángulos por celda
        return np.concatenate([np.stack([a, c, b], -2).reshape(-1, 3, 3), np.stack([b, c, d], -2).reshape(-1, 3, 3)])
    t = [caras(sup[:-1, :-1], sup[:-1, 1:], sup[1:, :-1], sup[1:, 1:]), caras(inf[:-1, 1:], inf[:-1, :-1], inf[1:, 1:], inf[1:, :-1])]
    t += [caras(sup[0, 1:], sup[0, :-1], inf[0, 1:], inf[0, :-1]), caras(sup[-1, :-1], sup[-1, 1:], inf[-1, :-1], inf[-1, 1:])]
    t += [caras(sup[:-1, 0], sup[1:, 0], inf[:-1, 0], inf[1:, 0]), caras(sup[1:, -1], sup[:-1, -1], inf[1:, -1], inf[:-1, -1])]
    v = np.concatenate(t)
    nrm = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    largo = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.divide(nrm, largo, out=np.zeros_like(nrm), where=largo > 0)
    reg = np.zeros(len(v), dtype=[('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])
    reg['n'], reg['v'] = nrm, v
    return b'GeoMapLab'.ljust(80, b' ') + np.uint32(len(v)).tobytes() + reg.tobytes()
