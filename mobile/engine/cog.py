"""Lector de GeoTIFF por teselas. Baja solo lo que hace falta, todo junto, y lo descomprime con zlib (este GDAL no trae Deflate)."""
from __future__ import annotations
import os
import struct
import zlib
from collections import OrderedDict

import numpy as np
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.windows import Window

from . import red

CABEZA = 32768
_TAM = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
_FMT = {1: 'B', 3: 'H', 4: 'I', 6: 'b', 8: 'h', 9: 'i', 11: 'f', 12: 'd', 13: 'I', 16: 'Q', 17: 'q', 18: 'Q'}
_CAJON = 64 << 20                                                     # teselas comprimidas que se recuerdan
_teselas: OrderedDict = OrderedDict()
_ocupa = 0
_abiertos: OrderedDict = OrderedDict()


class NoExiste(Exception):
    pass


class Tropiezo(OSError):
    pass


class _Falta(Exception):
    def __init__(self, a, b):
        self.a, self.b = a, b


def limpiar():
    global _ocupa
    _teselas.clear()
    _abiertos.clear()
    _ocupa = 0


def _guarda(k, b):
    global _ocupa
    _teselas[k] = b
    _ocupa += len(b)
    while _ocupa > _CAJON and len(_teselas) > 1:
        _ocupa -= len(_teselas.popitem(last=False)[1])


def _baja(piezas):
    """[(url, a, b)] con reintento de lo que falle. Devuelve los bytes en orden."""
    r = [None] * len(piezas)
    falta = list(range(len(piezas)))
    for intento in range(4):
        otra = []
        for i, (cod, x, total) in zip(falta, red.lote([piezas[i] for i in falta])):
            u, a, b = piezas[i]
            if cod in (403, 404, 410):
                raise NoExiste(u)
            if cod == 200 and a:
                x = x[a:b + 1]
            if cod in (200, 206) and (len(x) == b - a + 1 or total > a and b >= total - 1 and len(x) == total - a or a == 0 and x and b == CABEZA - 1):
                r[i] = x
            else:
                otra.append(i)
        falta = otra
        if not falta:
            return r
        if red.gml_js.cancelado():
            break
        red.time.sleep(.6 + 1.5 * intento)
    raise Tropiezo(piezas[falta[0]][0].split('/')[2])


class _Nivel:
    __slots__ = ('w', 'h', 'tw', 'th', 'comp', 'pred', 'dtype', 'spp', 'planar', 'off', 'cnt', 'nx', 'ny')


class Cog:
    def __init__(self, url, cabeza=None):
        self.url, self.clave = url, url.split('?')[0]
        self.local = '//' not in url
        self.trozos = {}
        if self.local:
            self.f = open(url, 'rb')
            self.trozos[0] = self.f.read(CABEZA)
        else:
            self.trozos[0] = cabeza if cabeza is not None else _baja([(url, 0, CABEZA - 1)])[0]
        while True:
            try:
                self._leer()
                break
            except _Falta as e:
                self.trozos[e.a] = self._rango(e.a, e.b)

    def _rango(self, a, b):
        if self.local:
            self.f.seek(a)
            return self.f.read(b - a + 1)
        return _baja([(self.url, a, b)])[0]

    def _b(self, a, n):
        for o, t in self.trozos.items():
            if o <= a and a + n <= o + len(t):
                return t[a - o:a - o + n]
        raise _Falta(a, a + max(n, 4096) - 1) if not self.local else _Falta(a, a + n - 1)

    def _leer(self):
        c = self._b(0, 16)
        self.e = '<' if c[:2] == b'II' else '>'
        if c[:2] not in (b'II', b'MM'):
            raise Tropiezo('no es un TIFF')
        self.grande = struct.unpack(self.e + 'H', c[2:4])[0] == 43
        o = struct.unpack(self.e + ('Q' if self.grande else 'I'), c[8:16] if self.grande else c[4:8])[0]
        ifds = []
        while o:
            t, o = self._ifd(o)
            ifds.append(t)
            if len(ifds) > 24:
                break
        base = ifds[0]
        imagenes = [base] + [t for t in ifds[1:] if self._uno(t, 254, 0) & 1 and not self._uno(t, 254, 0) & 4]
        self.niveles = [self._nivel(t) for t in imagenes]
        self._geo(base)

    def _ifd(self, o):
        g, e = self.grande, self.e
        n = struct.unpack(e + ('Q' if g else 'H'), self._b(o, 8 if g else 2))[0]
        p, L = o + (8 if g else 2), 20 if g else 12
        d = self._b(p, n * L + (8 if g else 4))
        t = {}
        for i in range(n):
            q = d[i * L:(i + 1) * L]
            tag, tipo = struct.unpack(e + 'HH', q[:4])
            m = struct.unpack(e + ('Q' if g else 'I'), q[4:12] if g else q[4:8])[0]
            v = q[12:20] if g else q[8:12]
            tam = _TAM.get(tipo, 1) * m
            t[tag] = (tipo, m, v[:tam] if tam <= len(v) else struct.unpack(e + ('Q' if g else 'I'), v)[0])
        return t, struct.unpack(e + ('Q' if g else 'I'), d[n * L:n * L + (8 if g else 4)])[0]

    def _val(self, t, k):
        """Valores de una etiqueta corta."""
        if k not in t:
            return None
        tipo, n, v = t[k]
        b = v if isinstance(v, bytes) else self._b(v, _TAM[tipo] * n)
        if tipo == 2:
            return b.rstrip(b'\0').decode('latin-1')
        return struct.unpack(f'{self.e}{n}{_FMT[tipo]}', b)

    def _uno(self, t, k, d=None):
        v = self._val(t, k)
        return d if v is None else v[0]

    def _nivel(self, t):
        q = _Nivel()
        q.w, q.h = self._uno(t, 256), self._uno(t, 257)
        tiras = 322 not in t
        q.tw, q.th = (q.w, min(self._uno(t, 278, q.h), q.h)) if tiras else (self._uno(t, 322), self._uno(t, 323))
        q.comp, q.pred, q.spp, q.planar = self._uno(t, 259, 1), self._uno(t, 317, 1), self._uno(t, 277, 1), self._uno(t, 284, 1)
        bits, clase = self._uno(t, 258, 8), self._uno(t, 339, 1)
        q.dtype = np.dtype(self.e + {1: 'u', 2: 'i', 3: 'f'}[clase if clase in (1, 2, 3) else 1] + str(bits // 8))
        q.off, q.cnt = t[273 if tiras else 324], t[279 if tiras else 325]
        q.nx, q.ny = -(-q.w // q.tw), -(-q.h // q.th)
        return q

    def _geo(self, t):
        m = self._val(t, 34264)
        if m:
            tr = Affine(m[0], m[1], m[3], m[4], m[5], m[7])
        else:
            s, p = self._val(t, 33550), self._val(t, 33922)
            tr = Affine(s[0], 0, p[3] - p[0] * s[0], 0, -s[1], p[4] + p[1] * s[1]) if s and p else Affine.identity()
        ks = self._val(t, 34735) or (1, 1, 0, 0)
        k = {ks[i]: ks[i + 3] for i in range(4, len(ks) - 3, 4) if ks[i + 1] == 0}
        if k.get(1025) == 2:                                          # la coordenada es del centro del píxel, no de su esquina
            tr = tr * Affine.translation(-.5, -.5)
        epsg = k.get(3072) or k.get(2048) or 4326
        self.crs = CRS.from_epsg(epsg if epsg != 32767 else 4326)
        self.transform = tr
        nd = self._val(t, 42113)
        try:
            self.nodata = float(nd) if nd else None
        except ValueError:
            self.nodata = None

    # ------------------------------------------------------------ dónde está cada tesela
    def _lugares(self, q, idx):
        """(desplazamientos, tamaños) de esas teselas, o _Falta si esa parte del índice no ha bajado."""
        r = []
        for tipo, n, v in (q.off, q.cnt):
            L = _TAM[tipo]
            if isinstance(v, bytes):
                x = struct.unpack(f'{self.e}{n}{_FMT[tipo]}', v)
                r.append([x[i] for i in idx])
                continue
            a, b = min(idx), max(idx)
            x = np.frombuffer(self._b(v + a * L, (b - a + 1) * L), self.e + {2: 'u2', 4: 'u4', 8: 'u8'}[L])
            r.append([int(x[i - a]) for i in idx])
        return r

    def teselas(self, n, win):
        q = self.niveles[n]
        c0, f0 = int(win.col_off), int(win.row_off)
        c1, f1 = c0 + int(win.width) - 1, f0 + int(win.height) - 1
        return [y * q.nx + x for y in range(f0 // q.th, f1 // q.th + 1) for x in range(c0 // q.tw, c1 // q.tw + 1)]

    def indice(self, n, idx):
        """Trozo del índice que falta para esas teselas: [(a, b)]."""
        q, r = self.niveles[n], []
        for tipo, _, v in (q.off, q.cnt):
            if not isinstance(v, bytes):
                L = _TAM[tipo]
                a, k = v + min(idx) * L, (max(idx) - min(idx) + 1) * L
                try:
                    self._b(a, k)
                except _Falta:
                    r.append((a, a + k - 1))
        return r

    def abre(self, n, i, b):
        """De los bytes comprimidos a la matriz de la tesela."""
        q = self.niveles[n]
        # en tiras, la última puede ser más baja
        alto = min(q.th, q.h - i % q.ny * q.th) if q.nx == 1 and q.tw == q.w else q.th
        spp = q.spp if q.planar == 1 else 1
        if q.comp not in (1, 8, 32946):
            return self._gdal(q, b, alto, spp)
        x = b if q.comp == 1 else zlib.decompress(b)
        if q.pred == 3:
            t = q.dtype.itemsize
            a = np.frombuffer(x, 'u1')[:alto * q.tw * spp * t].reshape(alto, -1).copy()
            if spp > 1:
                for s in range(spp, a.shape[1], spp):
                    a[:, s:s + spp] += a[:, s - spp:s]
            else:
                np.cumsum(a, 1, out=a, dtype='u1')
            a = np.ascontiguousarray(a.reshape(alto, t, q.tw * spp)[:, ::-1].transpose(0, 2, 1)).view(q.dtype.newbyteorder('<')).reshape(alto, q.tw, spp)
        else:
            a = np.frombuffer(x, q.dtype)[:alto * q.tw * spp].reshape(alto, q.tw, spp)
            if q.pred == 2:
                a = np.cumsum(a.astype(q.dtype.newbyteorder('=')), 1, dtype=q.dtype.newbyteorder('='))
        return a[..., 0]

    def _gdal(self, q, b, alto, spp):
        """Otras compresiones (LZW, JPEG…): se arma un TIFF de una sola tesela y lo abre GDAL."""
        from rasterio.io import MemoryFile
        cam = [(256, 4, q.tw), (257, 4, alto), (258, 3, q.dtype.itemsize * 8), (259, 3, q.comp), (262, 3, 1), (273, 4, 0), (277, 3, 1), (278, 4, alto), (279, 4, len(b)), (317, 3, q.pred), (339, 3, {'u': 1, 'i': 2, 'f': 3}[q.dtype.kind])]
        if spp != 1:
            raise Tropiezo('compresión no admitida con varias bandas')
        pos = 8 + 2 + len(cam) * 12 + 4
        ifd = struct.pack('<H', len(cam)) + b''.join(struct.pack('<HHI', k, t, 1) + (struct.pack('<HH', v, 0) if t == 3 else struct.pack('<I', pos if k == 273 else v)) for k, t, v in cam) + struct.pack('<I', 0)
        with MemoryFile(b'II*\0' + struct.pack('<I', 8) + ifd + b) as m, m.open() as d:
            return d.read(1)


# ---------------------------------------------------------------- vistas con la forma de un archivo de rasterio
class Vista:
    """Un nivel del archivo: la imagen completa (nivel −1) o una de sus versiones reducidas."""

    def __init__(self, cog, nivel=-1):
        self.cog, self.n = cog, nivel + 1
        q, b = cog.niveles[self.n], cog.niveles[0]
        self.width, self.height, self.crs, self.nodata, self.count = q.w, q.h, cog.crs, cog.nodata, q.spp
        self.dtypes = (q.dtype.newbyteorder('=').name,)
        self.transform = cog.transform * Affine.scale(b.w / q.w, b.h / q.h)

    @property
    def bounds(self):
        from rasterio.coords import BoundingBox
        t = self.transform
        return BoundingBox(t.c, t.f + t.e * self.height, t.c + t.a * self.width, t.f)

    def overviews(self, _=1):
        b = self.cog.niveles[0]
        return [round(b.w / q.w) for q in self.cog.niveles[1:]] if self.n == 0 else []

    def close(self):
        pass

    def crudo(self, w):
        c, q = self.cog, self.cog.niveles[self.n]
        c0, f0, W, H = int(w.col_off), int(w.row_off), int(w.width), int(w.height)
        idx = c.teselas(self.n, w)
        adelantar([(self, w)])
        vacio = self.nodata if self.nodata is not None and (q.dtype.kind == 'f' or np.isfinite(self.nodata)) else 0
        r = np.full((H, W), vacio, q.dtype.newbyteorder('='))
        off, cnt = c._lugares(q, idx)
        for i, o, n in zip(idx, off, cnt):
            if not n:
                continue                                              # tesela vacía: no está en el archivo
            k = c.clave, self.n, i
            b = _teselas.get(k)
            if b is None:                                             # el cajón se llenó antes de llegar aquí
                b = c._rango(o, o + n - 1)
            else:
                _teselas.move_to_end(k)
            a = c.abre(self.n, i, b)
            x, y = i % q.nx * q.tw, i // q.nx * q.th
            a0, a1, b0, b1 = max(c0, x), min(c0 + W, x + a.shape[1], q.w), max(f0, y), min(f0 + H, y + a.shape[0], q.h)
            if a1 > a0 and b1 > b0:
                r[b0 - f0:b1 - f0, a0 - c0:a1 - c0] = a[b0 - y:b1 - y, a0 - x:a1 - x]
        return r

    def read(self, banda=1, window=None, out_shape=None, masked=False, resampling=Resampling.nearest):
        w = window or Window(0, 0, self.width, self.height)
        if out_shape and (out_shape[-2] < w.height or out_shape[-1] < w.width):
            return self._reducida(w, out_shape[-2:], resampling)
        a = self.crudo(w)
        if masked:
            nd = self.nodata
            m = np.zeros(a.shape, bool) if nd is None else np.isnan(a) if np.isnan(nd) else a == nd
            return np.ma.masked_array(a, m, fill_value=nd)
        return a

    def _reducida(self, w, forma, remuestreo):
        """Como GDAL: parte del nivel reducido que todavía es más fino que lo pedido."""
        from rasterio.warp import reproject
        k = min(w.height / forma[0], w.width / forma[1])
        n = self.n
        for i in range(self.n + 1, len(self.cog.niveles)):
            if self.width / self.cog.niveles[i].w <= k * 1.01:
                n = i
        d = Vista(self.cog, n - 1)
        f = self.width / d.width
        c0, f0 = int(w.col_off / f), int(w.row_off / f)
        q = Window(c0, f0, min(d.width, int(np.ceil((w.col_off + w.width) / f))) - c0, min(d.height, int(np.ceil((w.row_off + w.height) / f))) - f0)
        a = d.crudo(q)
        r = np.zeros(forma, a.dtype)
        nd = 0 if self.nodata is None else self.nodata
        reproject(a, r, src_transform=Affine(f, 0, c0 * f, 0, -f, -f0 * f), src_crs='EPSG:3857', dst_transform=Affine(w.width / forma[1], 0, w.col_off, 0, -w.height / forma[0], -w.row_off), dst_crs='EPSG:3857', src_nodata=nd, dst_nodata=nd, resampling=remuestreo)
        return r


def abrir(url) -> Cog:
    k = url.split('?')[0]
    c = _abiertos.get(k)
    if c is None or c.local and os.path.getmtime(url) != c.hora:
        c = Cog(url)
        if c.local:
            c.hora = os.path.getmtime(url)
        _abiertos[k] = c
        while len(_abiertos) > 400:
            _abiertos.popitem(last=False)
    else:
        _abiertos.move_to_end(k)
        c.url = url                                                   # misma imagen con una firma más nueva
    return c


def abrir_varios(urls):
    """Cabeceras de muchos archivos de una vez. Los que no existan se quedan sin abrir: ya lo dirá quien los lea."""
    falta = [u for u in dict.fromkeys(urls) if u.split('?')[0] not in _abiertos and '//' in u]
    if len(falta) > 1:
        for u, (cod, b, total) in zip(falta, red.lote([(u, 0, CABEZA - 1) for u in falta])):
            if cod == 206 or cod == 200 and b:
                try:
                    _abiertos[u.split('?')[0]] = Cog(u, b)
                except (NoExiste, OSError, KeyError, ValueError, struct.error):
                    continue


def adelantar(pares):
    """Baja juntas todas las teselas de [(vista, ventana)] que no estén ya en el cajón."""
    pares = [(v, w, v.cog.teselas(v.n, w)) for v, w in pares if w is not None and not v.cog.local]
    ind = [(v.cog, a, b) for v, _, i in pares for a, b in v.cog.indice(v.n, i)]
    if ind:
        for (c, a, _), b in zip(ind, _baja([(c.url, a, b) for c, a, b in ind])):
            c.trozos[a] = b
    pide = {}
    for v, _, idx in pares:
        for i, o, n in zip(idx, *v.cog._lugares(v.cog.niveles[v.n], idx)):
            k = v.cog.clave, v.n, i
            if n and k not in _teselas:
                pide[k] = v.cog.url, o, o + n - 1
    if not pide:
        return
    # teselas seguidas en el archivo viajan en una sola petición
    tramos = []
    for k, (u, a, b) in sorted(pide.items(), key=lambda t: (t[1][0], t[1][1])):
        z = tramos[-1] if tramos else None
        if z and z[0] == u and a - z[2] <= 4096 and b - z[1] < 2 << 20:
            z[2] = b
            z[3].append((k, a, b))
        else:
            tramos.append([u, a, b, [(k, a, b)]])
    for j in range(0, len(tramos), 64):
        g = tramos[j:j + 64]
        for (_, a, _, ks), x in zip(g, _baja([(u, a, b) for u, a, b, _ in g])):
            for k, p, q in ks:
                _guarda(k, x[p - a:q - a + 1])
