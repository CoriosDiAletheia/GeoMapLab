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

from utils import clasificar_calidad, km_to_deg_lon

def add_scalebar(axis, region: dict):
    bar_km = max(round(region["width_km"] / 5, 1), 0.1)
    bar_deg = km_to_deg_lon(bar_km, region["center_lat"])
    x0 = region["west"] + (region["east"] - region["west"]) * 0.05
    y0 = region["south"] + (region["north"] - region["south"]) * 0.04
    axis.plot([x0, x0 + bar_deg], [y0, y0], lw=3, c="black", solid_capstyle="butt", zorder=10, path_effects=[pe.withStroke(linewidth=5, foreground="white")])
    axis.text(x0 + bar_deg / 2, y0 + (region["north"] - region["south"]) * 0.012, f"{bar_km} km", ha="center", va="bottom", fontsize=8, zorder=10, path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])

def add_north_arrow(axis, region: dict):
    x = region["east"] - (region["east"] - region["west"]) * 0.07
    y = region["south"] + (region["north"] - region["south"]) * 0.08
    dy = (region["north"] - region["south"]) * 0.07
    axis.annotate("", xy=(x, y + dy), xytext=(x, y), arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5), zorder=11)
    axis.text(x, y + dy * 1.2, "N", ha="center", va="bottom", fontsize=9, fontweight="bold", zorder=11, path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])

def add_grid(axis, region: dict):
    style = dict(color="white", alpha=0.35, lw=0.6, linestyle="--", zorder=4)
    for longitude in np.linspace(region["west"], region["east"], 6)[1:-1]:
        axis.axvline(longitude, **style)
    for latitude in np.linspace(region["south"], region["north"], 6)[1:-1]:
        axis.axhline(latitude, **style)
    axis.xaxis.set_major_formatter(mticker.FormatStrFormatter("%.4f°"))
    axis.yaxis.set_major_formatter(mticker.FormatStrFormatter("%.4f°"))

def add_footer(axis, region: dict, dataset_name: str, meters_per_pixel: float):
    _quality, label = clasificar_calidad(meters_per_pixel)
    text = f"Dataset: {dataset_name}  |  Resolution: {label}  |  Extent: {region['width_km']:.1f}×{region['height_km']:.1f} km  |  Center: ({region['center_lat']:.5f}, {region['center_lon']:.5f})  |  {dt.datetime.now():%Y-%m-%d %H:%M}  |  GeoMapLab v4.4"
    axis.text(0.5, -0.075, text, transform=axis.transAxes, ha="center", va="top", fontsize=6.5, color="#555", fontstyle="italic", clip_on=False)

def poner_puntos(axis, points: list[dict]):
    for point in points:
        axis.scatter(point["lon"], point["lat"], c="red", s=52, marker="o", edgecolors="white", linewidths=0.9, zorder=10)
        axis.text(point["lon"], point["lat"], "  " + point["nombre"], fontsize=8, color="black", zorder=11, path_effects=[pe.withStroke(linewidth=2, foreground="white")])

def titulo_mapa(map_type: str, dataset_name: str, meters_per_pixel: float) -> str:
    _quality, label = clasificar_calidad(meters_per_pixel)
    return f"{map_type}  [{dataset_name} · {label}]"

def finalizar(fig, axis, points, region, dataset_name, meters_per_pixel, map_type, output_png, presentacion=None):
    presentacion = {**PRESENTACION_DEFAULT, **(presentacion or {})}

    if presentacion.get("modo_solo_imagen"):
        for extra_axis in list(fig.axes):
            if extra_axis is not axis:
                fig.delaxes(extra_axis)
        axis.set_axis_off()
        axis.set_title("")
        fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
        plt.savefig(output_png, dpi=300, bbox_inches="tight", pad_inches=0)
        plt.close(fig)
        return

    if presentacion.get("mostrar_puntos", True):
        poner_puntos(axis, points)
    if presentacion.get("mostrar_escala_norte", True):
        add_scalebar(axis, region)
        add_north_arrow(axis, region)
    if presentacion.get("mostrar_grid", True):
        add_grid(axis, region)
    if presentacion.get("mostrar_atribucion", True):
        add_footer(axis, region, dataset_name, meters_per_pixel)
    if presentacion.get("mostrar_titulo", True):
        axis.set_xlabel('Longitude (°)')
        axis.set_ylabel('Latitude (°)')
        axis.set_title(titulo_mapa(map_type, dataset_name, meters_per_pixel), fontsize=11)
    else:
        axis.set_xlabel("")
        axis.set_ylabel("")
        axis.set_title("")
    plt.tight_layout()
    plt.savefig(output_png, dpi=300, bbox_inches="tight")
    plt.close(fig)
