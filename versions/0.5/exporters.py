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

GML_VERSION = "GMLv0.5"
APP_NAME = f"GeoMapLab {GML_VERSION}"
CONFIG_FILE = Path.home() / ".geomaplab_0.5.json"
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

def _malla(elevation: np.ndarray, bounds, vertical_exaggeration: float = 0.00005):
    rows, columns = elevation.shape
    xs, ys = np.linspace(bounds.left, bounds.right, columns), np.linspace(bounds.top, bounds.bottom, rows)
    x_grid, y_grid = np.meshgrid(xs, ys)
    return x_grid, y_grid, np.nan_to_num(elevation, nan=float(np.nanmin(elevation))) * vertical_exaggeration

def _normal(a, b, c):
    normal = np.cross(np.subtract(b, a), np.subtract(c, a))
    length = np.linalg.norm(normal)
    return normal / length if length else np.array([0.0, 0.0, 0.0])

def exportar_stl(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    rows, columns = elevation.shape
    triangles = []
    for row in range(rows - 1):
        for column in range(columns - 1):
            a = (x_grid[row, column], y_grid[row, column], z_grid[row, column])
            b = (x_grid[row, column + 1], y_grid[row, column + 1], z_grid[row, column + 1])
            c = (x_grid[row + 1, column], y_grid[row + 1, column], z_grid[row + 1, column])
            d = (x_grid[row + 1, column + 1], y_grid[row + 1, column + 1], z_grid[row + 1, column + 1])
            triangles.extend(((a, b, c), (b, d, c)))
    with open(output, "wb") as file:
        file.write(b"GeoMapLab v0".ljust(80, b"\0"))
        file.write(struct.pack("<I", len(triangles)))
        for triangle in triangles:
            file.write(struct.pack("<3f", *_normal(*triangle)))
            for vertex in triangle:
                file.write(struct.pack("<3f", *vertex))
            file.write(struct.pack("<H", 0))

def exportar_obj(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    rows, columns = elevation.shape
    with open(output, "w", encoding="utf-8") as file:
        file.write("# GeoMapLab v0\n")
        for row in range(rows):
            for column in range(columns):
                file.write(f"v {x_grid[row, column]:.8f} {y_grid[row, column]:.8f} {z_grid[row, column]:.8f}\n")
        for row in range(rows - 1):
            for column in range(columns - 1):
                a = row * columns + column + 1
                b, c, d = a + 1, (row + 1) * columns + column + 1, (row + 1) * columns + column + 2
                file.write(f"f {a} {b} {c}\nf {b} {d} {c}\n")

def exportar_ply(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    rows, columns = elevation.shape
    vertices = [(x_grid[row, column], y_grid[row, column], z_grid[row, column]) for row in range(rows) for column in range(columns)]
    faces = []
    for row in range(rows - 1):
        for column in range(columns - 1):
            a = row * columns + column
            b, c, d = a + 1, (row + 1) * columns + column, (row + 1) * columns + column + 1
            faces.extend(((a, b, c), (b, d, c)))
    with open(output, "w", encoding="utf-8") as file:
        file.write(f"ply\nformat ascii 1.0\nelement vertex {len(vertices)}\nproperty float x\nproperty float y\nproperty float z\nelement face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n")
        for vertex in vertices:
            file.write(f"{vertex[0]:.8f} {vertex[1]:.8f} {vertex[2]:.8f}\n")
        for face in faces:
            file.write(f"3 {face[0]} {face[1]} {face[2]}\n")

