"""Adapta los módulos de cálculo al teléfono: lectura de imágenes con cog.py, descargas en paralelo y archivos en memoria."""
from __future__ import annotations
import math
import os
import secrets
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform as _pasa
from rasterio.windows import Window

from . import cog, movil, nucleos, red, temporal

# ---------------------------------------------------------------- GeoTIFF que se escriben: LZW, porque este GDAL no trae Deflate
_abrir_tif = rasterio.open


def abrir_tif(ruta, modo='r', **k):
    if 'w' in modo and str(k.get('compress', '')).lower() == 'deflate':
        k['compress'] = 'lzw'
        if k.get('predictor') == 3 and k.get('dtype') != 'float32':
            k['predictor'] = 2
        k.pop('NUM_THREADS', None)
    return _abrir_tif(ruta, modo, **k)


rasterio.open = abrir_tif


# ---------------------------------------------------------------- lo temporal vive en la memoria del proceso
class Corrida:
    def __init__(self):
        self.dir = Path('/tmp') / f'corrida_{secrets.token_hex(3)}'
        self.dir.mkdir(parents=True)
        self.objetos, self.n = {}, 0

    def anexar(self, b):
        self.n += 1
        (self.dir / f't{self.n}').write_bytes(b)                      # fuera de la memoria de Python, que nunca se devuelve
        return self.n

    def leer(self, k):
        return (self.dir / f't{k}').read_bytes()


@contextmanager
def corrida():
    temporal.actual = c = Corrida()
    try:
        yield c
    finally:
        temporal.actual = None
        cog.limpiar()
        temporal.borrar(c.dir)


def nueva_de_trabajo(dir_):
    d = dir_ / f'.gml_{secrets.token_hex(4)}'                         # las carpetas .gml_ nunca se copian al teléfono
    d.mkdir(parents=True)
    return d


temporal.corrida, temporal.nueva_de_trabajo, temporal.local = corrida, nueva_de_trabajo, lambda u: u

from . import rejilla as RJ  # noqa: E402


# ---------------------------------------------------------------- lectura
def _abrir(url, nivel):
    if '//' in url:
        try:
            return cog.Vista(cog.abrir(url), nivel)
        except cog.NoExiste as e:
            raise RJ.SinArchivo(url) from e
        except (cog.Tropiezo, red.RequestException) as e:
            RJ.revisar()
            raise RuntimeError(RJ.i18n('No pude leer {0}. Revisa la conexión y vuelve a intentarlo.', url.split('/')[2])) from e
    c = cog.abrir(url)
    if c.niveles[0].comp in (8, 32946):
        return cog.Vista(c, nivel)
    return _abrir_tif(url) if nivel < 0 else _abrir_tif(url, overview_level=nivel)


def _lee(d, w):
    try:
        return d.read(1, window=w)
    except cog.NoExiste as e:
        raise RJ.SinArchivo(d.cog.url) from e
    except cog.Tropiezo as e:
        RJ.revisar()
        raise RuntimeError(RJ.i18n('No pude leer {0}. Revisa la conexión y vuelve a intentarlo.', e)) from e


def ventana(d, rej, v, margen=None):
    """Recuadro del archivo que cubre esa ventana de la rejilla; None si no la toca."""
    if margen is None:
        margen = RJ.finura.MARGEN
    o, s, e, n = rej.caja_de(v)
    X, Y = (a.ravel() for a in np.meshgrid(np.linspace(o, e, 21), np.linspace(s, n, 21)))
    if not d.crs.is_geographic:
        X, Y = (np.array(q) for q in _pasa('EPSG:4326', d.crs, X, Y))
    T = d.transform
    return RJ.recorte(d, (Y - T.f) / T.e - .5, (X - T.c) / T.a - .5, margen)


def leer(url, rej, v, *, remuestreo=Resampling.bilinear, nodata=None, dtype='float32', vacio=np.nan):
    """Lo mismo que rejilla.leer, sin WarpedVRT: lee el recuadro y lo reproyecta."""
    RJ.revisar()
    d = _abrir(url, RJ._nivel_para(url, rej.res))
    nd = nodata if nodata is not None else d.nodata
    if nd is None:
        raise ValueError(RJ.i18n('Fuente sin valor de «sin dato»: fuera de su orilla se leería como cero.'))
    forma = int(v.height), int(v.width)
    flota = np.issubdtype(np.dtype(dtype), np.floating)
    if remuestreo in (Resampling.bilinear, Resampling.cubic) and RJ.conviene_afinar(url, rej):
        if not RJ.SUAVE:
            remuestreo = Resampling.nearest
        elif flota:
            f, k = RJ.posiciones(d, rej, v)
            q = RJ.recorte(d, f, k)
            if q is None:
                return np.full(forma, vacio, dtype)
            a = _lee(d, q).astype('f4')
            if not np.isnan(nd):
                a[a == np.float32(nd)] = np.nan
            a = RJ.finura.continuo(a, f - q.row_off, k - q.col_off)
            return a.astype(dtype) if np.isnan(vacio) else np.where(np.isfinite(a), a, vacio).astype(dtype)
    q = ventana(d, rej, v)
    if q is None:
        return np.full(forma, vacio, dtype)
    a = _lee(d, q)
    r = np.full(forma, nd, a.dtype)
    reproject(a, r, src_transform=d.transform * Affine.translation(q.col_off, q.row_off), src_crs=d.crs, dst_transform=rej.transform_de(v), dst_crs='EPSG:4326', src_nodata=nd, dst_nodata=nd, resampling=remuestreo)
    sin = np.isnan(r) if isinstance(nd, float) and np.isnan(nd) else r == nd
    r = r.astype(dtype)
    r[sin] = vacio
    return r


RJ._abrir, RJ.leer = _abrir, leer
from . import fuentes as F, geologia as Geo, inegi, opentopo, radar as S1  # noqa: E402

for _m in (F, S1):
    _m.leer = leer


def reproyecta(a, r, *, src_transform, dst_transform, resampling, **k):
    """«Por mayoría» se hace aquí: el GDAL del teléfono es más viejo que el de escritorio y desempata de otra forma."""
    if resampling == Resampling.mode and a.dtype == np.uint8:
        s, d = src_transform, dst_transform
        nucleos.modo(a, r, (s.f - d.f) / -s.e, d.e / s.e, (d.c - s.c) / s.a, d.a / s.a)
        return
    reproject(a, r, src_transform=src_transform, dst_transform=dst_transform, resampling=resampling, **k)


F.reproject = reproyecta


def adelantar(urls, rej, v, margen=None):
    """Baja a la vez lo que varios archivos van a aportar a este bloque."""
    cog.abrir_varios(urls)
    pares = []
    for u in urls:
        try:
            d = _abrir(u, RJ._nivel_para(u, rej.res))
            pares.append((d, ventana(d, rej, v, margen)))
        except (RJ.SinArchivo, RuntimeError, KeyError):
            continue                                                  # quien lo lea dirá qué pasó
    RJ.revisar()
    try:
        cog.adelantar(pares)
    except (cog.NoExiste, OSError):
        pass


# Sentinel-2: primero la clasificación (si todo es nube no se baja lo demás) y luego todas las bandas juntas
_leer_s2, _igualar = F.leer_s2, F.Escenas.igualar


def leer_s2(it, rej, v, bandas):
    a = it['assets']
    adelantar([a['scl']['href']], rej, v)
    usa = [b for b in bandas if b != 'scl']
    if RJ.SUAVE and rej.res < 16 and set(usa) & F.BANDAS_20:
        usa = list(dict.fromkeys([*usa, *F._FINAS]))
    limpia = leer(a['scl']['href'], rej, v, remuestreo=Resampling.nearest, dtype='uint8', vacio=0, nodata=0) if '//' in a['scl']['href'] else None
    if limpia is not None and np.isin(limpia, F._SCL_MALO).all():
        return None
    adelantar([a[b]['href'] for b in usa], rej, v, 24)
    return _leer_s2(it, rej, v, bandas)


def _con_sinarchivo(fn):
    def otra(it, *r):
        try:
            return fn(it, *r)
        except RJ.SinArchivo:
            return None
    return otra


F.leer_s2 = _con_sinarchivo(leer_s2)
_bloque = F.Escenas.bloque


def bloque(self, rej, v, bandas, leer_escena, suficientes=5):
    """Antes de bajar las bandas de una toma se mira, en su clasificación, si todavía aporta algún píxel. El resultado es el mismo con mucha menos descarga."""
    if self.metodo == 'mediana' or not self.items or 'scl' not in self.items[0]['assets']:
        return _bloque(self, rej, v, bandas, leer_escena, suficientes)
    vistas = {}

    def otra(it, r2, g, bs):
        k = int(g.height), int(g.width)
        falta = vistas.setdefault(k, np.ones(k, bool))
        try:
            adelantar([it['assets']['scl']['href']], r2, g)
            scl = leer(it['assets']['scl']['href'], r2, g, remuestreo=Resampling.nearest, dtype='uint8', vacio=0, nodata=0)
        except RJ.SinArchivo:
            return None
        cerca = falta if falta.all() else F.binary_dilation(falta, iterations=max(3, math.ceil(45 / r2.res)))
        if not (cerca & ~np.isin(scl, F._SCL_MALO)).any():
            return None
        d = leer_escena(it, r2, g, bs)
        if d is not None:
            falta &= ~np.isfinite(d[bs[0]])
        return d
    return _bloque(self, rej, v, bandas, otra, suficientes)


F.Escenas.bloque = bloque


def igualar(self, rej, bandas, leer_escena):
    if len({i['properties']['datetime'][:10] for i in self.items}) > 1 and self.metodo != 'mediana':
        cog.abrir_varios([i['assets'][b]['href'] for i in self.items[:48] for b in ('scl', bandas[0])])
    return _igualar(self, rej, bandas, leer_escena)


F.Escenas.igualar = igualar

_leer_landsat = F.leer_landsat


def leer_landsat(it, rej, v, bandas):
    t = F._firma()
    adelantar([f"{it['assets'][b]['href']}?{t}" for b in ('qa_pixel', 'lwir11')], rej, v, 16)
    return _leer_landsat(it, rej, v, bandas)


F.leer_landsat = _con_sinarchivo(leer_landsat)

_pila = S1.pila


def pila(rej, v, fechas, halo=2, lado=5):
    t, us = S1._firma(), [i['assets'][b]['href'] for _, items in fechas for i in items for b in ('vv', 'vh')]
    adelantar([f'{u}?{t}' for u in us], rej, rej.ampliada(v, halo))
    return _pila(rej, v, fechas, halo, lado)


S1.pila = pila

# ---------------------------------------------------------------- mosaico de Esri: las teselas de cada bloque, juntas
_mosaico = F.mosaico


def _bajar_teselas(ts):
    al = temporal.actual
    falta = [t for t in dict.fromkeys(ts) if ('esri', *t) not in al.objetos]
    for t, (cod, b, _) in zip(falta, red.lote([(F.URL_ESRI.format(z=z, x=x, y=y), None, None) for z, x, y in falta])):
        if cod in (200, 404):
            al.objetos[('esri', *t)] = al.anexar(b if cod == 200 else b'')


def mosaico(rej, v, z, cuenta):
    o, s, e, n = rej.caja_de(v)
    x0, y0 = F._xy(n + rej.py * 3, o - rej.px * 3, z)
    x1, y1 = F._xy(s - rej.py * 3, e + rej.px * 3, z)
    ts = [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    _bajar_teselas(ts)
    vacias = [t for t in ts if not temporal.actual.leer(temporal.actual.objetos[('esri', *t)])] if all(('esri', *t) in temporal.actual.objetos for t in ts) else []
    if vacias:
        _bajar_teselas([(z - 1, x >> 1, y >> 1) for _, x, y in vacias])
    RJ.revisar()
    return _mosaico(rej, v, z, cuenta)


F.mosaico = mosaico
_nivel_real = F.nivel_real_esri


def nivel_real_esri(rej):
    o, s, e, n = rej.caja
    pts = [(s + (n - s) * a, o + (e - o) * b) for a, b in ((.5, .5), (.2, .2), (.2, .8), (.8, .2), (.8, .8))]
    _bajar_teselas([(z, *F._xy(*p, z)) for p in pts for z in range(19, 15, -1)])
    return _nivel_real(rej)


F.nivel_real_esri = nivel_real_esri

# ---------------------------------------------------------------- consultas punto por punto, juntas
_reanalisis = F.reanalisis


def reanalisis(rej, o, variable):
    from . import clima
    pedidos, antes = [], clima.pedir_json

    class Junta(Exception):
        pass

    def anota(url, *, params=None, segundos=0, **_):
        pedidos.append((url, params))
        return {'properties': {'parameter': {variable: {'20200101': 1.0}}}}
    clima.pedir_json = anota
    guarda, clima.escribir_json = clima.escribir_json, lambda *a: None
    try:
        _reanalisis(rej, o, variable)
    finally:
        clima.pedir_json, clima.escribir_json = antes, guarda
    red.adelantar(pedidos)
    return _reanalisis(rej, o, variable)


F.reanalisis = reanalisis


def contesta(url, segundos=8):
    servidor = url.split('/')[2]
    t, bien = F._contesta.get(servidor, (0, False))
    if time.time() - t < 120:
        return bien
    bien = any(0 < cod < 500 for cod, _, _ in red.lote([(url, 0, 1023)] * 3, segundos))
    F._contesta[servidor] = time.time(), bien
    return bien


F.contesta = contesta

# ---------------------------------------------------------------- productos: bloques uno por uno y láminas a la medida del teléfono
from . import extra, lamina, png, productos as P, reporte  # noqa: E402

LAMINA = 24e6 if movil.MEMORIA_MB > 5000 else 12e6
P.MAX_PIXELES = lamina.MAX_PIXELES = LAMINA
P.MAX_DIBUJO = LAMINA
P.MAX_GLOBAL = movil.C.MAX_GLOBAL
P.MAX_CLASES = movil.C.MAX_CLASES


def por_bloques(tr, rej, ruta, bandas, dtype, nodata, fn, hilos=6, mb=60):
    lista = list(rej.bloques())
    tr.etapa(tr.texto, len(lista))
    with abrir_tif(ruta, 'w', **rej.perfil(bandas, dtype, nodata)) as dst:
        for v in lista:
            a = fn(v)
            dst.write(a if a.ndim == 3 else a[None], window=v)
            del a
            tr.avanza()


P.por_bloques = por_bloques


def _lienzo(self, rej, fondo):
    k = max(1, min(12, math.ceil(2400 / max(rej.w, rej.h))))
    while k > 1 and rej.pixeles * k * k > P.MAX_DIBUJO:
        k -= 1
    if rej.pixeles * k * k > P.MAX_DIBUJO:
        raise ValueError(P.i18n('La imagen es demasiado grande para dibujar líneas. Usa un píxel mayor.'))
    img = P.Image.fromarray(fondo)
    return (img.resize((rej.w * k, rej.h * k), P.Image.Resampling.BICUBIC) if k > 1 else img), k


P.Generador._lienzo = _lienzo


def _aparte(tmp, ruta):                                               # de la memoria a la carpeta de resultados
    os.replace(tmp, ruta)


# ---------------------------------------------------------------- reporte: la geología de todos los puntos, junta
_malla = reporte._malla


def malla(g, n=5):
    pts = _malla(g, n)
    red.adelantar([('https://macrostrat.org/api/v2/geologic_units/map', {'lat': round(p.y, 5), 'lng': round(p.x, 5)}) for p in pts])
    return pts


reporte._malla = malla
