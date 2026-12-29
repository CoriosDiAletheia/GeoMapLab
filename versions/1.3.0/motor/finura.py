"""Afinado: cómo se vería un dato grueso en una malla más fina, sin escalones y sin inventar mediciones.

Continuos: spline cúbico sobre valores corregidos para que el promedio dentro de cada píxel original siga siendo el que midió el satélite.
Clases: se suaviza la pertenencia de cada clase y gana la mayor, así el borde queda curvo en vez de dentado.
Bandas de 20 m de Sentinel-2: las de 10 m del mismo instante dicen dónde están los bordes (regresión más residuo, como ATPRK; Wang y otros, 2016).
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import binary_dilation, binary_opening, distance_transform_edt, gaussian_filter, laplace, map_coordinates, maximum_filter, minimum_filter, spline_filter, uniform_filter

MARGEN = 10                                                           # celdas alrededor: el spline olvida lo que pasa a más de unas 10


def rellenar(a, ok):
    """Pone en cada hueco el valor válido más cercano, solo para que el spline no se rompa en la orilla."""
    if ok.all():
        return a
    i = distance_transform_edt(~ok, return_distances=False, return_indices=True)
    return a[tuple(i)]


def _pesos(x, n):
    """Índices y pesos del B-spline cúbico para posiciones x (0 es el centro de la primera celda), con borde en espejo."""
    x = np.clip(np.asarray(x, 'f8'), 0, n - 1)
    i = np.floor(x).astype('i8')
    t = x - i
    w = np.stack([(1 - t) ** 3 / 6, (3 * t ** 3 - 6 * t ** 2 + 4) / 6, (-3 * t ** 3 + 3 * t ** 2 + 3 * t + 1) / 6, t ** 3 / 6])
    k = np.stack([i - 1, i, i + 1, i + 2])
    if n == 1:
        return np.zeros_like(k), w
    p = 2 * (n - 1)
    k = np.abs(k) % p
    return np.where(k >= n, p - k, k), w


def _lineal(x, n):
    x = np.clip(np.asarray(x, 'f8'), 0, n - 1)
    i = np.minimum(np.floor(x).astype('i8'), max(n - 2, 0))
    t = x - i
    return np.stack([i, np.minimum(i + 1, n - 1)]), np.stack([1 - t, t])


def _separable(c, pf, pc):
    """Evalúa en la malla filas × columnas: primero un eje y luego el otro."""
    (kf, wf), (kc, wc) = pf, pc
    m = sum(c[kf[j]] * wf[j][:, None].astype('f4') for j in range(len(kf)))
    m = np.ascontiguousarray(m)
    return sum(m[:, kc[j]] * wc[j].astype('f4') for j in range(len(kc)))


def _evaluador(forma, fila, col):
    """Devuelve (cúbico, lineal): dos funciones que muestrean una matriz de esa forma en las posiciones pedidas."""
    if fila.ndim == 1:
        pf, pc, lf, lc = _pesos(fila, forma[0]), _pesos(col, forma[1]), _lineal(fila, forma[0]), _lineal(col, forma[1])
        return (lambda c: _separable(c, pf, pc)), (lambda c: _separable(c, lf, lc))
    p = np.stack([fila, col])
    return (lambda c: map_coordinates(c, p, order=3, prefilter=False, mode='mirror', output='f4')), (lambda c: map_coordinates(c, p, order=1, mode='nearest', output='f4'))


def _fuera(forma, fila, col):
    f, c = (fila < -.5) | (fila > forma[0] - .5), (col < -.5) | (col > forma[1] - .5)
    return f[:, None] | c[None] if fila.ndim == 1 else f | c


def continuo(a, fila, col, promedio=True, rebote=.15):
    """Muestrea «a» (NaN = sin dato) en posiciones fraccionarias. fila y col: dos vectores (malla recta) o dos matrices."""
    a = np.asarray(a, 'f4')
    ok = np.isfinite(a)
    fuera = _fuera(a.shape, fila, col)
    if not ok.any():
        return np.full(fuera.shape, np.nan, 'f4')
    z = rellenar(a, ok)
    cubico, lineal = _evaluador(a.shape, fila, col)
    lo, hi = minimum_filter(z, 3, mode='nearest'), maximum_filter(z, 3, mode='nearest')
    q = z - laplace(z, mode='nearest') / 24 if promedio else z        # valor en el centro que da ese promedio en toda la celda (segundo orden)
    r = cubico(spline_filter(q, order=3, mode='mirror', output='f4') if min(a.shape) > 1 else q)
    holgura = rebote * (hi - lo)
    np.clip(r, lineal(lo - holgura), lineal(hi + holgura), out=r)      # sin rebotes junto a los saltos bruscos
    if not ok.all():
        r[lineal(ok.astype('f4')) < .5] = np.nan
    r[fuera] = np.nan
    return r.astype('f4')


def _pertenencia(m, delgado):
    """Suaviza una máscara: más donde el rasgo es ancho, apenas donde es delgado (un arroyo de un píxel no debe borrarse)."""
    m = m.astype('f4')
    return np.where(delgado, gaussian_filter(m, .55, mode='nearest'), gaussian_filter(m, .95, mode='nearest'))


_CRUZ = np.ones((3, 3), bool)


def _delgados(a, u):
    d = np.zeros(a.shape, bool)
    for c in u:
        m = np.pad(a == c, 2, mode='edge')
        d |= (m & ~binary_opening(m, _CRUZ))[2:-2, 2:-2]
    return binary_dilation(d, _CRUZ)


def clases(a, fila, col, vacio=0):
    """Lo mismo para mapas por clases. No mezcla códigos: decide qué clase manda en cada punto."""
    a = np.asarray(a)
    fuera = _fuera(a.shape, fila, col)
    u = np.unique(a)
    if len(u) == 1:
        return np.where(fuera, vacio, u[0]).astype(a.dtype)
    cubico, _ = _evaluador(a.shape, fila, col)
    delgado = _delgados(a, u)
    mejor = np.full(fuera.shape, -np.inf, 'f4')
    r = np.full(fuera.shape, vacio, a.dtype)
    for c in u:
        p = _pertenencia(a == c, delgado)
        p = cubico(spline_filter(p, order=3, mode='mirror', output='f4') if min(a.shape) > 1 else p)
        gana = p > mejor
        mejor[gana] = p[gana]
        r[gana] = c
    r[fuera] = vacio
    return r


def parte_de(a, conjunto, fila, col):
    """Máscara de borde suave: True donde manda alguna de las clases del conjunto."""
    m = np.isin(a, conjunto)
    if m.all() or not m.any():
        return np.broadcast_to(m.flat[0], _fuera(a.shape, fila, col).shape).copy()
    cubico, _ = _evaluador(a.shape, fila, col)
    return cubico(spline_filter(_pertenencia(m, _delgados(m, (False, True))), order=3, mode='mirror', output='f4')) > .5


def a_la_mitad(x):
    """Promedio de cada grupo de 2 × 2."""
    return (x[..., ::2, ::2] + x[..., 1::2, ::2] + x[..., ::2, 1::2] + x[..., 1::2, 1::2]) / 4


def ajustar(y, g):
    """Regresión de una banda gruesa sobre las finas ya promediadas. Devuelve (coeficientes, R²)."""
    ok = np.isfinite(y) & np.isfinite(g).all(0)
    if ok.sum() < 200:
        return None, 0.0
    A, b = np.c_[g[:, ok].T, np.ones(int(ok.sum()))].astype('f8'), y[ok].astype('f8')
    if len(b) > 60000:
        s = slice(None, None, len(b) // 60000 + 1)
        A, b = A[s], b[s]
    k = np.linalg.lstsq(A, b, rcond=None)[0]
    for _ in range(2):                                                # una segunda vuelta sin lo que no encaja: nubes, agua brillante
        e = np.abs(A @ k - b)
        t = e <= max(3 * float(np.median(e)), 1e-6)
        if t.sum() < 200:
            break
        k = np.linalg.lstsq(A[t], b[t], rcond=None)[0]
    e = A @ k - b
    v = float(((b - b.mean()) ** 2).sum())
    return k.astype('f4'), 1 - float((e ** 2).sum()) / v if v > 0 else 0.0


def _parecido(a, b, lado=5):
    """Correlación al cuadrado entre dos imágenes alrededor de cada celda: cerca de 1 en un borde que ven las dos, cerca de 0 en puro ruido."""
    m = lambda x: uniform_filter(x, lado, mode='nearest')
    ma, mb = m(a), m(b)
    va, vb = m(a * a) - ma * ma, m(b * b) - mb * mb
    with np.errstate(all='ignore'):
        r = (m(a * b) - ma * mb) / np.sqrt(np.maximum(va, 0) * np.maximum(vb, 0))
    return np.where(np.isfinite(r) & (r > 0), np.minimum(r, 1) ** 2, 0).astype('f4')


def afinar(y, g, k):
    """Banda de 20 m en la malla de 10 m. y: h × w; g: bandas de 10 m, n × 2h × 2w. Al promediarla de vuelta da la original.

    El detalle de las bandas finas entra solo donde la banda gruesa las sigue de cerca; en lo parejo manda la interpolación suave.
    """
    ok = np.isfinite(y) & np.isfinite(a_la_mitad(g)).all(0)
    h, w = y.shape
    f, c = (np.arange(2 * h) + .5) / 2 - .5, (np.arange(2 * w) + .5) / 2 - .5
    if not ok.any():
        return np.full((2 * h, 2 * w), np.nan, 'f4')
    y = rellenar(np.where(ok, y, 0), ok)
    malo = ~np.isfinite(g).all(0)
    s = np.tensordot(k[:-1], np.where(malo, 0, g), 1) + k[-1]
    s = np.where(malo, continuo(y, f, c), s)
    s20 = a_la_mitad(s)
    peso = np.clip((_parecido(s20, y) - .55) / .3, 0, 1)
    x = continuo(y, f, c) + np.clip(continuo(peso, f, c), 0, 1) * (s - continuo(s20, f, c))
    for _ in range(2):
        x += continuo(y - a_la_mitad(x), f, c)                        # cuadra con lo medido
    x[~ok.repeat(2, 0).repeat(2, 1)] = np.nan
    return np.maximum(x, 0).astype('f4')
