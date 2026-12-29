"""Rejilla en latitud/longitud (WGS 84) con tamaños de celda medidos sobre el elipsoide, y lectura de archivos COG remotos."""
from __future__ import annotations
import math
import os
import threading
import time
from collections import OrderedDict

import numpy as np
import rasterio
import rasterio.warp
from affine import Affine
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

from .idioma import i18n
from . import finura, temporal
from .nucleo import sesion

os.environ.setdefault('GDAL_DISABLE_READDIR_ON_OPEN', 'EMPTY_DIR')
os.environ.setdefault('GDAL_HTTP_MERGE_CONSECUTIVE_RANGES', 'YES')
os.environ.setdefault('GDAL_HTTP_MULTIPLEX', 'YES')
os.environ.setdefault('GDAL_HTTP_MAX_RETRY', '4')
os.environ.setdefault('GDAL_HTTP_RETRY_DELAY', '1')
os.environ.setdefault('GDAL_HTTP_TIMEOUT', '60')
os.environ.setdefault('GDAL_CACHEMAX', '128')
os.environ.setdefault('VSI_CACHE', 'FALSE')                            # guardaba hasta 25 MB por archivo y por hilo en la RAM; de eso se encarga temporal.py, en disco

_A, _F = 6378137.0, 1 / 298.257223563
_E2 = _F * (2 - _F)
BLOQUE = 1024


def metros_por_grado(lat):
    """Metros que mide un grado de longitud y uno de latitud en esa latitud (elipsoide WGS 84)."""
    f = np.radians(lat)
    k = np.sqrt(1 - _E2 * np.sin(f) ** 2)
    return np.pi / 180 * _A / k * np.cos(f), np.pi / 180 * _A * (1 - _E2) / k ** 3


class Rejilla:
    def __init__(self, oeste, sur, este, norte, p, w=None, h=None):
        if not (este > oeste and norte > sur):
            raise ValueError(i18n('La zona está vacía.'))
        self.oeste, self.sur, self.este, self.norte = map(float, (oeste, sur, este, norte))
        mx, my = metros_por_grado((sur + norte) / 2)
        self.ancho_m, self.alto_m = (este - oeste) * mx, (norte - sur) * my
        self.w = w or max(16, round(self.ancho_m / p))
        self.h = h or max(16, round(self.alto_m / p))
        self.px, self.py = (este - oeste) / self.w, (norte - sur) / self.h
        self.res = self.ancho_m / self.w                                   # metros reales por píxel en el centro
        self.transform = Affine(self.px, 0, self.oeste, 0, -self.py, self.norte)
        lats = self.norte - (np.arange(self.h) + .5) * self.py
        a, b = metros_por_grado(lats)
        self.dx, self.dy = (a * self.px).astype('f8'), (b * self.py).astype('f8')   # por fila

    @property
    def caja(self):
        return self.oeste, self.sur, self.este, self.norte

    @property
    def pixeles(self):
        return self.w * self.h

    def bloques(self, t=BLOQUE):
        for f in range(0, self.h, t):
            for c in range(0, self.w, t):
                yield Window(c, f, min(t, self.w - c), min(t, self.h - f))

    def n_bloques(self, t=BLOQUE):
        return math.ceil(self.h / t) * math.ceil(self.w / t)

    def ampliada(self, v: Window, halo: int):
        """Ventana con margen (puede salir de la rejilla) para operaciones de vecindad."""
        return Window(v.col_off - halo, v.row_off - halo, v.width + 2 * halo, v.height + 2 * halo)

    def caja_de(self, v: Window):
        o = self.oeste + v.col_off * self.px
        n = self.norte - v.row_off * self.py
        return o, n - v.height * self.py, o + v.width * self.px, n

    def transform_de(self, v: Window):
        o, _, _, n = self.caja_de(v)
        return Affine(self.px, 0, o, 0, -self.py, n)

    def filas(self, v: Window):
        lats = self.norte - (np.arange(v.height) + v.row_off + .5) * self.py
        a, b = metros_por_grado(lats)
        return a * self.px, b * self.py

    def celda(self, lat, lon):
        return int((self.norte - lat) / self.py), int((lon - self.oeste) / self.px)

    def perfil(self, bandas, dtype, nodata=None):
        return dict(driver='GTiff', width=self.w, height=self.h, count=bandas, dtype=dtype, crs='EPSG:4326', transform=self.transform, nodata=nodata,
                    tiled=True, blockxsize=512, blockysize=512, compress='deflate', predictor=3 if dtype == 'float32' else 2, BIGTIFF='IF_SAFER', NUM_THREADS='ALL_CPUS')


# ---------------------------------------------------------------- lectura remota
_loc = threading.local()
_niveles: dict[str, tuple] = {}


def _nada():
    pass


revisar = _nada                                                       # el trabajo en curso la cambia: así cancelar corta también las lecturas


class SinArchivo(Exception):
    pass


def _no_existe(url):
    if '//' not in url:
        return not os.path.exists(url)
    try:
        return sesion().head(url, timeout=20, allow_redirects=True).status_code in (403, 404)
    except OSError:
        return False


# Servidores que a ratos dejan colgada la conexión. Se les pide directo, con esperas cortas y sin volver a empezar: si no se puede, se dice pronto.
IMPACIENTES = {'os.zhdk.cloud.switch.ch'}
PRISA = {'GDAL_HTTP_CONNECTTIMEOUT': '5', 'GDAL_HTTP_TIMEOUT': '6', 'GDAL_HTTP_MAX_RETRY': '4', 'GDAL_HTTP_RETRY_DELAY': '0.3'}


def _abrir(url, nivel):
    prisa = '//' in url and url.split('/')[2] in IMPACIENTES
    if not hasattr(_loc, 'ds'):
        _loc.ds = OrderedDict()
    aqui = url if prisa else temporal.local(url)
    k = (aqui, nivel)
    if k in _loc.ds:
        _loc.ds.move_to_end(k)
        return _loc.ds[k]
    for intento in range(1 if prisa else 4):
        u = aqui if not intento else aqui + ('&' if '?' in aqui else '?') + f'intento={intento}'   # GDAL recuerda los fallos por dirección
        try:
            d = rasterio.open(u) if nivel < 0 else rasterio.open(u, overview_level=nivel)
            break
        except rasterio.errors.RasterioIOError as e:
            # GDAL dice «no existe» también cuando falla la red: se le pregunta al servidor antes de darlo por inexistente
            if not prisa and _no_existe(url):
                raise SinArchivo(url) from e
            if prisa or intento == 3:
                raise RuntimeError(i18n('No pude leer {0}. Revisa la conexión y vuelve a intentarlo.', url.split("/")[2] if "//" in url else url)) from e
            time.sleep(1 + 2 * intento)
    _loc.ds[k] = d
    while len(_loc.ds) > 24:
        _loc.ds.popitem(last=False)[1].close()
    return d


def cerrar_archivos():
    for d in getattr(_loc, 'ds', {}).values():
        d.close()
    _loc.ds = OrderedDict()


def _nivel_para(url, metros):
    """El nivel reducido más grueso que todavía es igual o más fino que el píxel pedido: evita bajar de más y el efecto escalera."""
    if url not in _niveles:
        d = _abrir(url, -1)
        r = abs(d.transform.a) * (metros_por_grado((d.bounds.top + d.bounds.bottom) / 2)[1] if d.crs.is_geographic else 1)
        _niveles[url] = (r, d.overviews(1))
    r, ov = _niveles[url]
    n = -1
    for i, f in enumerate(ov):
        if r * f <= metros * 1.05:
            n = i
    return n


SUAVE = True                                                          # False = «píxeles originales»: al pedir más finura se ven tal cual


def posiciones(d, rej: Rejilla, v: Window):
    """Fila y columna de «d» que caen en el centro de cada píxel pedido. Dos vectores si comparten proyección; si no, dos matrices."""
    h, w = int(v.height), int(v.width)
    T = d.transform
    x = rej.oeste + (v.col_off + np.arange(w) + .5) * rej.px
    y = rej.norte - (v.row_off + np.arange(h) + .5) * rej.py
    if d.crs.is_geographic:
        return (y - T.f) / T.e - .5, (x - T.c) / T.a - .5
    # la proyección es muy suave: se calcula en una malla de nodos y se interpola (error de milímetros)
    nf, nc = np.unique(np.r_[np.arange(0, h, 48), h - 1]), np.unique(np.r_[np.arange(0, w, 48), w - 1])
    X, Y = np.meshgrid(x[nc], y[nf])
    a, b = rasterio.warp.transform('EPSG:4326', d.crs, X.ravel(), Y.ravel())
    f, k = (np.array(b) - T.f) / T.e - .5, (np.array(a) - T.c) / T.a - .5

    def llena(q):
        q = q.reshape(X.shape)
        m = np.stack([np.interp(np.arange(w), nc, fila) for fila in q])
        i = np.clip(np.searchsorted(nf, np.arange(h), 'right') - 1, 0, max(len(nf) - 2, 0))
        if len(nf) == 1:
            return m.repeat(h, 0)
        t = ((np.arange(h) - nf[i]) / (nf[i + 1] - nf[i]))[:, None]
        return m[i] * (1 - t) + m[i + 1] * t
    return llena(f), llena(k)


def recorte(d, fila, col, margen=finura.MARGEN):
    """Ventana del archivo que cubre esas posiciones, o None si caen fuera."""
    f0, f1 = max(0, int(math.floor(fila.min())) - margen), min(d.height, int(math.ceil(fila.max())) + margen + 1)
    c0, c1 = max(0, int(math.floor(col.min())) - margen), min(d.width, int(math.ceil(col.max())) + margen + 1)
    return Window(c0, f0, c1 - c0, f1 - f0) if f1 > f0 and c1 > c0 else None


def conviene_afinar(url, rej):
    """¿Se pide una malla más fina que el dato?"""
    _nivel_para(url, rej.res)
    return rej.res < _niveles[url][0] * .8


def leer(url, rej: Rejilla, v: Window, *, remuestreo=Resampling.bilinear, nodata=None, dtype='float32', vacio=np.nan):
    """Lee la ventana de la rejilla desde un COG, reproyectando si hace falta. Devuelve la matriz con «vacio» donde no hay dato."""
    revisar()
    d = _abrir(url, _nivel_para(url, rej.res))
    nd = nodata if nodata is not None else d.nodata
    if nd is None:
        raise ValueError(i18n('Fuente sin valor de «sin dato»: fuera de su orilla se leería como cero.'))
    if remuestreo in (Resampling.bilinear, Resampling.cubic) and conviene_afinar(url, rej):
        if not SUAVE:
            remuestreo = Resampling.nearest
        elif np.issubdtype(np.dtype(dtype), np.floating):
            f, k = posiciones(d, rej, v)
            q = recorte(d, f, k)
            if q is None:
                return np.full((int(v.height), int(v.width)), vacio, dtype)
            a = d.read(1, window=q, masked=True).astype('f4').filled(np.nan)
            if not np.isnan(nd):
                a[a == nd] = np.nan
            a = finura.continuo(a, f - q.row_off, k - q.col_off)
            return a.astype(dtype) if np.isnan(vacio) else np.where(np.isfinite(a), a, vacio).astype(dtype)
    with WarpedVRT(d, crs='EPSG:4326', transform=rej.transform_de(v), width=int(v.width), height=int(v.height), resampling=remuestreo,
                   src_nodata=nd, add_alpha=False, nodata=nd) as w:
        a = w.read(1, masked=True)
    return a.astype(dtype).filled(vacio) if np.issubdtype(np.dtype(dtype), np.floating) else a.filled(vacio).astype(dtype)
