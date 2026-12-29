"""Capa móvil del motor. Se importa antes que nada y adapta el entorno; el código de versions/1.2.2 corre sin cambios.

En el teléfono el motor vive en un Worker del navegador (Pyodide): no hay hilos, ni procesos, ni red directa, ni disco. Cada una de esas
cosas se sustituye aquí por su equivalente, y lo que tarda por la red se pide junto (cog.py) para que la parte nativa lo baje en paralelo.
"""
from __future__ import annotations
import concurrent.futures as _cf
import json
import math
import os
import shutil
import sys
import threading
import time
import types

import gml_js                                                         # lo registra js/obrero.js

INFO = json.loads(gml_js.info())
MEMORIA_MB = float(INFO.get('memoria_mb') or 4096)


# ---------------------------------------------------------------- tiempo, hilos y grupos de hilos
def _dormir(s):
    if s > 0:
        gml_js.espera(int(s * 1000))                                  # espera sin gastar batería: la hace la parte nativa


time.sleep = _dormir
pendientes: list = []


def _aplazar(self):
    pendientes.append(self)                                           # el obrero los corre después de contestar


threading.Thread.start = _aplazar


def correr_pendientes():
    while pendientes:
        pendientes.pop(0).run()


class Grupo(_cf.Executor):
    """ThreadPoolExecutor que hace el trabajo en el momento."""

    def __init__(self, *_, **__):
        pass

    def submit(self, fn, /, *a, **k):
        f = _cf.Future()
        f.set_running_or_notify_cancel()
        try:
            f.set_result(fn(*a, **k))
        except BaseException as e:
            f.set_exception(e)
        return f

    def map(self, fn, *it, timeout=None, chunksize=1):
        return map(fn, *it)

    def shutdown(self, wait=True, *, cancel_futures=False):
        pass


_cf.ThreadPoolExecutor = Grupo


# ---------------------------------------------------------------- módulos que aquí no existen
def _modulo(nombre, **cosas):
    m = types.ModuleType(nombre)
    m.__dict__.update(cosas)
    sys.modules[nombre] = m
    return m


def _njit(*a, **k):
    from . import nucleos

    def cambia(f):
        return getattr(nucleos, f.__name__, f)
    return cambia(a[0]) if a and callable(a[0]) else cambia


_modulo('numba', njit=_njit, prange=range)


class _Llavero:
    """El llavero del teléfono (Keystore en Android, Keychain en iOS) con la forma de la librería keyring."""
    priority = 5

    @staticmethod
    def get_password(servicio, cuenta):
        return gml_js.clave('leer', cuenta, '') or None

    @staticmethod
    def set_password(servicio, cuenta, valor):
        if not gml_js.clave('guardar', cuenta, valor):
            raise RuntimeError

    @staticmethod
    def delete_password(servicio, cuenta):
        gml_js.clave('borrar', cuenta, '')


class _Nadie:
    pass




class _Perezoso(types.ModuleType):
    """scipy.interpolate arrastra todo scipy.optimize (un segundo o más en un teléfono) y solo lo usa un mapa: se carga cuando se pide."""

    @staticmethod
    def RectBivariateSpline(*a, **k):
        sys.modules.pop('scipy.interpolate', None)
        from scipy.interpolate import RectBivariateSpline as R
        return R(*a, **k)


sys.modules['scipy.interpolate'] = _Perezoso('scipy.interpolate')
_k = _Llavero()
_modulo('keyring', get_keyring=lambda: _k, get_password=_k.get_password, set_password=_k.set_password, delete_password=_k.delete_password)
_modulo('keyring.backends', fail=types.SimpleNamespace(Keyring=_Nadie), null=types.SimpleNamespace(Keyring=_Nadie))

from . import red  # noqa: E402

_modulo('requests', Session=red.Sesion, get=red.obtener, RequestException=red.RequestException, ConnectionError=red.ConnectionError, Timeout=red.Timeout)

_uso = shutil.disk_usage
shutil.disk_usage = lambda p: types.SimpleNamespace(total=int(INFO.get('disco') or 0), used=0, free=int(gml_js.libre()))

from . import sistema  # noqa: E402

sistema.memoria_libre_mb = lambda: MEMORIA_MB * .4
sistema.vive = lambda pid: False

# ---------------------------------------------------------------- núcleo: red, trabajos y avance
from . import nucleo  # noqa: E402

nucleo.sesion = lambda: red.SESION
_ultimo = [0.0, 0.0]


def _avisar(t, ya=False):
    n = time.monotonic()
    if ya or n - _ultimo[0] > .2:
        _ultimo[0] = n
        gml_js.progreso(json.dumps(t.json(), ensure_ascii=False))


class Trabajo(nucleo.Trabajo):
    def __setattr__(self, k, v):
        object.__setattr__(self, k, v)
        if k in ('texto', 'mision', 'estado', 'satelite') and 'fin' in self.__dict__ and '_lock' in self.__dict__:
            _avisar(self, True)

    def revisar(self):
        n = time.monotonic()
        if n - _ultimo[1] > .3:                                       # preguntar cuesta un viaje a la parte nativa
            _ultimo[1] = n
            if gml_js.cancelado():
                self._cancelar.set()
        super().revisar()
        _avisar(self)


nucleo.Trabajo = Trabajo

# ---------------------------------------------------------------- límites según la memoria del teléfono
from . import catalogo as C  # noqa: E402

TOPE_PX = 30e6 if MEMORIA_MB > 7000 else 20e6 if MEMORIA_MB > 5000 else 10e6 if MEMORIA_MB > 3300 else 5e6
C.MAX_GLOBAL = TOPE_PX * .3
C.MAX_STL = 1.5e6
C.MAX_CLASES = 1e6 if MEMORIA_MB < 5000 else 2e6
C.MAX_AFINADO = TOPE_PX
C.MAX_TESELAS = 6000
_limite, _auto = C.limite, C._p_auto


def limite(k, caja, ancho, alto, o, libre_mb=None):
    p, porque = _limite(k, caja, ancho, alto, o, libre_mb)
    m = C._arriba((ancho * alto * 1.01 / TOPE_PX) ** .5)
    return (m, C.i18n('es lo que cabe en la memoria de este teléfono')) if m > p else (p, porque)


def _p_auto(k, ancho, alto, o):
    """Lo automático en el teléfono busca que un mapa salga en segundos: la mitad de lo que cabe."""
    p = _auto(k, ancho, alto, o)
    m = (ancho * alto / min(TOPE_PX / 2, 9e6)) ** .5
    return C._redondo(m) if m > p else p


C.limite, C._p_auto = limite, _p_auto
_plan = C.plan


def plan(area, claves, o, libre_mb=None):
    """La descarga que se anuncia cuenta teselas completas: con datos móviles importa, y en zonas chicas la cuenta por píxel se quedaba muy corta."""
    r = _plan(area, claves, o, libre_mb)
    c = C.caja_zona(area, o)
    mx, my = C.metros_grado((c[1] + c[3]) / 2)
    ancho, alto = (c[2] - c[0]) * mx, (c[3] - c[1]) * my
    tomas = 8 if (o or {}).get('metodo') == 'mediana' else 5
    for p in r:
        k, minimo = p['clave'], 0
        if k in ('inundacion', 'humedad_radar'):
            minimo = (ancho / 5120 + 1) * (alto / 5120 + 1) * .9 * 2 * 30
        elif p['mision'] == 's2':
            bandas = len(C.INDICES[k][2]) + 2 * bool(C.INDICES[k][4]) if k in C.INDICES else 3
            reduce = 2 ** max(0, int(math.log2(max(p['p'], 10) / 10)))
            lado, pesa = (10240, 1.6) if reduce == 1 else (5120 * reduce, .4)      # las versiones reducidas van en teselas de 512
            minimo = (ancho / lado + 1) * (alto / lado + 1) * pesa * bandas * tomas
        elif p['mision'] == 'dem':
            minimo = (ancho / 31000 + 1) * (alto / 31000 + 1) * 2.4
        p['descarga_mb'] = round(max(p['descarga_mb'], minimo), 1)
    return r


C.plan = plan
