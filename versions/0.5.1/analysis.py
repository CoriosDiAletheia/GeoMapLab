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

_gpu_disabled_this_session = False


def _gpu_ok() -> bool:
    return HAS_GPU and not _gpu_disabled_this_session


def _disable_gpu(exc: Exception) -> None:
    global _gpu_disabled_this_session
    if not _gpu_disabled_this_session:
        _gpu_disabled_this_session = True
        print(
            f"[GeoMapLab] Notice: the GPU (cupy) failed to run a real kernel ({exc}). The rest of this session continues on the CPU (numpy). To use the GPU, install the CUDA Toolkit headers (pip install cupy-cudaXXx[ctk], replacing XX with your CUDA version)."
        )


def _to_np(array):
    if hasattr(array, "get"):
        return array.get()
    return array


def _grads(elevation: np.ndarray, transform):
    dx, dy = abs(transform.a), abs(transform.e)
    if _gpu_ok():
        try:
            data = xp.asarray(elevation)
            gradient_y, gradient_x = xp.gradient(data, dy, dx)
            return _to_np(gradient_x), _to_np(gradient_y)
        except Exception as exc:
            _disable_gpu(exc)
    gradient_y, gradient_x = np.gradient(elevation, dy, dx)
    return gradient_x, gradient_y


def calc_pendiente(elevation: np.ndarray, transform):
    gradient_x, gradient_y = _grads(elevation, transform)
    return np.degrees(np.arctan(np.sqrt(gradient_x ** 2 + gradient_y ** 2)))


def calc_aspecto(elevation: np.ndarray, transform):
    gradient_x, gradient_y = _grads(elevation, transform)
    return (np.degrees(np.arctan2(-gradient_x, gradient_y)) + 360) % 360


def _curvaturas_gpu(elevation, transform):
    dx, dy = abs(transform.a), abs(transform.e)
    data = xp.asarray(elevation)
    gradient_y, gradient_x = xp.gradient(data, dy, dx)
    gradient_xx, gradient_yy = xp.gradient(gradient_x, dx, axis=1), xp.gradient(gradient_y, dy, axis=0)
    gradient_xy = xp.gradient(gradient_x, dy, axis=0)
    return _to_np(gradient_x), _to_np(gradient_y), _to_np(gradient_xx), _to_np(gradient_yy), _to_np(gradient_xy)


def _curvaturas_cpu(elevation, transform):
    dx, dy = abs(transform.a), abs(transform.e)
    gradient_y, gradient_x = np.gradient(elevation, dy, dx)
    gradient_xx, gradient_yy = np.gradient(gradient_x, dx, axis=1), np.gradient(gradient_y, dy, axis=0)
    gradient_xy = np.gradient(gradient_x, dy, axis=0)
    return gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy


def calc_curv_perfil(elevation: np.ndarray, transform):
    if _gpu_ok():
        try:
            gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy = _curvaturas_gpu(elevation, transform)
        except Exception as exc:
            _disable_gpu(exc)
            gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy = _curvaturas_cpu(elevation, transform)
    else:
        gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy = _curvaturas_cpu(elevation, transform)
    slope_square = gradient_x ** 2 + gradient_y ** 2 + 1e-12
    return -(gradient_x ** 2 * gradient_xx + 2 * gradient_x * gradient_y * gradient_xy + gradient_y ** 2 * gradient_yy) / slope_square ** 1.5


def calc_curv_plana(elevation: np.ndarray, transform):
    if _gpu_ok():
        try:
            gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy = _curvaturas_gpu(elevation, transform)
        except Exception as exc:
            _disable_gpu(exc)
            gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy = _curvaturas_cpu(elevation, transform)
    else:
        gradient_x, gradient_y, gradient_xx, gradient_yy, gradient_xy = _curvaturas_cpu(elevation, transform)
    slope_square = gradient_x ** 2 + gradient_y ** 2 + 1e-12
    return (gradient_y ** 2 * gradient_xx - 2 * gradient_x * gradient_y * gradient_xy + gradient_x ** 2 * gradient_yy) / slope_square


def _tri_gpu(elevation):
    data = xp.asarray(elevation)
    neighbors = xp.full((8, *data.shape), xp.nan)
    neighbors[0, :-1, :-1] = data[1:, 1:]
    neighbors[1, :-1, 1:] = data[1:, :-1]
    neighbors[2, 1:, :-1] = data[:-1, 1:]
    neighbors[3, 1:, 1:] = data[:-1, :-1]
    neighbors[4, :-1, :] = data[1:, :]
    neighbors[5, 1:, :] = data[:-1, :]
    neighbors[6, :, :-1] = data[:, 1:]
    neighbors[7, :, 1:] = data[:, :-1]
    return _to_np(xp.sqrt(xp.nanmean((neighbors - data[xp.newaxis, :, :]) ** 2, axis=0)))


def _tri_cpu(elevation):
    neighbors = np.full((8, *elevation.shape), np.nan)
    neighbors[0, :-1, :-1] = elevation[1:, 1:]
    neighbors[1, :-1, 1:] = elevation[1:, :-1]
    neighbors[2, 1:, :-1] = elevation[:-1, 1:]
    neighbors[3, 1:, 1:] = elevation[:-1, :-1]
    neighbors[4, :-1, :] = elevation[1:, :]
    neighbors[5, 1:, :] = elevation[:-1, :]
    neighbors[6, :, :-1] = elevation[:, 1:]
    neighbors[7, :, 1:] = elevation[:, :-1]
    return np.sqrt(np.nanmean((neighbors - elevation[np.newaxis, :, :]) ** 2, axis=0))


def calc_tri(elevation: np.ndarray):
    if _gpu_ok():
        try:
            return _tri_gpu(elevation)
        except Exception as exc:
            _disable_gpu(exc)
    return _tri_cpu(elevation)

def tiene_variacion(elevation: np.ndarray, threshold: float = 1.0) -> bool:
    return bool(np.isfinite(elevation).any() and np.nanmax(elevation) - np.nanmin(elevation) > threshold)

def calc_hillshade(elevation: np.ndarray, azdeg: float = 315, altdeg: float = 45):
    return LightSource(azdeg=azdeg, altdeg=altdeg).shade(elevation, cmap=plt.get_cmap("terrain"), vert_exag=1.4, blend_mode="overlay")

def calc_hillshade_multi(elevation: np.ndarray):
    output = np.zeros((*elevation.shape, 4), dtype=float)
    for azimuth in (0, 90, 180, 270):
        output += LightSource(azdeg=azimuth, altdeg=45).shade(elevation, cmap=plt.get_cmap("terrain"), vert_exag=1.4, blend_mode="overlay")
    return output / 4.0

def calc_tpi(elevation: np.ndarray, radius: int = 5):
    clean = np.nan_to_num(elevation, nan=float(np.nanmedian(elevation)))
    return clean - uniform_filter(clean, size=radius * 2 + 1)

def calc_drenaje(elevation: np.ndarray, percentile: float = 98):
    dem = np.nan_to_num(elevation, nan=float(np.nanmin(elevation)) - 1)
    rows, columns = dem.shape
    accumulation = np.ones((rows, columns), dtype=float)
    directions = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
    for _ in range(8):
        updated = accumulation.copy()
        for row in range(1, rows - 1):
            for column in range(1, columns - 1):
                best_drop, best_target = 0.0, None
                for dy, dx in directions:
                    drop = dem[row, column] - dem[row + dy, column + dx]
                    if drop > best_drop:
                        best_drop, best_target = drop, (row + dy, column + dx)
                if best_target is not None:
                    updated[best_target] += accumulation[row, column]
        accumulation = updated
    return accumulation, float(np.nanpercentile(accumulation, percentile))

def calc_visibilidad(elevation: np.ndarray, observer_row: int, observer_column: int, observer_height: float = 1.8):
    rows, columns = elevation.shape
    observer_elevation = elevation[observer_row, observer_column] + observer_height
    visible = np.zeros((rows, columns), dtype=float)
    for target_row in range(rows):
        for target_column in range(columns):
            dr, dc = target_row - observer_row, target_column - observer_column
            steps = max(abs(dr), abs(dc))
            if steps == 0:
                visible[target_row, target_column] = 1
                continue
            blocked = False
            for step in range(1, steps):
                row, column = int(round(observer_row + dr * step / steps)), int(round(observer_column + dc * step / steps))
                ray_height = observer_elevation + (elevation[target_row, target_column] - observer_elevation) * step / steps
                if elevation[row, column] > ray_height:
                    blocked = True
                    break
            visible[target_row, target_column] = 0 if blocked else 1
    return visible

def perfil_topografico(elevation: np.ndarray, bounds, points: list[dict]):
    if len(points) < 2:
        return None, None
    first, last = points[0], points[-1]
    count = 300
    sample_lats = np.linspace(first["lat"], last["lat"], count)
    sample_lons = np.linspace(first["lon"], last["lon"], count)
    rows, columns = elevation.shape
    lat_grid, lon_grid = np.linspace(bounds.bottom, bounds.top, rows), np.linspace(bounds.left, bounds.right, columns)
    interpolator = RegularGridInterpolator((lat_grid, lon_grid), np.flipud(elevation), bounds_error=False, fill_value=np.nan)
    values = interpolator(np.column_stack([sample_lats, sample_lons]))
    latitude = float(sample_lats.mean())
    distances = np.sqrt(((sample_lons - sample_lons[0]) * 111.32 * math.cos(math.radians(latitude))) ** 2 + ((sample_lats - sample_lats[0]) * 111.32) ** 2)
    return distances, values

