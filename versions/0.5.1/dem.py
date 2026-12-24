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

import api_keys
from utils import pixel_m, slugify

def cache_key(region: dict, demtype: str) -> str:
    raw = f"{demtype}_{region['south']:.5f}_{region['north']:.5f}_{region['west']:.5f}_{region['east']:.5f}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]

def cache_path(outdir: str | Path, region: dict, demtype: str) -> Path:
    return Path(outdir) / f"_cache_{cache_key(region, demtype)}_{slugify(demtype)}.tif"

def _una_descarga(region: dict, api_key: str, demtype: str, tif_path: Path) -> tuple[bool, str | None]:
    response = requests.get(
        "https://portal.opentopography.org/API/globaldem",
        params={"demtype": demtype, "south": region["south"], "north": region["north"], "west": region["west"], "east": region["east"], "outputFormat": "GTiff", "API_Key": api_key.strip()},
        stream=True, timeout=180,
    )
    if response.status_code == 401:
        raise PermissionError('Invalid or unauthorized API key (HTTP 401).')
    if response.status_code != 200:
        return False, f"HTTP {response.status_code}: {response.text[:220]}"
    content = b"".join(chunk for chunk in response.iter_content(8192) if chunk)
    if len(content) < 4 or content[:4] not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return False, 'The response is not a valid GeoTIFF'
    tif_path.write_bytes(content)
    return True, None

def descargar_dem(region: dict, api_key: str, dataset_label: str, outdir: str | Path, log_fn=None) -> tuple[Path, str, int]:
    if not api_key.strip():
        raise ValueError('The OpenTopography API key is missing.')
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    candidates = DATASETS_PRIORITY if dataset_label == "Auto" else [DATASETS_DICT[dataset_label]] + [item for item in DATASETS_PRIORITY if item[0] != dataset_label]
    errors = []
    for label, demtype, nominal_m, _coverage in candidates:
        path = cache_path(outdir, region, demtype)
        if path.exists() and path.stat().st_size > 100:
            if log_fn:
                log_fn(f"✓ Cache found: {label}")
            return path, label, nominal_m
        if log_fn:
            log_fn(f"↓ Trying {label}…")
        try:
            ok, error = _una_descarga(region, api_key, demtype, path)
        except Exception as exc:
            ok, error = False, api_keys.redact(exc, api_key)
        if ok:
            if log_fn:
                log_fn(f"✓ Downloaded: {label}")
            return path, label, nominal_m
        errors.append(f"  {label}: {error}")
        if log_fn:
            log_fn(f"  ✗ {label}: {error}")
    raise RuntimeError('No DEM could be obtained.\n' + "\n".join(errors))

def leer_dem(tif_path: str | Path):
    with rasterio.open(tif_path) as source:
        elevation = source.read(1).astype(float)
        bounds, transform, crs, nodata = source.bounds, source.transform, source.crs, source.nodata
    if nodata is not None:
        elevation[elevation == nodata] = np.nan
    return elevation, bounds, transform, crs

def reproyectar_utm(tif_path: str | Path, latitude: float, longitude: float, outdir: str | Path):
    if not HAS_PYPROJ:
        return Path(tif_path), None
    zone = int((longitude + 180) / 6) + 1
    epsg = (32600 if latitude >= 0 else 32700) + zone
    destination_crs = rasterio.crs.CRS.from_epsg(epsg)
    source_path = Path(tif_path)
    out_path = Path(outdir) / f"{source_path.stem}_utm{epsg}.tif"
    if out_path.exists() and out_path.stat().st_size > 100:
        return out_path, destination_crs
    with rasterio.open(source_path) as source:
        transform, width, height = rasterio.warp.calculate_default_transform(source.crs, destination_crs, source.width, source.height, *source.bounds)
        metadata = source.meta.copy()
        metadata.update(crs=destination_crs, transform=transform, width=width, height=height)
        with rasterio.open(out_path, "w", **metadata) as destination:
            rasterio.warp.reproject(source=rasterio.band(source, 1), destination=rasterio.band(destination, 1), src_transform=source.transform, src_crs=source.crs, dst_transform=transform, dst_crs=destination_crs, resampling=Resampling.bilinear)
    return out_path, destination_crs

def upsample_si_necesario(elevation: np.ndarray, transform, latitude: float, target_m: float = 60):
    meters = pixel_m(transform, latitude)
    if meters <= target_m:
        return elevation, transform
    factor = min(meters / target_m, 4.0)
    return ndimage_zoom(elevation, factor, order=1), transform * transform.scale(1 / factor, 1 / factor)

