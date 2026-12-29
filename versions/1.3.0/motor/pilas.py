"""Percentiles por píxel a través de muchas fechas. numpy.nanpercentile tarda minutos por bloque y no suelta el candado de Python; esto hace lo mismo compilado."""
from __future__ import annotations
import numpy as np
from numba import njit


@njit(cache=True, nogil=True)
def _percentiles(a, q, r):
    n, h, w = a.shape
    v = np.empty(n, a.dtype)
    for f in range(h):
        for c in range(w):
            k = 0
            for i in range(n):                                        # inserción ordenada: son pocas fechas y casi siempre basta
                x = a[i, f, c]
                if np.isnan(x):
                    continue
                j = k
                while j > 0 and v[j - 1] > x:
                    v[j] = v[j - 1]
                    j -= 1
                v[j] = x
                k += 1
            for m in range(len(q)):
                if not k:
                    r[m, f, c] = np.nan
                    continue
                p = (k - 1) * q[m]
                b = int(p)
                r[m, f, c] = v[b] if b + 1 >= k else v[b] + (v[b + 1] - v[b]) * (p - b)


def percentiles(a, qs):
    """Como np.nanpercentile(a, qs, axis=0) con interpolación lineal. a: [fecha, fila, columna]."""
    a = np.ascontiguousarray(a, 'f4')
    r = np.empty((len(qs), *a.shape[1:]), 'f4')
    _percentiles(a, np.asarray(qs, 'f8') / 100, r)
    return r


def mediana(a):
    return percentiles(a, [50])[0]
