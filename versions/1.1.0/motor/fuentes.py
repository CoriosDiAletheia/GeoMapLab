"""Fuentes públicas leídas por bloques sobre la rejilla: relieve, Sentinel-2, Landsat, cobertura, suelo, clima, agua y mosaico."""
from __future__ import annotations
import hashlib
import io
import math
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import rasterio
from affine import Affine
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import Window
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import binary_dilation
from shapely.geometry import box, shape

from .idioma import i18n
from .opentopo import DATOS as _OT
from . import rejilla as RJ
from .nucleo import CACHE, pedir_json, reemplazar, sesion
from .rejilla import Rejilla, SinArchivo, leer, metros_por_grado

FUENTES = {
    'esri': ('Esri World Imagery', i18n('Condiciones de Esri; revisar antes de uso comercial')),
    'cop30': ('Copernicus DEM GLO-30', i18n('Licencia Copernicus DEM, con crédito')),
    'sentinel': ('Copernicus Sentinel-2 L2A', i18n('Datos Copernicus, con crédito')),
    'landsat': ('USGS Landsat 8/9 C2 L2', i18n('Dominio público')),
    'worldcover': ('ESA WorldCover 2021 v200', 'CC-BY 4.0'),
    'soilgrids': ('ISRIC SoilGrids 2.0', 'CC-BY 4.0'),
    'chelsa': (i18n('CHELSA V2.1, climatología 1981-2010'), i18n('CC0 1.0, con cita (Karger et al., 2017)')),
    'jrc': ('JRC Global Surface Water 1984-2021', i18n('Copernicus, uso libre con crédito (Pekel et al., 2016)')),
    'power': (i18n('NASA POWER (MERRA-2 y CERES)'), i18n('Uso libre con crédito a NASA LaRC POWER')),
    'inegi5': (i18n('INEGI, relieve de terreno de 5 m'), i18n('Términos de libre uso del INEGI, con crédito')),
    'sentinel1': ('Copernicus Sentinel-1 RTC', i18n('CC-BY 4.0; datos Copernicus, con crédito')),
    'semarnat': (i18n('SEMARNAT, ductos con datos de Pemex, CNIH y SENER'), i18n('Información pública federal, con crédito')),
    'propios': (i18n('Trazos propios de planos y campo'), i18n('Del usuario')),
    'osm': (i18n('© colaboradores de OpenStreetMap'), 'ODbL 1.0'),
}
FUENTES |= {f'ot_{k}': (f'{v[0]} (OpenTopography)', i18n(v[3])) for k, v in _OT.items()}


# ---------------------------------------------------------------- relieve
def url_cop30(la, lo):
    n = f"Copernicus_DSM_COG_10_{'N' if la >= 0 else 'S'}{abs(la):02d}_00_{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00_DEM"
    return f'https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif'


_faltan: set[str] = set()


def _mosaico_grados(rej, v, paso, url, *, remuestreo, dtype='float32', vacio=np.nan, nodata=None):
    """Une archivos cortados en cuadros de «paso» grados y remuestrea el conjunto.

    Primero se copian los píxeles originales a un lienzo común y después se remuestrea una sola vez:
    así no queda costura ni salto donde termina un archivo y empieza el siguiente.
    """
    o, s, e, n = rej.caja_de(v)
    m = 4 * max(rej.px, rej.py, 1 / 1200)
    lienzo = None
    for la in range(math.floor((s - m) / paso) * paso, math.floor((n + m) / paso) * paso + 1, paso):
        for lo in range(math.floor((o - m) / paso) * paso, math.floor((e + m) / paso) * paso + 1, paso):
            u = url(la, lo)
            if u in _faltan:
                continue
            RJ.revisar()
            try:
                d = RJ._abrir(u, RJ._nivel_para(u, rej.res))
            except SinArchivo:
                _faltan.add(u)                                       # en mar abierto no hay archivo
                continue
            if lienzo is None:
                px, py, x0, y0 = d.transform.a, -d.transform.e, d.transform.c, d.transform.f
                c0, c1 = math.floor((o - x0) / px) - 3, math.ceil((e - x0) / px) + 3
                f0, f1 = math.floor((y0 - n) / py) - 3, math.ceil((y0 - s) / py) + 3
                lienzo = np.full((f1 - f0, c1 - c0), vacio, dtype)
            tc, tf = round((d.transform.c - x0) / px), round((y0 - d.transform.f) / py)
            a0, a1, b0, b1 = max(c0, tc), min(c1, tc + d.width), max(f0, tf), min(f1, tf + d.height)
            if a1 <= a0 or b1 <= b0:
                continue
            a = d.read(1, window=Window(a0 - tc, b0 - tf, a1 - a0, b1 - b0)).astype(dtype)
            if nodata is not None:
                a[a == nodata] = vacio
            lienzo[b0 - f0:b1 - f0, a0 - c0:a1 - c0] = a
    r = np.full((int(v.height), int(v.width)), vacio, dtype)
    if lienzo is not None:
        reproject(lienzo, r, src_transform=Affine(px, 0, x0 + c0 * px, 0, -py, y0 - f0 * py), src_crs='EPSG:4326', dst_transform=rej.transform_de(v), dst_crs='EPSG:4326', src_nodata=vacio, dst_nodata=vacio, resampling=remuestreo)
    return r


def elevacion(rej, v):
    # cúbico al ampliar: el bilineal deja facetas visibles en el sombreado y la pendiente
    return _mosaico_grados(rej, v, 1, url_cop30, remuestreo=Resampling.cubic if rej.res < 30 else Resampling.bilinear)


def cobertura(rej, v):
    def url(la, lo):
        return f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}_Map.tif"
    return _mosaico_grados(rej, v, 3, url, remuestreo=Resampling.mode if rej.res > 15 else Resampling.nearest, dtype='uint8', vacio=0, nodata=0)


def agua_historica(rej, v):
    def url(la, lo):
        n = la + 10
        return f"https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_{abs(lo)}{'E' if lo >= 0 else 'W'}_{abs(n)}{'N' if n >= 0 else 'S'}v1_4_2021.tif"
    a = _mosaico_grados(rej, v, 10, url, remuestreo=Resampling.nearest, nodata=255)
    a[a > 100] = np.nan
    return a


_contesta: dict[str, tuple[float, bool]] = {}
_contesta_lock = threading.Lock()


def contesta(url, segundos=8):
    """¿Ese servidor entrega datos ahora? Se le pregunta seis veces a la vez, porque uno saturado deja colgadas solo algunas, y se recuerda dos minutos."""
    import requests
    servidor = url.split('/')[2]
    with _contesta_lock:
        t, bien = _contesta.get(servidor, (0, False))
        if time.time() - t < 120:
            return bien

        def toca(_):
            try:
                return requests.get(url, headers={'Range': 'bytes=0-1023'}, timeout=segundos, stream=True).status_code < 500
            except requests.RequestException:
                return False
        ex = ThreadPoolExecutor(6)
        bien = any(f.result() for f in as_completed([ex.submit(toca, i) for i in range(6)]))
        ex.shutdown(wait=False)
        _contesta[servidor] = time.time(), bien
        return bien


CHELSA = 'https://os.zhdk.cloud.switch.ch/chelsav2/GLOBAL/climatologies/1981-2010/bio/'


def chelsa(rej, v, variable):
    u, caido = f'{CHELSA}CHELSA_{variable}_1981-2010_V.2.1.tif', i18n('El servidor de clima CHELSA no responde ahora. Vuelve a intentarlo más tarde.')
    if not contesta(u):                                              # caído, sus reintentos tardarían media hora
        raise RuntimeError(caido)
    try:
        with rasterio.Env(**RJ.PRISA):
            a = leer(u, rej, v, nodata=65535)                        # el archivo no declara su valor vacío; 65535 es el tope de uint16
    except (RuntimeError, OSError, rasterio.errors.RasterioError) as x:
        _contesta[u.split('/')[2]] = time.time(), False              # contestó a medias: que lo siguiente no vuelva a esperar
        raise RuntimeError(caido) from x
    return a * .1 - (273.15 if variable == 'bio1' else 0)


# ---------------------------------------------------------------- escenas
class Escenas:
    """Elige escenas y arma, bloque por bloque, una imagen sin nubes: la toma más reciente despejada o la mediana de varias."""

    def __init__(self, items, clave_cuadro, por_cuadro, metodo):
        grupos = defaultdict(list)
        for it in items:
            grupos[clave_cuadro(it)].append(it)
        self.items = []
        for g in grupos.values():
            fechas, n = set(), 0
            for it in g:                                             # ya vienen de la más nueva a la más vieja
                d = it['properties']['datetime'][:10]
                if d in fechas:
                    continue                                         # la misma toma reprocesada
                fechas.add(d)
                it['_forma'] = shape(it['geometry'])
                self.items.append(it)
                n += 1
                if n >= por_cuadro:
                    break
        self.items.sort(key=lambda i: i['properties']['datetime'], reverse=True)
        self.metodo, self.fechas, self.satelites = metodo, Counter(), Counter()
        self._lock = threading.Lock()

    def bloque(self, rej, v, bandas, leer_escena, suficientes=5):
        """leer_escena(item, rej, v, bandas) -> {banda: matriz con NaN donde no sirve}."""
        caja = box(*rej.caja_de(v))
        forma = (int(v.height), int(v.width))
        hay = [i for i in self.items if i['_forma'].intersects(caja)]
        if self.metodo == 'mediana':
            pila = {b: [] for b in bandas}
            cuenta = np.zeros(forma, 'i2')
            for it in hay:
                d = leer_escena(it, rej, v, bandas)
                if d is None:
                    continue
                ok = np.isfinite(d[bandas[0]])
                if not ok.any():
                    continue
                self._anotar(it, int(ok.sum()))
                for b in bandas:
                    pila[b].append(d[b])
                cuenta += ok
                if cuenta.min() >= suficientes:
                    break
            if not pila[bandas[0]]:
                return {b: np.full(forma, np.nan, 'f4') for b in bandas}
            with np.errstate(all='ignore'):
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    return {b: np.nanmedian(np.stack(p), 0).astype('f4') for b, p in pila.items()}
        r = {b: np.full(forma, np.nan, 'f4') for b in bandas}
        falta = np.ones(forma, bool)
        for it in hay:
            d = leer_escena(it, rej, v, bandas)
            if d is None:
                continue
            pone = falta & np.isfinite(d[bandas[0]])
            n = int(pone.sum())
            if n:
                self._anotar(it, n)
                for b in bandas:
                    r[b][pone] = d[b][pone]
                falta &= ~pone
                if not falta.any():
                    break
        return r

    def _anotar(self, it, n):
        with self._lock:
            self.fechas[it['properties']['datetime'][:10]] += n
            self.satelites[str(it['properties'].get('platform', '')).upper().replace('-', ' ', 1) or i18n('SATÉLITE')] += n

    def texto_fechas(self):
        f = sorted(self.fechas)
        return '' if not f else f[0] if len(f) == 1 else i18n('{0} a {1}', f[0], f[-1])


def _rango(o):
    hasta = o.get('hasta') or time.strftime('%Y-%m-%d')
    desde = o.get('desde') or f'{int(hasta[:4]) - 1}{hasta[4:]}'.replace('-02-29', '-02-28')
    return f'{desde}T00:00:00Z/{hasta}T23:59:59Z'


def _paginar(url, cuerpo, tope):
    items = []
    while len(items) < tope:
        d = pedir_json(url, cuerpo=cuerpo)
        items += d.get('features', [])
        sig = next((x for x in d.get('links', []) if x.get('rel') == 'next'), None)
        if not sig or not d.get('features'):
            break
        cuerpo = {**cuerpo, **(sig.get('body') or {})}
        if not sig.get('body'):
            break
    return items[:tope]


def _meses(items, o):
    m = {int(x) for x in o.get('meses') or []}
    return [i for i in items if int(i['properties']['datetime'][5:7]) in m] if m else items


def escenas_s2(rej, o):
    cuerpo = {'collections': ['sentinel-2-l2a'], 'bbox': list(rej.caja), 'datetime': _rango(o), 'limit': 100,
              'query': {'eo:cloud_cover': {'lt': float(o.get('nubes') or 20)}}, 'sortby': [{'field': 'properties.datetime', 'direction': 'desc'}]}
    items = _meses(_paginar('https://earth-search.aws.element84.com/v1/search', cuerpo, 3000), o)
    if not items:
        raise RuntimeError(i18n('No hay tomas Sentinel-2 con esos filtros. Amplía las fechas o las nubes permitidas.'))
    med = o.get('metodo') == 'mediana'
    return Escenas(items, lambda i: i['properties'].get('grid:code') or i['id'].split('_')[1], 14 if med else 8, o.get('metodo'))


_SCL_MALO = np.array([0, 1, 3, 8, 9, 10, 11])


def leer_s2(it, rej, v, bandas):
    """Reflectancia de superficie (0 a 1). La nube, su sombra, la nieve y lo saturado quedan sin dato según la clasificación SCL."""
    a = it['assets']
    try:
        scl = leer(a['scl']['href'], rej, v, remuestreo=Resampling.nearest, dtype='uint8', vacio=0, nodata=0)
    except SinArchivo:
        return None
    malo = np.isin(scl, _SCL_MALO)
    if malo.all():
        return None
    aplicado = it['properties'].get('earthsearch:boa_offset_applied')
    r = {}
    for b in bandas:
        if b == 'scl':
            continue
        info = (a[b].get('raster:bands') or [{}])[0]
        esc = info.get('scale') or 1e-4
        x = leer(a[b]['href'], rej, v, nodata=0)
        x = x * esc + (0 if aplicado else info.get('offset') or 0)
        x[malo | (x <= 0)] = np.nan
        r[b] = x
    nada = np.zeros(scl.shape, bool)
    for x in r.values():
        nada |= ~np.isfinite(x)
    for x in r.values():
        x[nada] = np.nan
    if 'scl' in bandas:
        r['scl'] = np.where(nada, np.nan, scl).astype('f4')
    return r


_token = {'v': '', 't': 0.0}
_token_lock = threading.Lock()


def _firma():
    with _token_lock:
        if time.time() - _token['t'] > 1500:
            _token['v'] = pedir_json('https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2')['token']
            _token['t'] = time.time()
        return _token['v']


def escenas_landsat(rej, o):
    cuerpo = {'collections': ['landsat-c2-l2'], 'bbox': list(rej.caja), 'datetime': _rango(o), 'limit': 100, 'sortby': [{'field': 'datetime', 'direction': 'desc'}],
              'query': {'platform': {'in': ['landsat-8', 'landsat-9']}, 'eo:cloud_cover': {'lt': float(o.get('nubes') or 30)}}}
    items = _meses(_paginar('https://planetarycomputer.microsoft.com/api/stac/v1/search', cuerpo, 1500), o)
    items = [i for i in items if 'lwir11' in i['assets']]
    if not items:
        raise RuntimeError(i18n('No hay tomas Landsat con esos filtros. Amplía las fechas o las nubes permitidas.'))
    return Escenas(items, lambda i: (i['properties'].get('landsat:wrs_path'), i['properties'].get('landsat:wrs_row')), 12 if o.get('metodo') == 'mediana' else 8, o.get('metodo'))


def leer_landsat(it, rej, v, bandas):
    t = _firma()
    m = min(12, max(1, round(100 / rej.res)))                       # margen de 100 m alrededor de las nubes
    g = rej.ampliada(v, m)
    try:
        qa = leer(f"{it['assets']['qa_pixel']['href']}?{t}", rej, g, remuestreo=Resampling.nearest, dtype='uint16', vacio=1, nodata=1)
        dn = leer(f"{it['assets']['lwir11']['href']}?{t}", rej, v, nodata=0)
    except SinArchivo:
        return None
    nube = binary_dilation((qa & 0b11110) > 0, iterations=m)[m:-m, m:-m] | ((qa & 1) > 0)[m:-m, m:-m]
    x = dn * 0.00341802 + 149.0 - 273.15
    x[nube | ~(dn > 0)] = np.nan
    return {'temp': x}


# ---------------------------------------------------------------- suelo
def suelo(rej, propiedad, factor, trabajo=None):
    """Descarga una vez la capa de SoilGrids para la zona (≈250 m) y devuelve un lector por bloques."""
    o, s, e, n = rej.caja
    m = .01
    lados = [round(x, 4) for x in (o - m, s - m, e + m, n + m)]
    ruta = CACHE / f"suelo_{propiedad}_{hashlib.sha1(repr(lados).encode()).hexdigest()[:12]}.tif"
    if not ruta.exists():
        if lados[2] - lados[0] > 12 or lados[3] - lados[1] > 12:
            raise RuntimeError(i18n('SoilGrids entrega hasta 12 grados por lado. Divide la zona.'))
        mapa = propiedad.split('_')[0]
        r = sesion().get('https://maps.isric.org/mapserv', timeout=180, params={
            'map': f'/map/{mapa}.map', 'SERVICE': 'WCS', 'VERSION': '2.0.1', 'REQUEST': 'GetCoverage', 'COVERAGEID': propiedad, 'FORMAT': 'image/tiff',
            'SUBSET': [f'long({lados[0]},{lados[2]})', f'lat({lados[1]},{lados[3]})'],
            'SUBSETTINGCRS': 'http://www.opengis.net/def/crs/EPSG/0/4326', 'OUTPUTCRS': 'http://www.opengis.net/def/crs/EPSG/0/4326'})
        if r.status_code != 200 or r.content[:2] not in (b'II', b'MM'):
            raise RuntimeError(i18n('SoilGrids no entregó la capa. Inténtalo más tarde.'))
        tmp = ruta.with_suffix(f'.{threading.get_ident()}.tmp')
        tmp.write_bytes(r.content)
        reemplazar(tmp, ruta)

    def f(rej2, v):
        a = leer(str(ruta), rej2, v, nodata=0 if propiedad.split('_')[0] != 'ocs' else None)
        a[a <= 0] = np.nan
        return a / factor
    return f


# ---------------------------------------------------------------- humedad y lluvia del periodo (NASA POWER, ~50 km)
def reanalisis(rej, o, variable):
    from .clima import diario
    o_, s, e, n = rej.caja
    nx, ny = (min(6, max(2, math.ceil((b - a) / .5) + 1)) for a, b in ((o_, e), (s, n)))
    lons, lats = np.linspace(o_, e, nx), np.linspace(s, n, ny)
    LA, LO = np.meshgrid(lats, lons, indexing='ij')
    fin = o.get('hasta') or time.strftime('%Y-%m-%d', time.gmtime(time.time() - 6 * 86400))
    ini = o.get('desde') or time.strftime('%Y-%m-%d', time.gmtime(time.mktime(time.strptime(fin, '%Y-%m-%d')) - 29 * 86400))

    def uno(p):
        x = diario(p[0], p[1], ini, fin, (variable,))[variable]
        x = x[np.isfinite(x)]
        return (x.sum() if variable == 'PRECTOTCORR' else x.mean()) if x.size else np.nan
    with ThreadPoolExecutor(4) as ex:
        vals = list(ex.map(uno, zip(LA.ravel(), LO.ravel())))
    if not np.isfinite(vals).any():
        raise RuntimeError(i18n('NASA POWER todavía no tiene datos de esas fechas.'))
    f = RegularGridInterpolator((lats, lons), np.array(vals).reshape(LA.shape), bounds_error=False, fill_value=None)

    def bloque(rej2, v):
        oo, _, _, nn = rej2.caja_de(v)
        y = nn - (np.arange(v.height) + .5) * rej2.py
        x = oo + (np.arange(v.width) + .5) * rej2.px
        Y, X = np.meshgrid(y, x, indexing='ij')
        return f((Y, X)).astype('f4')
    return bloque, i18n('{0} a {1}', ini, fin)


# ---------------------------------------------------------------- mosaico de alta resolución
R_T = 6378137.0
_M0 = 2 * math.pi * R_T
URL_ESRI = 'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?blankTile=false'
_mx = lambda lon: math.radians(lon) * R_T
_my = lambda lat: R_T * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def tesela_esri(z, x, y):
    """Bytes de la tesela o None si a ese nivel no hay imagen. Se guarda en disco."""
    ruta = CACHE / 'esri' / str(z) / str(x) / f'{y}.jpg'
    if ruta.exists():
        return ruta.read_bytes() or None
    RJ.revisar()
    r = sesion().get(URL_ESRI.format(z=z, x=x, y=y), timeout=40)
    if r.status_code not in (200, 404):
        raise RuntimeError(i18n('La imagen de Esri respondió {0}', r.status_code))
    b = r.content if r.status_code == 200 else b''
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(f'.{threading.get_ident()}.tmp')
    tmp.write_bytes(b)
    reemplazar(tmp, ruta)
    return b or None


def _xy(lat, lon, z):
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((1 - _my(lat) / (math.pi * R_T)) / 2 * n)


def nivel_real_esri(rej):
    """Nivel más fino con imagen, mirando el centro y cuatro puntos interiores de la zona."""
    o, s, e, n = rej.caja

    def mejor(p):
        for z in range(19, 9, -1):
            if tesela_esri(z, *_xy(*p, z)):
                return z
        return 10
    pts = [(s + (n - s) * a, o + (e - o) * b) for a, b in ((.5, .5), (.2, .2), (.2, .8), (.8, .2), (.8, .8))]
    with ThreadPoolExecutor(5) as ex:
        return max(ex.map(mejor, pts))


def nivel_para(rej):
    lat = (rej.sur + rej.norte) / 2
    return max(1, math.ceil(math.log2(_M0 / 256 * math.cos(math.radians(lat)) / rej.res) - .05))


def teselas_de(rej, z):
    x0, y0 = _xy(rej.norte, rej.oeste, z)
    x1, y1 = _xy(rej.sur, rej.este, z)
    return (x1 - x0 + 1) * (y1 - y0 + 1)


def mosaico(rej, v, z, cuenta):
    """Bloque RGB remuestreado de las teselas de nivel z. Donde ese nivel no existe se amplía el anterior y se cuenta."""
    o, s, e, n = rej.caja_de(v)
    x0, y0 = _xy(n + rej.py * 3, o - rej.px * 3, z)
    x1, y1 = _xy(s - rej.py * 3, e + rej.px * 3, z)
    lienzo = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256, 3), 'u1')
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for d in range(0, 8):
                b = tesela_esri(z - d, x >> d, y >> d)
                if b:
                    img = Image.open(io.BytesIO(b)).convert('RGB')
                    if d:
                        lado = 256 / 2 ** d
                        cx, cy = (x - ((x >> d) << d)) * lado, (y - ((y >> d) << d)) * lado
                        img = img.resize((256, 256), Image.Resampling.BICUBIC, box=(cx, cy, cx + lado, cy + lado))
                    lienzo[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = np.asarray(img)
                    cuenta[min(d, 1)] += 1
                    break
            else:
                cuenta['sin'] += 1
    t = _M0 / 2 ** z / 256
    tr = Affine(t, 0, -_M0 / 2 + x0 * 256 * t, 0, -t, _M0 / 2 - y0 * 256 * t)
    fuera = np.zeros((3, int(v.height), int(v.width)), 'u1')
    reproject(lienzo.transpose(2, 0, 1), fuera, src_transform=tr, src_crs='EPSG:3857', dst_transform=rej.transform_de(v), dst_crs='EPSG:4326', resampling=Resampling.cubic)
    return fuera


def fechas_esri(rej, n=3):
    """Fechas de toma publicadas por Esri en una malla de n × n puntos."""
    o, s, e, t = rej.caja

    def una(p):
        lat, lon = p
        d = pedir_json('https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/identify', params={
            'geometry': f'{lon},{lat}', 'geometryType': 'esriGeometryPoint', 'sr': 4326, 'layers': 'all', 'tolerance': 1, 'mapExtent': f'{lon - .01},{lat - .01},{lon + .01},{lat + .01}',
            'imageDisplay': '600,600,96', 'returnGeometry': 'false', 'f': 'json'}, segundos=30)
        mejor = None
        for q in d.get('results', []):
            a = q.get('attributes', {})
            f = str(a.get('DATE (YYYYMMDD)') or '')
            try:
                if len(f) == 8 and f.isdigit() and float(a['MinMapLevel']) <= 18 <= float(a['MaxMapLevel']) and (mejor is None or float(a['DrawOrder']) > mejor[0]):
                    mejor = float(a['DrawOrder']), f'{f[:4]}-{f[4:6]}-{f[6:]}', a.get('SOURCE'), a.get('RESOLUTION (M)')
            except (KeyError, ValueError, TypeError):
                continue
        return mejor
    pts = [(s + (t - s) * (i + .5) / n, o + (e - o) * (j + .5) / n) for i in range(n) for j in range(n)]
    try:
        with ThreadPoolExecutor(5) as ex:
            return [x for x in ex.map(una, pts) if x]
    except Exception:
        return []
