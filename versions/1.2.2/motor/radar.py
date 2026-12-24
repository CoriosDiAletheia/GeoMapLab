"""Sentinel-1 corregido por terreno (gamma-0): frecuencia de inundación y humedad relativa del suelo. Ve a través de las nubes."""
from __future__ import annotations
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.ndimage import uniform_filter

from .idioma import i18n
from .nucleo import pedir_json
from .rejilla import SinArchivo, leer

_token = {'v': '', 't': 0.0}
_lock = threading.Lock()
_LECTORES = ThreadPoolExecutor(10)                                   # casi todo el tiempo es espera de red
# dB, gamma-0. Ajustado cerca de Minatitlán contra el agua de WorldCover, 14 fechas de 2026: detecta 92 % del agua y confunde 0.2 % de la tierra
VV_AGUA, VH_AGUA = -14.0, -18.0


def _firma():
    with _lock:
        if time.time() - _token['t'] > 1200:
            _token['v'] = pedir_json('https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc')['token']
            _token['t'] = time.time()
        return _token['v']


def escenas(rej, o, tope=36):
    """Fechas de una sola órbita (misma geometría de vista), repartidas en todo el periodo. [(fecha, [items])]."""
    from .fuentes import _paginar, _rango
    it = _paginar('https://planetarycomputer.microsoft.com/api/stac/v1/search', {'collections': ['sentinel-1-rtc'], 'bbox': list(rej.caja), 'datetime': _rango(o), 'limit': 200}, 2000)
    it = [i for i in it if 'vv' in i['assets'] and 'vh' in i['assets']]
    m = {int(x) for x in o.get('meses') or []}
    it = [i for i in it if not m or int(i['properties']['datetime'][5:7]) in m]
    orb = defaultdict(lambda: defaultdict(list))
    for i in it:
        orb[i['properties'].get('sat:orbit_state'), i['properties'].get('sat:relative_orbit')][i['properties']['datetime'][:10]].append(i)
    if not orb:
        raise RuntimeError(i18n('No hay tomas Sentinel-1 en ese periodo. Amplía las fechas.'))
    clave = max(orb, key=lambda k: len(orb[k]))
    f = sorted(orb[clave].items())
    if len(f) < 5:
        raise RuntimeError(i18n('Solo hay {0} fechas de radar: hacen falta 5. Amplía las fechas.', len(f)))
    if len(f) > tope:
        f = [f[round(i)] for i in np.linspace(0, len(f) - 1, tope)]
    return f, clave


def pila(rej, v, fechas, halo=2, lado=5):
    """Arreglos VV y VH en dB [fecha, fila, columna], suavizados contra el moteado."""
    g = rej.ampliada(v, halo)
    _firma()

    def uno(items):
        par = []
        for b in ('vv', 'vh'):
            a = np.full((int(g.height), int(g.width)), np.nan, 'f4')
            for i in items:
                try:
                    x = leer(f"{i['assets'][b]['href']}?{_firma()}", rej, g, nodata=-32768)
                except SinArchivo:
                    continue
                a = np.where(np.isfinite(a), a, x)
            a[~(a > 0)] = np.nan
            ok = np.isfinite(a)
            w = uniform_filter(ok.astype('f4'), lado)
            s = uniform_filter(np.where(ok, a, 0), lado)
            with np.errstate(all='ignore'):
                a = 10 * np.log10(np.where(ok & (w > .3), s / w, np.nan))
            par.append(a[halo:-halo, halo:-halo])
        return par
    p = np.array(list(_LECTORES.map(uno, [i for _, i in fechas])), 'f4')
    return p[:, 0], p[:, 1]


def frecuencia_agua(vv, vh):
    """Porcentaje de fechas con agua abierta."""
    ok = np.isfinite(vv) & np.isfinite(vh)
    n = ok.sum(0)
    with np.errstate(all='ignore'):
        return np.where(n >= 5, 100 * ((vv < VV_AGUA) & (vh < VH_AGUA) & ok).sum(0) / n, np.nan).astype('f4')


def humedad_relativa(vv):
    """Detección de cambios: 0 es lo más seco y 100 lo más húmedo que el radar vio en cada lugar. Devuelve el valor de la última fecha."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        lo, hi = np.nanpercentile(vv, [5, 95], axis=0)
    x = vv[-1]
    amp = hi - lo
    with np.errstate(all='ignore'):
        return np.where((np.isfinite(vv).sum(0) >= 5) & (amp > .8), np.clip(100 * (x - lo) / amp, 0, 100), np.nan).astype('f4')
