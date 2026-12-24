"""Acceso HTTP compartido: peticiones, catalogos STAC y mosaicos de teselas."""
from __future__ import annotations
import concurrent.futures as cf
import io
import math

import requests
from PIL import Image

from constants import GML_VERSION

CABECERAS = {"User-Agent": f"GeoMapLab/{GML_VERSION}"}
EARTH_SEARCH = "https://earth-search.aws.element84.com/v1/search"
RADIO_MERCATOR = 6378137.0
_CIRCUNFERENCIA = 2 * math.pi * RADIO_MERCATOR


def pedir(url: str, *, timeout=60, **kwargs) -> requests.Response:
    respuesta = requests.get(url, headers=CABECERAS, timeout=timeout, **kwargs)
    respuesta.raise_for_status()
    return respuesta


def pedir_json(url: str, *, timeout=60, **kwargs):
    return pedir(url, timeout=timeout, **kwargs).json()


def buscar_stac(cuerpo: dict, url: str = EARTH_SEARCH, timeout=60) -> list:
    respuesta = requests.post(url, json=cuerpo, headers=CABECERAS, timeout=timeout)
    respuesta.raise_for_status()
    return respuesta.json().get("features", [])


def lonlat_a_mercator(lon: float, lat: float) -> tuple[float, float]:
    lat = max(min(lat, 85.05112878), -85.05112878)
    return RADIO_MERCATOR * math.radians(lon), RADIO_MERCATOR * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def mosaico_xyz(plantilla: str, bbox3857, ancho: int, alto: int, zoom_max: int = 22, max_teselas: int = 400) -> Image.Image | None:
    """Arma una imagen RGBA del bbox (Web Mercator) a partir de teselas {z}/{x}/{y}."""
    xmin, ymin, xmax, ymax = bbox3857
    mpp = (xmax - xmin) / ancho
    zoom = min(zoom_max, max(0, math.ceil(math.log2(_CIRCUNFERENCIA / 256 / mpp))))
    while True:
        lado = _CIRCUNFERENCIA / 2 ** zoom
        x0 = int((xmin + _CIRCUNFERENCIA / 2) // lado)
        x1 = int((xmax + _CIRCUNFERENCIA / 2 - 1e-6) // lado)
        y0 = int((_CIRCUNFERENCIA / 2 - ymax) // lado)
        y1 = int((_CIRCUNFERENCIA / 2 - ymin - 1e-6) // lado)
        if (x1 - x0 + 1) * (y1 - y0 + 1) <= max_teselas or zoom == 0:
            break
        zoom -= 1

    def bajar(posicion):
        x, y = posicion
        try:
            r = requests.get(plantilla.format(z=zoom, x=x, y=y), headers=CABECERAS, timeout=40)
            if r.status_code == 200:
                return posicion, Image.open(io.BytesIO(r.content)).convert("RGBA")
        except (requests.RequestException, OSError):
            pass
        return posicion, None

    lienzo = Image.new("RGBA", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256), (0, 0, 0, 0))
    recibidas = 0
    with cf.ThreadPoolExecutor(max_workers=6) as ejecutor:
        for (x, y), tesela in ejecutor.map(bajar, [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]):
            if tesela is not None:
                lienzo.paste(tesela.resize((256, 256)), ((x - x0) * 256, (y - y0) * 256))
                recibidas += 1
    if not recibidas:
        return None
    px = 256 / lado
    origen_x = x0 * lado - _CIRCUNFERENCIA / 2
    origen_y = _CIRCUNFERENCIA / 2 - y0 * lado
    caja = ((xmin - origen_x) * px, (origen_y - ymax) * px, (xmax - origen_x) * px, (origen_y - ymin) * px)
    return lienzo.resize((ancho, alto), Image.LANCZOS, box=caja)
