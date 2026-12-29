"""Las funciones que en escritorio compila numba. Aquí las hace js/nucleos.js directamente sobre la memoria del motor, sin copiar."""
from __future__ import annotations
import gml_js
import numpy as np

_p = lambda a: a.__array_interface__['data'][0]
_c = lambda a, t: np.ascontiguousarray(a, dtype=t)


def _filtrar(a, previa, bpp):
    a, previa = _c(a, 'u1'), _c(previa, 'u1')
    r = np.empty((a.shape[0], a.shape[1] + 1), 'u1')
    gml_js.filtrar(_p(a), _p(previa), _p(r), a.shape[0], a.shape[1], bpp)
    return r


def _d8(alt, dx, dy, mar):
    alt, dx, dy, mar = _c(alt, 'f8'), _c(dx, 'f8'), _c(dy, 'f8'), _c(mar, 'u1')
    h, w = alt.shape
    receptor, orden = np.full(h * w, -1, 'i4'), np.empty(h * w, 'i4')
    gml_js.d8(_p(alt), _p(dx), _p(dy), _p(mar), _p(receptor), _p(orden), h, w)
    return receptor, orden


def _acumular(receptor, orden, area):
    receptor, orden, acum = _c(receptor, 'i4'), _c(orden, 'i4'), np.array(area, 'f8')
    gml_js.acumular(_p(receptor), _p(orden), _p(acum), len(orden))
    return acum


def _aguas_arriba(receptor, orden, salida):
    receptor, orden, m = _c(receptor, 'i4'), _c(orden, 'i4'), np.zeros(len(receptor), 'u1')
    gml_js.aguas_arriba(_p(receptor), _p(orden), _p(m), len(orden), int(salida))
    return m


def _strahler(receptor, orden, cauce):
    receptor, orden, cauce, s = _c(receptor, 'i4'), _c(orden, 'i4'), _c(cauce, 'u1'), np.zeros(len(receptor), 'i2')
    gml_js.strahler(_p(receptor), _p(orden), _p(cauce), _p(s), len(orden))
    return s


def modo(a, r, f0, pf, c0, pc):
    a, q = _c(a, 'u1'), np.empty(r.shape, 'u1')
    gml_js.modo(_p(a), *a.shape, _p(q), *q.shape, f0, pf, c0, pc)
    r[:] = q
