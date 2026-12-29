"""Relieve de terreno de 5 m del INEGI (hojas 1:10 000). Se bajan solo las hojas de la zona y quedan guardadas."""
from __future__ import annotations
import json
import re
import threading
import time
import zipfile

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from scipy.ndimage import distance_transform_edt

from .idioma import i18n
from . import rejilla as RJ
from . import temporal
from .nucleo import CACHE, escribir_json, reemplazar, sesion

BASE = 'https://www.inegi.org.mx/app/geo2/elevacionesmex/'
MEDIO = 3300, 3900                                                    # medio ancho y medio alto de una hoja en Web Mercator, con holgura
MAX_HOJAS = 60
_lock = threading.Lock()
_listas: dict[tuple, list] = {}
sin_hoja: dict = {}                                                   # hojas que el INEGI no publica en BIL, por caja: ahí queda un hueco y hay que decirlo
_t = Transformer.from_crs(4326, 3857, always_xy=True)


def _post(ruta, datos):
    r = sesion().post(BASE + ruta, data=datos, timeout=90)
    if r.status_code != 200:
        raise RuntimeError(i18n('El INEGI respondió {0}. Inténtalo más tarde o usa el relieve Copernicus.', r.status_code))
    try:
        return r.json() or []
    except ValueError as e:
        raise RuntimeError(i18n('El INEGI respondió algo inesperado.')) from e


def indice():
    r = CACHE / 'inegi_hojas_T5.json'
    if r.exists() and time.time() - r.stat().st_mtime < 180 * 86400:
        return json.loads(r.read_text(encoding='utf-8'))
    d = [[q['cve'], float(q['x']), float(q['y'])] for q in _post('getFormato10k.do', {'res': '5', 'mod': 'T'})]
    if len(d) < 1000:
        raise RuntimeError(i18n('El INEGI no entregó la lista de hojas.'))
    escribir_json(r, d)
    return d


def hojas(caja):
    """Claves de las hojas que tocan la caja (oeste, sur, este, norte)."""
    x0, y0 = _t.transform(caja[0], caja[1])
    x1, y1 = _t.transform(caja[2], caja[3])
    return [c for c, x, y in indice() if x0 - MEDIO[0] <= x <= x1 + MEDIO[0] and y0 - MEDIO[1] <= y <= y1 + MEDIO[1]]


def elegir(opciones):
    """La edición más reciente que tenga formato BIL, el único que trae la referencia completa."""
    o = [q for q in opciones if '_b.zip' in (q.get('archivo') or '') and str(q.get('url_descarga', '')).startswith('https://www.inegi.org.mx/')]
    return max(o, key=lambda q: int(q.get('edicion') or 0)) if o else None


def bajar(clave):
    ruta = temporal.carpeta() / 'inegi5' / f'{clave}.tif'
    if ruta.exists():
        return ruta
    ruta.parent.mkdir(exist_ok=True)
    q = elegir(_post('getF10KDescarga.do', {'res': '5', 'mod': 'T', 'cve': clave}))
    if not q:
        return None
    paq = ruta.with_suffix(f'.{threading.get_ident()}.zip')
    with sesion().get(q['url_descarga'] + '_b.zip', timeout=180, stream=True) as r, open(paq, 'wb') as f:
        for b in r.iter_content(1 << 20):
            f.write(b)
    if not zipfile.is_zipfile(paq):
        raise RuntimeError(i18n('El INEGI no entregó la hoja {0}.', clave))
    with zipfile.ZipFile(paq) as z:
        n = {re.sub(r'.*/', '', i).lower().rsplit('.', 1)[-1]: i for i in z.namelist() if i.lower().endswith(('.bil', '.hdr', '.prj'))}
        if len(n) != 3 or z.getinfo(n['bil']).file_size > 3e8:
            raise RuntimeError(i18n('La hoja {0} viene en un formato distinto.', clave))
        h = dict(l.split(None, 1) for l in z.read(n['hdr']).decode('latin-1').splitlines() if len(l.split(None, 1)) == 2)
        zona = re.search(r'UTM_Zone_(\d+)N', z.read(n['prj']).decode('latin-1'))
        if not zona or h.get('PIXELTYPE', '').strip() != 'FLOAT' or h.get('BYTEORDER', '').strip() != 'I':
            raise RuntimeError(i18n('La hoja {0} viene en un formato distinto.', clave))
        a = np.frombuffer(z.read(n['bil']), '<f4').reshape(int(h['NROWS']), int(h['NCOLS'])).copy()
    paq.unlink(missing_ok=True)
    a[~np.isfinite(a) | (a < -500) | (a > 6000)] = np.nan
    dx, dy = float(h['XDIM']), float(h['YDIM'])
    tr = rasterio.transform.from_origin(float(h['ULXMAP']) - dx / 2, float(h['ULYMAP']) + dy / 2, dx, dy)
    tmp = ruta.with_suffix(f'.{threading.get_ident()}.tmp')
    with rasterio.open(tmp, 'w', driver='GTiff', width=a.shape[1], height=a.shape[0], count=1, dtype='float32', crs=f'EPSG:{32600 + int(zona[1])}', transform=tr, nodata=float('nan'), tiled=True, compress='deflate', predictor=3) as d:
        d.write(a, 1)
        d.build_overviews([2, 4, 8, 16], Resampling.average)
        d.update_tags(hoja=clave, edicion=str(q.get('edicion')), datum=str(q.get('datum')))
    p = ruta.with_name(f'{clave}_peso.tif')
    with rasterio.open(p, 'w', driver='GTiff', width=a.shape[1], height=a.shape[0], count=1, dtype='float32', crs=f'EPSG:{32600 + int(zona[1])}', transform=tr, nodata=-1, tiled=True, compress='deflate', predictor=3) as d:
        d.write(pesos(np.isfinite(a)), 1)
        d.build_overviews([2, 4, 8, 16], Resampling.average)
    reemplazar(tmp, ruta)
    return ruta


def preparar(caja, trabajo=None):
    k = str(temporal.carpeta()), *(round(x, 6) for x in caja)         # las hojas viven lo que dura la corrida
    with _lock:
        if k in _listas:
            return _listas[k]
        cl = hojas(caja)
        if not cl:
            raise RuntimeError(i18n('El INEGI no tiene relieve de 5 m en esta zona. Usa el relieve Copernicus.'))
        if len(cl) > MAX_HOJAS:
            raise RuntimeError(i18n('La zona necesita {0} hojas del INEGI. Usa un área menor o el relieve Copernicus.', len(cl)))
        r, falta = [], []
        for i, c in enumerate(cl):
            if trabajo:
                trabajo.revisar()
                trabajo.texto = i18n('Relieve: hoja {0} de {1} del INEGI', i + 1, len(cl))
            p = bajar(c)
            if p:
                r.append(str(p))
            else:
                falta.append(c)
        if not r:
            raise RuntimeError(i18n('El INEGI no tiene relieve de 5 m en esta zona. Usa el relieve Copernicus.'))
        _listas[k], sin_hoja[k[1:]] = r, falta
        return r


def aviso(caja):
    """Texto para el usuario si a la zona le faltan hojas; vacío si está completa."""
    f = sin_hoja.get(tuple(round(x, 6) for x in caja)) or []
    return i18n('El INEGI no publica {0} {1} en el formato que se puede leer: esa parte del mapa queda sin dato. Con el relieve Copernicus sale completa.', i18n('las hojas') if len(f) > 1 else i18n('la hoja'), ', '.join(f)) if f else ''


def pesos(valido, orilla=10, mezcla=60):
    """Confianza de cada celda según su distancia al borde de la hoja: las orillas traen saltos, y las hojas vecinas se traslapan unos 400 m."""
    d = distance_transform_edt(np.pad(valido, 1))[1:-1, 1:-1]
    return np.clip((d - orilla) / mezcla, 0, 1).astype('f4')


def elevacion(rej, v, rutas):
    """Une las hojas mezclándolas en el traslape. Donde solo hay orilla de una hoja, se usa tal cual."""
    forma = int(v.height), int(v.width)
    suma, peso, suelta = np.zeros(forma, 'f8'), np.zeros(forma, 'f8'), np.full(forma, np.nan, 'f4')
    for r in rutas:
        z = RJ.leer(r, rej, v, nodata=float('nan'), remuestreo=Resampling.cubic if rej.res < 5 else Resampling.bilinear)
        ok = np.isfinite(z)
        if not ok.any():
            continue
        w = np.nan_to_num(RJ.leer(r.replace('.tif', '_peso.tif'), rej, v, nodata=-1)) * ok
        suma += np.where(ok, z, 0) * w
        peso += w
        suelta = np.where(np.isfinite(suelta), suelta, z)
    with np.errstate(all='ignore'):
        return np.where(peso > 1e-3, suma / peso, suelta).astype('f4')
