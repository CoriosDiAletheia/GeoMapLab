from __future__ import annotations
import concurrent.futures as cf
import datetime as dt
import hashlib
import io
import json
import math
import multiprocessing
import os
import platform
import struct
import subprocess
import threading
import time
import warnings
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
import tkinter as tk
import matplotlib
matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from matplotlib.colors import LightSource
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import rasterio
import rasterio.crs
import rasterio.warp
import rasterio.windows
import requests
from rasterio.enums import Resampling
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import uniform_filter, zoom as ndimage_zoom
try:
    from pyproj import Transformer
    HAS_PYPROJ = True
except ImportError:
    HAS_PYPROJ = False
try:
    import plotly.graph_objects as go
    HAS_PLOTLY = True
except ImportError:
    HAS_PLOTLY = False
try:
    import pyvista as pv
    HAS_PYVISTA = True
except ImportError:
    HAS_PYVISTA = False

HAS_GPU = False
GPU_INFO = "CPU (numpy)"
try:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import cupy as _cupy
    _cupy.cuda.runtime.getDeviceCount()
    xp = _cupy
    HAS_GPU = True
    try:
        _dev = _cupy.cuda.Device()
        GPU_INFO = f"CUDA GPU detected: {_cupy.cuda.runtime.getDeviceProperties(_dev.id)['name'].decode()}"
    except Exception:
        GPU_INFO = 'CUDA GPU detected (cupy)'
except Exception:
    xp = np

CPU_WORKERS = max(1, (os.cpu_count() or 2) - 1)
TILE_DOWNLOAD_WORKERS = 6

GML_VERSION = "GMLv0.5.1"
APP_NAME = f"GeoMapLab {GML_VERSION}"
CONFIG_FILE = Path.home() / ".geomaplab_0.5.1.json"
DEFAULT_OUTDIR = Path(os.environ.get("PUBLIC", str(Path.home()))) / "GeoMapLab"
DEFAULT_OUTDIR.mkdir(parents=True, exist_ok=True)

ESRI_MAX_IMAGE_DIMENSION = 4096
ESRI_MIN_IMAGE_DIMENSION = 256
ORTHO_MAP_TYPE = 'HD satellite orthophoto (multi-source mosaic)'
FUENTE_AUTOMATICA = 'Automatic (combines sources)'

PRESENTACION_DEFAULT = {
    "modo_solo_imagen": False,
    "mostrar_puntos": True,
    "mostrar_escala_norte": True,
    "mostrar_grid": True,
    "mostrar_atribucion": True,
    "mostrar_titulo": True,
}

IMAGE_SOURCES = {
    "Esri World Imagery (global)": {
        "kind": "arcgis_export",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export",
        "srs": 3857,
        "nota": 'Global Maxar/aerial mosaic. It can reach 15-30 cm/px in urban areas and Community sites; in rural areas it may be 0.6-1 m/px or lower quality.',
    },
    'USGS NAIP (USA)': {
        "kind": "arcgis_export",
        "url": "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPPlus/ImageServer/exportImage",
        "srs": 3857,
        "nota": 'USDA/USGS NAIP program, public domain. Typical native resolution 30-60 cm/px, continental USA.',
    },
    'INEGI orthophoto (Mexico)': {
        "kind": "wms",
        "url": "https://gaia.inegi.org.mx/NLB/tunnel/wms/wms61",
        "layer": "ortofotos",
        "srs": 4326,
        "nota": 'Public INEGI WMS service. Typical native resolution 30-50 cm/px depending on the flight coverage.',
    },
    "Copernicus Sentinel-2 (global)": {
        "kind": "sentinel2",
        "stac_url": "https://earth-search.aws.element84.com/v1/search",
        "collection": "sentinel-2-l2a",
        "nota": 'ESA Copernicus satellite through the public AWS Earth Search catalog (no API key). Native resolution 10 m/px, global coverage every ~5 days. Much less detail than Esri/INEGI/NAIP; useful as a uniform fallback where there is no other high-resolution coverage.',
    },
}
DEFAULT_IMAGE_SOURCE = FUENTE_AUTOMATICA
_BBOX_MEXICO = (14.0, -118.5, 33.0, -86.0)
_BBOX_USA = (24.0, -125.0, 50.0, -66.0)

DATASETS_PRIORITY = [
    ("Copernicus GLO-30", "COP30", 30, "global"),
    ("NASADEM", "NASADEM", 30, "lat ±60°"),
    ("SRTM GL1 (30 m)", "SRTMGL1", 30, "lat ±60°"),
    ("ALOS World 3D 30m", "AW3D30", 30, "global"),
    ("Copernicus GLO-90", "COP90", 90, "global"),
    ("SRTM GL3 (90 m)", "SRTMGL3", 90, "lat ±60°"),
    ("SRTM15+ v2.1", "SRTMGL1", 500, "global+bati"),
    ("GEBCO IceTopo", "GEBCOIceTopo", 500, "global+hielo"),
]
DATASETS_DICT = {item[0]: item for item in DATASETS_PRIORITY}
DATASETS_LABELS = ["Auto"] + [item[0] for item in DATASETS_PRIORITY]

MAP_TYPES = [
    'Shaded topography', 'Multidirectional hillshade', 'Hypsometric',
    'Contour lines', 'Relief + contours', 'Grayscale elevation',
    'Scientific hybrid map', 'Slope', 'Aspect',
    'Profile curvature', 'Plan curvature', 'TPI (roughness)', "TRI",
    'Drainage network', 'Topographic profile', 'Visibility map',
    ORTHO_MAP_TYPE,
    '3D surface', '3D shaded', 'Interactive 3D (Plotly)',
    'Interactive 3D (PyVista)', 'Export STL', 'Export OBJ',
    'Export PLY', 'Cividis palette', 'Magma palette', 'Plasma palette',
    'Viridis palette', 'RdYlGn palette',
]

PRESET_MAP = {
    'Quick view': ['Shaded topography', 'Hypsometric'],
    'Geomorphological analysis': [
        'Shaded topography', 'Slope', 'Aspect',
        'Profile curvature', 'Plan curvature', 'TPI (roughness)', "TRI",
        'Drainage network',
    ],
    'Full cartography': [
        'Shaded topography', 'Multidirectional hillshade', 'Contour lines',
        'Relief + contours', 'Hypsometric', 'Scientific hybrid map', ORTHO_MAP_TYPE,
    ],
    'HD orthophoto': [ORTHO_MAP_TYPE],
    '3D mode': ['3D surface', '3D shaded', 'Interactive 3D (Plotly)', 'Export STL', 'Export OBJ'],
    'All 2D': [item for item in MAP_TYPES if "3D" not in item and 'Export' not in item],
}

QUALITY_LIMITS = {
    'Slope': 200, 'Aspect': 200,
    'Profile curvature': 200, 'Plan curvature': 200,
    'TPI (roughness)': 200, "TRI": 200,
    'Drainage network': 150, 'Topographic profile': 300,
    'Visibility map': 300, 'Contour lines': 300,
    'Relief + contours': 300, '3D surface': 500,
    '3D shaded': 500, 'Interactive 3D (Plotly)': 500,
    'Interactive 3D (PyVista)': 500, 'Export STL': 500,
    'Export OBJ': 500, 'Export PLY': 500,
}

COLORMAPS_PALETA = {
    'Cividis palette': "cividis", 'Magma palette': "magma",
    'Plasma palette': "plasma", 'Viridis palette': "viridis",
    'RdYlGn palette': "RdYlGn",
}

DEFAULT_COORDS = 'place name, latitude, longitude\nEXAMPLE:\nColima volcano, 19.51250, -103.61750\nMore coordinates can be added like this:\nNevado de Colima, 19.56310, -103.60830\nLa Maria lagoon, 19.45770, -103.70710\nDelete all this text and add the place(s) to map'

def _extent_mercator(region: dict) -> tuple[float, float, float, float]:
    def project_x(longitude: float) -> float:
        return 6378137.0 * math.radians(longitude)

    def project_y(latitude: float) -> float:
        latitude = max(min(latitude, 85.05112878), -85.05112878)
        return 6378137.0 * math.log(math.tan(math.pi / 4 + math.radians(latitude) / 2))

    return project_x(region["west"]), project_y(region["south"]), project_x(region["east"]), project_y(region["north"])

def nice_scale_length(width_km: float) -> float:
    target = max(width_km / 5, 0.01)
    exponent = math.floor(math.log10(target))
    base = target / 10 ** exponent
    if base <= 1:
        step = 1
    elif base <= 2:
        step = 2
    elif base <= 5:
        step = 5
    else:
        step = 10
    return step * 10 ** exponent

def _font(size: int):
    for candidate in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()
def annotate_ortho(image: Image.Image, region: dict, title: str, output_ground_m_per_px: float, fuente_nombre: str = "", presentacion: dict | None = None) -> Image.Image:
    presentacion = {**PRESENTACION_DEFAULT, **(presentacion or {})}
    image = image.convert("RGB")

    if presentacion.get("modo_solo_imagen"):
        return image

    width, height = image.size
    left, top, right, bottom = 110, 55, 30, 85
    if not presentacion.get("mostrar_titulo", True):
        top = 20
    if not presentacion.get("mostrar_grid", True):
        left, right, bottom = 20, 20, 20

    canvas = Image.new("RGB", (width + left + right, height + top + bottom), "#101820")
    canvas.paste(image, (left, top))
    draw = ImageDraw.Draw(canvas)
    font = _font(max(13, min(21, width // 150)))
    small = _font(max(11, min(17, width // 190)))
    title_font = _font(max(15, min(25, width // 110)))
    x0, y0, x1, y1 = left, top, left + width, top + height

    draw.rectangle((x0 - 1, y0 - 1, x1, y1), outline="#f2f2f2", width=2)

    if presentacion.get("mostrar_titulo", True):
        draw.text((x0, 13), title, fill="white", font=title_font)
        draw.text((x1 - 205, 17), f"{region['width_km']:.2f} × {region['height_km']:.2f} km", fill="#c8e7ff", font=small)

    if presentacion.get("mostrar_grid", True):
        grid_color = (255, 255, 255, 105)
        for step in range(1, 5):
            px = x0 + int(width * step / 5)
            py = y0 + int(height * step / 5)
            draw.line((px, y0, px, y1), fill=grid_color, width=1)
            draw.line((x0, py, x1, py), fill=grid_color, width=1)
            longitude = region["west"] + (region["east"] - region["west"]) * step / 5
            latitude = region["north"] - (region["north"] - region["south"]) * step / 5
            draw.text((px - 35, y1 + 8), f"{longitude:.4f}°", fill="white", font=small)
            draw.text((8, py - 7), f"{latitude:.4f}°", fill="white", font=small)
        draw.text((x0 - 2, y1 + 8), f"{region['west']:.4f}°", fill="white", font=small)
        draw.text((x1 - 68, y1 + 8), f"{region['east']:.4f}°", fill="white", font=small)
        draw.text((8, y0 - 6), f"{region['north']:.4f}°", fill="white", font=small)
        draw.text((8, y1 - 10), f"{region['south']:.4f}°", fill="white", font=small)

    if presentacion.get("mostrar_escala_norte", True):
        scale_km = nice_scale_length(region["width_km"])
        scale_pixels = max(25, min(int(width * scale_km / region["width_km"]), int(width * 0.55)))
        sx, sy = x0 + 35, y1 - 35
        draw.line((sx, sy, sx + scale_pixels, sy), fill="black", width=8)
        draw.line((sx, sy, sx + scale_pixels, sy), fill="white", width=4)
        draw.line((sx, sy - 9, sx, sy + 9), fill="white", width=3)
        draw.line((sx + scale_pixels, sy - 9, sx + scale_pixels, sy + 9), fill="white", width=3)
        unit_label = f"{scale_km:g} km" if scale_km >= 1 else f"{scale_km * 1000:g} m"
        draw.rectangle((sx + scale_pixels // 2 - 38, sy - 30, sx + scale_pixels // 2 + 38, sy - 9), fill="#101820")
        draw.text((sx + scale_pixels // 2 - 25, sy - 29), unit_label, fill="white", font=small)

        nx, ny = x1 - 55, y0 + 75
        draw.polygon([(nx, ny - 40), (nx - 12, ny + 22), (nx, ny + 13), (nx + 12, ny + 22)], fill="white", outline="black")
        draw.text((nx - 6, ny + 28), "N", fill="white", font=font)

    if presentacion.get("mostrar_atribucion", True):
        nombre_fuente = fuente_nombre or 'Unknown source'
        footer = f"Source: {nombre_fuente} | Output: ~{output_ground_m_per_px:.2f} m/px | {dt.datetime.now():%Y-%m-%d %H:%M} | GeoMapLab {GML_VERSION}"
        draw.text((x0, y1 + 8), footer, fill="#c8e7ff", font=small)

    return canvas


MAX_TILE_PX = ESRI_MAX_IMAGE_DIMENSION
MAX_TOTAL_PIXELS_LADO = 16384
OVERLAP_PX = 80
BASE_LAYER_PX = 1600
COLOR_MEAN_SHIFT_MAX = 45.0
COLOR_STD_RATIO_RANGE = (0.6, 1.7)
SHARPNESS_BLEND = 0.6


def region_size_metros(region: dict) -> tuple[float, float]:
    xmin, ymin, xmax, ymax = _extent_mercator(region)
    return abs(xmax - xmin), abs(ymax - ymin)


def calcular_pixeles_desde_metros(width_m: float, height_m: float, modo: str, valor: float, max_lado_px: int = MAX_TOTAL_PIXELS_LADO) -> tuple[int, int, float]:
    width_m = max(float(width_m), 1.0)
    height_m = max(float(height_m), 1.0)
    ratio = width_m / height_m
    if modo == "resolucion_cm":
        target_m_per_px = max(float(valor), 0.005) / 100.0
        total_width_px = width_m / target_m_per_px
        total_height_px = height_m / target_m_per_px
    else:
        long_side = max(float(valor), ESRI_MIN_IMAGE_DIMENSION)
        if ratio >= 1:
            total_width_px = long_side
            total_height_px = long_side / ratio
        else:
            total_height_px = long_side
            total_width_px = long_side * ratio
    long_side_final = max(total_width_px, total_height_px)
    if long_side_final > max_lado_px:
        factor = max_lado_px / long_side_final
        total_width_px *= factor
        total_height_px *= factor
    total_width_px = max(ESRI_MIN_IMAGE_DIMENSION, int(round(total_width_px)))
    total_height_px = max(ESRI_MIN_IMAGE_DIMENSION, int(round(total_height_px)))
    m_per_px = max(width_m / total_width_px, height_m / total_height_px)
    return total_width_px, total_height_px, m_per_px


def calcular_pixeles_objetivo(region: dict, modo: str, valor: float, max_lado_px: int = MAX_TOTAL_PIXELS_LADO) -> tuple[int, int, float]:
    width_m, height_m = region_size_metros(region)
    return calcular_pixeles_desde_metros(width_m, height_m, modo, valor, max_lado_px)


def calcular_pixeles_desde_km(width_km: float, height_km: float, modo: str, valor: float, max_lado_px: int = MAX_TOTAL_PIXELS_LADO) -> tuple[int, int, float]:
    return calcular_pixeles_desde_metros(width_km * 1000.0, height_km * 1000.0, modo, valor, max_lado_px)


def planear_teselas(total_width_px: int, total_height_px: int, max_tile: int = MAX_TILE_PX) -> dict:
    tiles_x = max(1, math.ceil(total_width_px / max_tile))
    tiles_y = max(1, math.ceil(total_height_px / max_tile))
    base_w = total_width_px // tiles_x
    base_h = total_height_px // tiles_y
    columnas, acumulado = [], 0
    for i in range(tiles_x):
        ancho = base_w if i < tiles_x - 1 else total_width_px - acumulado
        columnas.append(ancho)
        acumulado += ancho
    filas, acumulado = [], 0
    for j in range(tiles_y):
        alto = base_h if j < tiles_y - 1 else total_height_px - acumulado
        filas.append(alto)
        acumulado += alto
    return {"tiles_x": tiles_x, "tiles_y": tiles_y, "columnas": columnas, "filas": filas}


def _bbox_mercator_por_fraccion(xmin, ymin, xmax, ymax, frac_x0, frac_x1, frac_y0, frac_y1):
    tile_xmin = xmin + frac_x0 * (xmax - xmin)
    tile_xmax = xmin + frac_x1 * (xmax - xmin)
    tile_ymax = ymax - frac_y0 * (ymax - ymin)
    tile_ymin = ymax - frac_y1 * (ymax - ymin)
    return tile_xmin, tile_ymin, tile_xmax, tile_ymax


def _tile_bbox_mercator(xmin, ymin, xmax, ymax, columnas, filas, col_index, row_index):
    total_w_px, total_h_px = sum(columnas), sum(filas)
    x0_px = sum(columnas[:col_index])
    x1_px = x0_px + columnas[col_index]
    y0_px = sum(filas[:row_index])
    y1_px = y0_px + filas[row_index]
    return _bbox_mercator_por_fraccion(xmin, ymin, xmax, ymax, x0_px / total_w_px, x1_px / total_w_px, y0_px / total_h_px, y1_px / total_h_px)


def _tile_geometria_con_solape(xmin, ymin, xmax, ymax, columnas, filas, col_index, row_index, overlap_px=OVERLAP_PX):
    tiles_x, tiles_y = len(columnas), len(filas)
    total_w_px, total_h_px = sum(columnas), sum(filas)
    tile_w, tile_h = columnas[col_index], filas[row_index]
    x0_px = sum(columnas[:col_index])
    y0_px = sum(filas[:row_index])

    left_pad = overlap_px if col_index > 0 else 0
    right_pad = overlap_px if col_index < tiles_x - 1 else 0
    top_pad = overlap_px if row_index > 0 else 0
    bottom_pad = overlap_px if row_index < tiles_y - 1 else 0

    x0_ext_px = x0_px - left_pad
    x1_ext_px = x0_px + tile_w + right_pad
    y0_ext_px = y0_px - top_pad
    y1_ext_px = y0_px + tile_h + bottom_pad

    bbox = _bbox_mercator_por_fraccion(
        xmin, ymin, xmax, ymax,
        x0_ext_px / total_w_px, x1_ext_px / total_w_px,
        y0_ext_px / total_h_px, y1_ext_px / total_h_px,
    )
    ancho_ext = tile_w + left_pad + right_pad
    alto_ext = tile_h + top_pad + bottom_pad
    return bbox, ancho_ext, alto_ext, left_pad, top_pad, right_pad, bottom_pad


def _smoothstep(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _peso_pluma(ancho_ext, alto_ext, left_pad, top_pad, right_pad, bottom_pad) -> np.ndarray:
    pesos = np.ones((alto_ext, ancho_ext), dtype=np.float32)
    xs = np.arange(ancho_ext)
    ys = np.arange(alto_ext)
    if left_pad > 0:
        pesos *= _smoothstep(xs / left_pad)[np.newaxis, :]
    if right_pad > 0:
        pesos *= _smoothstep((ancho_ext - 1 - xs) / right_pad)[np.newaxis, :]
    if top_pad > 0:
        pesos *= _smoothstep(ys / top_pad)[:, np.newaxis]
    if bottom_pad > 0:
        pesos *= _smoothstep((alto_ext - 1 - ys) / bottom_pad)[:, np.newaxis]
    return np.clip(pesos, 1e-4, 1.0)


def _mercator_to_wgs84_bbox(xmin, ymin, xmax, ymax):
    def unproject_x(x):
        return math.degrees(x / 6378137.0)

    def unproject_y(y):
        return math.degrees(2 * math.atan(math.exp(y / 6378137.0)) - math.pi / 2)

    return unproject_x(xmin), unproject_y(ymin), unproject_x(xmax), unproject_y(ymax)


def _es_tesela_valida(image: "Image.Image", umbral_desviacion: float = 6.0) -> bool:
    try:
        muestra = image.convert("L").resize((64, 64))
        array = np.asarray(muestra, dtype=float)
        return bool(array.std() > umbral_desviacion)
    except Exception:
        return True


def orden_fuentes_automatico(region: dict) -> list:
    lat = region.get("center_lat", 0.0)
    lon = region.get("center_lon", 0.0)
    candidatos = []
    lat_min, lon_min, lat_max, lon_max = _BBOX_MEXICO
    if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
        candidatos.append('INEGI orthophoto (Mexico)')
    lat_min, lon_min, lat_max, lon_max = _BBOX_USA
    if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
        candidatos.append('USGS NAIP (USA)')
    candidatos.append("Esri World Imagery (global)")
    vistos, orden = set(), []
    for nombre in candidatos:
        if nombre not in vistos:
            vistos.add(nombre)
            orden.append(nombre)
    return orden


def _peticion_generica(fuente: dict, bbox3857, width: int, height: int):
    if fuente["kind"] == "arcgis_export":
        xmin, ymin, xmax, ymax = bbox3857
        response = requests.get(
            fuente["url"],
            params={
                "bbox": f"{xmin},{ymin},{xmax},{ymax}", "bboxSR": fuente.get("srs", 3857),
                "imageSR": fuente.get("srs", 3857), "size": f"{width},{height}",
                "format": "png", "transparent": "false", "f": "image",
            },
            timeout=(20, 90),
        )
        if response.status_code == 200 and "image" in response.headers.get("Content-Type", "").lower():
            return Image.open(io.BytesIO(response.content)).convert("RGB")
        return None
    if fuente["kind"] == "wms":
        minx, miny, maxx, maxy = _mercator_to_wgs84_bbox(*bbox3857)
        response = requests.get(
            fuente["url"],
            params={
                "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap",
                "LAYERS": fuente.get("layer", ""), "STYLES": "", "SRS": "EPSG:4326",
                "BBOX": f"{minx},{miny},{maxx},{maxy}", "WIDTH": width, "HEIGHT": height,
                "FORMAT": "image/jpeg",
            },
            timeout=(20, 90),
        )
        if response.status_code == 200 and "image" in response.headers.get("Content-Type", "").lower():
            return Image.open(io.BytesIO(response.content)).convert("RGB")
        return None
    if fuente["kind"] == "sentinel2":
        return _fetch_sentinel2(fuente, bbox3857, width, height)
    return None


def _buscar_escena_sentinel2(fuente: dict, bbox4326):
    minx, miny, maxx, maxy = bbox4326
    try:
        response = requests.post(
            fuente["stac_url"],
            json={
                "collections": [fuente["collection"]],
                "bbox": [minx, miny, maxx, maxy],
                "limit": 1,
                "sortby": [{"field": "properties.eo:cloud_cover", "direction": "asc"}],
            },
            timeout=30,
        )
        response.raise_for_status()
        features = response.json().get("features", [])
        if not features:
            return None
        assets = features[0].get("assets", {})
        asset = assets.get("visual") or assets.get("visual-jp2")
        return asset.get("href") if asset else None
    except Exception:
        return None


def _fetch_sentinel2(fuente: dict, bbox3857, width: int, height: int):
    bbox4326 = _mercator_to_wgs84_bbox(*bbox3857)
    href = _buscar_escena_sentinel2(fuente, bbox4326)
    if not href:
        return None
    try:
        with rasterio.open(href) as dataset:
            minx, miny, maxx, maxy = rasterio.warp.transform_bounds("EPSG:4326", dataset.crs, *bbox4326)
            window = rasterio.windows.from_bounds(minx, miny, maxx, maxy, transform=dataset.transform)
            data = dataset.read(
                out_shape=(min(dataset.count, 3), height, width),
                window=window, resampling=Resampling.bilinear,
                boundless=True, fill_value=0,
            )
        if data.shape[0] < 3:
            return None
        array = np.transpose(data[:3], (1, 2, 0))
        if array.max() == 0:
            return None
        return Image.fromarray(array.astype("uint8"), mode="RGB")
    except Exception:
        return None


def _fetch_tile_una_fuente(fuente_nombre: str, bbox3857, width: int, height: int):
    fuente = IMAGE_SOURCES.get(fuente_nombre)
    if fuente is None:
        return None, False
    candidatos = [(width, height)] * 3 + [
        (max(ESRI_MIN_IMAGE_DIMENSION, int(width * 0.75)), max(ESRI_MIN_IMAGE_DIMENSION, int(height * 0.75))),
        (max(ESRI_MIN_IMAGE_DIMENSION, int(width * 0.5)), max(ESRI_MIN_IMAGE_DIMENSION, int(height * 0.5))),
    ]
    for w, h in candidatos:
        try:
            image = _peticion_generica(fuente, bbox3857, w, h)
            if image is not None and _es_tesela_valida(image):
                if (w, h) != (width, height):
                    image = image.resize((width, height), Image.LANCZOS)
                return image, (w, h) != (width, height)
        except requests.RequestException:
            pass
        time.sleep(0.5)
    return None, False


def _fetch_tile_con_fallback(fuentes_a_intentar: list, bbox3857, width: int, height: int):
    for fuente_nombre in fuentes_a_intentar:
        imagen, reescalada = _fetch_tile_una_fuente(fuente_nombre, bbox3857, width, height)
        if imagen is not None:
            return imagen, fuente_nombre, reescalada
    return None, None, False


def _descargar_capa_base(fuentes_por_tesela: list, region: dict, log_fn=None):
    xmin, ymin, xmax, ymax = _extent_mercator(region)
    width_m, height_m = abs(xmax - xmin), abs(ymax - ymin)
    ratio = max(width_m, 1.0) / max(height_m, 1.0)
    if ratio >= 1:
        base_w, base_h = BASE_LAYER_PX, max(ESRI_MIN_IMAGE_DIMENSION, int(BASE_LAYER_PX / ratio))
    else:
        base_h, base_w = BASE_LAYER_PX, max(ESRI_MIN_IMAGE_DIMENSION, int(BASE_LAYER_PX * ratio))
    for fuente_nombre in fuentes_por_tesela:
        imagen, _reesc = _fetch_tile_una_fuente(fuente_nombre, (xmin, ymin, xmax, ymax), base_w, base_h)
        if imagen is not None:
            if log_fn:
                log_fn(f"Fallback base layer obtained from {fuente_nombre} ({base_w}x{base_h}px).")
            return imagen, fuente_nombre
    if log_fn:
        log_fn('No fallback base layer could be obtained; a neutral gray will be used if tiles are missing.')
    return None, None


def _color_stats(array_rgb: np.ndarray):
    flat = array_rgb.reshape(-1, 3)
    return flat.mean(axis=0), flat.std(axis=0) + 1e-6


def _igualar_color(array_rgb: np.ndarray, mean_tile, std_tile, mean_ref, std_ref) -> np.ndarray:
    ratio_std = np.clip(std_ref / std_tile, *COLOR_STD_RATIO_RANGE)
    salida = (array_rgb - mean_tile) * ratio_std + mean_tile
    shift = np.clip(mean_ref - mean_tile, -COLOR_MEAN_SHIFT_MAX, COLOR_MEAN_SHIFT_MAX)
    salida = salida + shift
    return np.clip(salida, 0, 255)


def _nitidez(array_gray: np.ndarray) -> float:
    kernel = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], dtype=np.float32)
    from scipy.ndimage import convolve
    lap = convolve(array_gray.astype(np.float32), kernel, mode="reflect")
    return float(lap.var())


def _ajustar_nitidez(imagen: "Image.Image", nitidez_actual: float, nitidez_objetivo: float) -> "Image.Image":
    if nitidez_actual <= 1e-6 or nitidez_objetivo <= 1e-6:
        return imagen
    razon = nitidez_actual / nitidez_objetivo
    if razon > 1.25:
        radio = min(2.5, 0.4 * math.log(razon))
        return imagen.filter(ImageFilter.GaussianBlur(radius=max(0.3, radio)))
    if razon < 0.8:
        factor = min(1.6, 1.0 + SHARPNESS_BLEND * (1.0 - razon))
        return imagen.filter(ImageFilter.UnsharpMask(radius=2, percent=int(50 * factor), threshold=2))
    return imagen


def descargar_ortofoto_mosaico(
    region: dict,
    output_base,
    fuente_nombre: str = DEFAULT_IMAGE_SOURCE,
    modo: str = "pixeles_lado",
    valor: float = ESRI_MAX_IMAGE_DIMENSION,
    max_lado_total_px: int = MAX_TOTAL_PIXELS_LADO,
    log_fn=None,
    presentacion: dict | None = None,
) -> tuple[str, dict]:
    if fuente_nombre == FUENTE_AUTOMATICA:
        fuentes_por_tesela = orden_fuentes_automatico(region)
    else:
        fuentes_por_tesela = [fuente_nombre] + [f for f in orden_fuentes_automatico(region) if f != fuente_nombre]

    total_width_px, total_height_px, m_per_px = calcular_pixeles_objetivo(region, modo, valor, max_lado_total_px)
    plan = planear_teselas(total_width_px, total_height_px)
    tiles_x, tiles_y = plan["tiles_x"], plan["tiles_y"]
    columnas, filas = plan["columnas"], plan["filas"]
    total_tiles = tiles_x * tiles_y

    if log_fn:
        log_fn(
            f"Orthophoto ({fuente_nombre}): mosaic {total_width_px}x{total_height_px}px ({tiles_x}x{tiles_y} tiles, {TILE_DOWNLOAD_WORKERS} in parallel, overlap {OVERLAP_PX}px) | estimated resolution ~{m_per_px * 100:.2f} cm/px | source order: {', '.join(fuentes_por_tesela)}."
        )

    capa_base_img, capa_base_fuente = _descargar_capa_base(fuentes_por_tesela, region, log_fn)
    if capa_base_img is not None:
        fondo = capa_base_img.resize((total_width_px, total_height_px), Image.LANCZOS)
        acumulador = np.asarray(fondo, dtype=np.float64).copy()
    else:
        gris_neutro = np.array([128.0, 128.0, 128.0])
        acumulador = np.tile(gris_neutro, (total_height_px, total_width_px, 1))
    peso_acumulado = np.zeros((total_height_px, total_width_px), dtype=np.float64)

    xmin, ymin, xmax, ymax = _extent_mercator(region)

    def _descargar_tesela(row_index, col_index):
        bbox, ancho_ext, alto_ext, left_pad, top_pad, right_pad, bottom_pad = _tile_geometria_con_solape(
            xmin, ymin, xmax, ymax, columnas, filas, col_index, row_index
        )
        imagen, fuente_usada, reescalada = _fetch_tile_con_fallback(fuentes_por_tesela, bbox, ancho_ext, alto_ext)
        return {
            "row": row_index, "col": col_index, "imagen": imagen, "fuente": fuente_usada,
            "reescalada": reescalada, "left_pad": left_pad, "top_pad": top_pad,
            "right_pad": right_pad, "bottom_pad": bottom_pad, "ancho_ext": ancho_ext, "alto_ext": alto_ext,
        }

    resultados = {}
    with cf.ThreadPoolExecutor(max_workers=min(TILE_DOWNLOAD_WORKERS, total_tiles)) as executor:
        futuros = [executor.submit(_descargar_tesela, r, c) for r in range(tiles_y) for c in range(tiles_x)]
        completadas = 0
        for futuro in cf.as_completed(futuros):
            r = futuro.result()
            resultados[(r["row"], r["col"])] = r
            completadas += 1
            if log_fn:
                log_fn(f"  tile {completadas}/{total_tiles} downloaded (source: {r['fuente'] or 'none (the base layer is used)'}).")

    medias, desviaciones, nitideces = [], [], []
    for r in resultados.values():
        if r["imagen"] is None:
            continue
        tile_w, tile_h = columnas[r["col"]], filas[r["row"]]
        nucleo = r["imagen"].crop((r["left_pad"], r["top_pad"], r["left_pad"] + tile_w, r["top_pad"] + tile_h))
        array = np.asarray(nucleo, dtype=np.float64)
        mean_t, std_t = _color_stats(array)
        medias.append(mean_t)
        desviaciones.append(std_t)
        nitideces.append(_nitidez(np.asarray(nucleo.convert("L"), dtype=np.float64)))
    if medias:
        mean_ref = np.median(np.stack(medias), axis=0)
        std_ref = np.median(np.stack(desviaciones), axis=0)
        nitidez_ref = float(np.median(nitideces)) if nitideces else 0.0
    else:
        mean_ref, std_ref, nitidez_ref = np.array([128.0, 128.0, 128.0]), np.array([40.0, 40.0, 40.0]), 0.0

    fallos, fuentes_usadas, reescaladas, ajustadas_nitidez = [], {}, 0, 0
    for (row_index, col_index), r in resultados.items():
        tile_w, tile_h = columnas[col_index], filas[row_index]
        x_offset = sum(columnas[:col_index])
        y_offset = sum(filas[:row_index])
        imagen = r["imagen"]
        if imagen is None:
            fallos.append((row_index, col_index))
            if log_fn:
                log_fn(f"  tile ({row_index},{col_index}) has no data in any source; the base layer is kept.")
            continue

        fuentes_usadas[r["fuente"]] = fuentes_usadas.get(r["fuente"], 0) + 1
        if r["reescalada"]:
            reescaladas += 1

        nucleo_gray = np.asarray(imagen.crop((r["left_pad"], r["top_pad"], r["left_pad"] + tile_w, r["top_pad"] + tile_h)).convert("L"), dtype=np.float64)
        nitidez_tesela = _nitidez(nucleo_gray)
        if nitidez_ref > 0:
            imagen_ajustada = _ajustar_nitidez(imagen, nitidez_tesela, nitidez_ref)
            if imagen_ajustada is not imagen:
                ajustadas_nitidez += 1
                imagen = imagen_ajustada

        array = np.asarray(imagen, dtype=np.float64)
        nucleo = array[r["top_pad"]:r["top_pad"] + tile_h, r["left_pad"]:r["left_pad"] + tile_w]
        mean_t, std_t = _color_stats(nucleo)
        array = _igualar_color(array, mean_t, std_t, mean_ref, std_ref)

        peso = _peso_pluma(r["ancho_ext"], r["alto_ext"], r["left_pad"], r["top_pad"], r["right_pad"], r["bottom_pad"])
        paste_x = x_offset - r["left_pad"]
        paste_y = y_offset - r["top_pad"]

        region_acumulador = acumulador[paste_y:paste_y + r["alto_ext"], paste_x:paste_x + r["ancho_ext"]]
        region_peso = peso_acumulado[paste_y:paste_y + r["alto_ext"], paste_x:paste_x + r["ancho_ext"]]

        nuevo_peso_total = region_peso + peso
        mezcla = (region_acumulador * region_peso[..., None] + array * peso[..., None]) / np.maximum(nuevo_peso_total, 1e-9)[..., None]
        region_acumulador[:] = mezcla
        region_peso[:] = nuevo_peso_total

    mosaico_final = Image.fromarray(np.clip(acumulador, 0, 255).astype("uint8"), mode="RGB")

    titulo = f"HD satellite orthophoto -- {fuente_nombre}"
    fuente_para_atribucion = fuente_nombre if fuente_nombre != FUENTE_AUTOMATICA else "/".join(sorted(fuentes_usadas)) or fuente_nombre
    annotated = annotate_ortho(mosaico_final, region, titulo, m_per_px, fuente_para_atribucion, presentacion)
    output = str(output_base) + "_ortofoto_mosaico.png"
    annotated.save(output, "PNG", optimize=True)

    metadata = {
        "fuente_solicitada": fuente_nombre,
        "fuentes_usadas_por_tesela": fuentes_usadas,
        "orden_intentado": fuentes_por_tesela,
        "capa_base_fuente": capa_base_fuente,
        "region_wgs84": region,
        "mosaico": {
            "ancho_px": total_width_px, "alto_px": total_height_px,
            "teselas_x": tiles_x, "teselas_y": tiles_y,
            "teselas_fallidas": fallos, "teselas_reescaladas": reescaladas,
            "teselas_con_ajuste_de_nitidez": ajustadas_nitidez,
            "solape_px": OVERLAP_PX, "igualacion_color": 'mean+deviation (robust median)',
        },
        "resolucion": {"metros_por_pixel": m_per_px, "cm_por_pixel": m_per_px * 100},
        "salida": {"ancho_px_con_marco": annotated.width, "alto_px_con_marco": annotated.height},
        "fecha": dt.datetime.now().isoformat(sep=" ", timespec="seconds"),
    }
    Path(str(output_base) + "_ortofoto_mosaico_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, default=str), encoding="utf-8",
    )
    if log_fn:
        estado = f"with {len(fallos)} tile(s) covered by the base layer" if fallos else 'no failures'
        log_fn(
            f"Orthophoto created: {Path(output).name} | {estado} | {reescaladas} rescaled | {ajustadas_nitidez} with sharpness adjustment | ~{m_per_px * 100:.2f} cm/px | sources: {fuentes_usadas}."
        )
    return output, metadata
