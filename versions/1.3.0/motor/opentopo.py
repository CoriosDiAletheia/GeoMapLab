"""Elevation from OpenTopography. It needs the user's own API key (Settings, API keys). https://portal.opentopography.org/apidocs/"""
from __future__ import annotations
import hashlib

import numpy as np
import rasterio
from rasterio.enums import Resampling

from . import claves, temporal
from . import rejilla as RJ
from .idioma import i18n
from .nucleo import VERSION

BASE = 'https://portal.opentopography.org/API/'
# código: (nombre, metros, tope en km², licencia, qué mide)
DATOS = {
    'NASADEM': ('NASADEM', 30, 450000, 'Dominio público, NASA LP DAAC; vía OpenTopography', 'NASADEM: altura de la superficie en 2000 sobre el geoide EGM96, de 56° S a 60° N.'),
    'SRTMGL1': ('SRTM GL1', 30, 450000, 'Dominio público, NASA; vía OpenTopography', 'SRTM GL1: altura de la superficie en 2000 sobre el geoide EGM96, de 56° S a 60° N.'),
    'AW3D30': ('ALOS World 3D', 30, 450000, '© JAXA, uso libre con crédito; vía OpenTopography', 'ALOS World 3D: altura de la superficie (incluye árboles y edificios) sobre el geoide EGM96.'),
    'GEDTM30': ('GEDTM30', 30, 450000, 'CC-BY 4.0; vía OpenTopography', 'GEDTM30: altura estimada del terreno, sin árboles ni edificios.'),
    'ANADEM': ('ANADEM', 30, 450000, 'Uso con cita (Laipelt et al., 2024); vía OpenTopography', 'ANADEM: altura estimada del terreno en Sudamérica, sin árboles.'),
    'EU_DTM': ('EU-DTM', 30, 450000, 'CC-BY 4.0; vía OpenTopography', 'EU-DTM: altura estimada del terreno en Europa, sin árboles ni edificios.'),
    'USGS10m': ('USGS 3DEP', 10, 25000, 'Dominio público, USGS; vía OpenTopography', 'USGS 3DEP de 1/3 de segundo de arco: altura del terreno en Estados Unidos, sin árboles ni edificios.'),
}


def codigo(relieve) -> str:
    """'ot:NASADEM' → 'NASADEM'. Vacío si el relieve elegido es otro."""
    c = str(relieve or '')
    return c[3:] if c.startswith('ot:') and c[3:] in DATOS else ''


def _pide(ruta, params, **kw):
    """La clave viaja en la dirección porque así lo pide el servicio: ningún error puede mostrarla."""
    import requests
    k = claves.leer('opentopography')
    if not k:
        raise RuntimeError(i18n('Este relieve necesita tu clave de OpenTopography. Ponla en Ajustes, Claves API.'))
    try:
        r = requests.get(BASE + ruta, params={**params, 'API_Key': k}, headers={'User-Agent': f'GeoMapLab/{VERSION}'}, timeout=300, **kw)
    except requests.RequestException:
        raise RuntimeError(i18n('{0} no respondió. Revisa la conexión.', 'OpenTopography')) from None
    if r.status_code == 401:
        raise RuntimeError(i18n('OpenTopography no aceptó la clave, o llegaste a tu límite diario. Revísala en Ajustes, Claves API.'))
    if r.status_code == 204:
        raise RuntimeError(i18n('Ese relieve no cubre esta zona. Elige otro.'))
    if r.status_code != 200:
        raise RuntimeError(i18n('El servicio respondió {0}', f'{r.status_code}. {claves.ocultar(r.text[:200])}'))
    return r


def probar() -> dict:
    """Una consulta mínima: la altura de un punto."""
    r = _pide('v1/elevation', {'longitude': -103.62, 'latitude': 19.51, 'dataset': 'COP30'})
    return {'ok': r.status_code == 200}


def preparar(cod: str, caja, trabajo=None) -> str:
    """Baja el recorte una sola vez por corrida y devuelve la ruta del archivo."""
    nombre, res, tope, *_ = DATOS[cod]
    m = 4 * res / 111320
    o, s, e, n = caja[0] - m, max(caja[1] - m, -90), caja[2] + m, min(caja[3] + m, 90)
    km2 = (e - o) * 111.32 * np.cos(np.radians((s + n) / 2)) * (n - s) * 110.57
    if km2 > tope:
        raise RuntimeError(i18n('{0} entrega hasta {1} km² por consulta y la zona mide {2}. Usa un área menor o el relieve Copernicus.', nombre, f'{tope:,}', f'{km2:,.0f}'))
    ruta = temporal.carpeta() / f"ot_{cod}_{hashlib.sha1(repr([round(x, 6) for x in (o, s, e, n)]).encode()).hexdigest()[:12]}.tif"
    if ruta.exists():
        return str(ruta)
    if trabajo:
        trabajo.texto = i18n('Relieve: descargando {0} de OpenTopography', nombre)
    usgs = cod.startswith('USGS')
    r = _pide('usgsdem' if usgs else 'globaldem', {'datasetName' if usgs else 'demtype': cod, 'south': s, 'north': n, 'west': o, 'east': e, 'outputFormat': 'GTiff'}, stream=True)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix('.parcial')
    with open(tmp, 'wb') as f:
        for b in r.iter_content(1 << 20):
            f.write(b)
            if trabajo:
                trabajo.revisar()
    try:
        with rasterio.open(tmp) as d:
            if d.crs is None or d.width < 2 or d.height < 2:
                raise rasterio.errors.RasterioIOError('vacío')
    except rasterio.errors.RasterioIOError:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(i18n('Ese relieve no cubre esta zona. Elige otro.')) from None
    tmp.replace(ruta)
    return str(ruta)


def elevacion(rej, v, ruta: str, res: float):
    with rasterio.open(ruta) as d:
        nd = d.nodata
    a = RJ.leer(ruta, rej, v, remuestreo=Resampling.cubic if rej.res < res else Resampling.bilinear, nodata=-32768 if nd is None else nd)
    a[(a < -12000) | (a > 9000)] = np.nan
    return a


def lector(relieve, rej, trabajo=None, avisos=None):
    """Función que lee el relieve elegido por bloques: Copernicus, INEGI u OpenTopography."""
    from . import fuentes, inegi
    if relieve == 'inegi5':
        hojas = inegi.preparar(rej.caja, trabajo)
        a = inegi.aviso(rej.caja)
        if a and avisos is not None and a not in avisos:
            avisos.append(a)
        return lambda v: inegi.elevacion(rej, v, hojas)
    c = codigo(relieve)
    if c:
        ruta = preparar(c, rej.caja, trabajo)
        return lambda v: elevacion(rej, v, ruta, DATOS[c][1])
    return lambda v: fuentes.elevacion(rej, v)
