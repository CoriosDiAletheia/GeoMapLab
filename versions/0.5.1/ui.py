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
from config import load_config, save_config
from generation import generar_todo
from orthophoto import calcular_pixeles_desde_km, planear_teselas, MAX_TOTAL_PIXELS_LADO
from utils import abrir_carpeta, calcular_region, parse_coord_block, validar_region

PRESET_VISTA_RAPIDA = 'Quick view'

class OrthoOptionsDialog(tk.Toplevel):
    def __init__(self, master, base_region: dict, initial: dict | None = None):
        super().__init__(master)
        self.title('HD satellite orthophoto -- Parameters')
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        self.result = None
        initial = initial or {}

        fuentes_disponibles = [FUENTE_AUTOMATICA] + list(IMAGE_SOURCES)
        self.fuente_var = tk.StringVar(value=initial.get("fuente", DEFAULT_IMAGE_SOURCE))
        self.modo_var = tk.StringVar(value=initial.get("modo", "resolucion_cm"))
        self.width_var = tk.StringVar(value=str(initial.get("width_km", 0.5)))
        self.height_var = tk.StringVar(value=str(initial.get("height_km", 0.5)))
        self.resolucion_cm_var = tk.StringVar(value=str(initial.get("valor", 5.0) if initial.get("modo", "resolucion_cm") == "resolucion_cm" else 5.0))
        self.pixeles_var = tk.StringVar(value=str(initial.get("valor", ESRI_MAX_IMAGE_DIMENSION) if initial.get("modo") == "pixeles_lado" else ESRI_MAX_IMAGE_DIMENSION))
        self.max_lado_var = tk.StringVar(value=str(initial.get("max_lado_total_px", MAX_TOTAL_PIXELS_LADO)))
        self.custom_extent_var = tk.BooleanVar(value=initial.get("custom_extent", True))
        self.info_var = tk.StringVar()

        frame = ttk.Frame(self, padding=16)
        frame.grid(sticky="nsew")
        ttk.Label(frame, text='HD satellite orthophoto (multi-source mosaic)', font=("Segoe UI", 13, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(
            frame,
            text=(
                'The limit of 4096 px per request is overcome by splitting the region into\nseveral tiles downloaded IN PARALLEL, with a fallback base layer,\ntrue weighted blending and color/sharpness matching between tiles.'
            ),
            justify="left",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 12))

        ttk.Label(frame, text='Image source:').grid(row=2, column=0, sticky="w", pady=3)
        fuente_combo = ttk.Combobox(frame, textvariable=self.fuente_var, values=fuentes_disponibles, state="readonly", width=32)
        fuente_combo.grid(row=2, column=1, columnspan=2, sticky="w", pady=3)
        fuente_combo.bind("<<ComboboxSelected>>", lambda _e: self._update_info())
        self.fuente_nota_var = tk.StringVar()
        ttk.Label(frame, textvariable=self.fuente_nota_var, foreground="#555", wraplength=430, justify="left").grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 10))

        ttk.Checkbutton(frame, text='Use a specific extent only for the orthophoto (recommended)', variable=self.custom_extent_var, command=self._update_info).grid(row=4, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(frame, text='Width (km):').grid(row=5, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.width_var, width=14).grid(row=5, column=1, sticky="w", pady=3)
        ttk.Label(frame, text='Height (km):').grid(row=6, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.height_var, width=14).grid(row=6, column=1, sticky="w", pady=3)
        ttk.Label(frame, text='(For a few meters, use values such as 0.05 - 0.2 km)').grid(row=7, column=0, columnspan=3, sticky="w", pady=(0, 10))

        ttk.Label(frame, text='Resolution mode:').grid(row=8, column=0, sticky="w", pady=3)
        modo_frame = ttk.Frame(frame)
        modo_frame.grid(row=8, column=1, columnspan=2, sticky="w")
        ttk.Radiobutton(modo_frame, text='By target resolution (cm/px)', variable=self.modo_var, value="resolucion_cm", command=self._update_info).pack(anchor="w")
        ttk.Radiobutton(modo_frame, text='By total long side of the mosaic (px)', variable=self.modo_var, value="pixeles_lado", command=self._update_info).pack(anchor="w")

        ttk.Label(frame, text='Target resolution (cm/px):').grid(row=9, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.resolucion_cm_var, width=14).grid(row=9, column=1, sticky="w", pady=3)
        ttk.Label(frame, text='Total long side of the mosaic (px):').grid(row=10, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.pixeles_var, width=14).grid(row=10, column=1, sticky="w", pady=3)
        ttk.Label(frame, text='Safety limit (px, maximum long side):').grid(row=11, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.max_lado_var, width=14).grid(row=11, column=1, sticky="w", pady=3)
        ttk.Label(frame, text='Raise the limit if you need even larger mosaics (more time and memory).').grid(row=12, column=0, columnspan=3, sticky="w", pady=(0, 8))

        ttk.Button(frame, text='Calculate estimate', command=self._update_info).grid(row=13, column=0, sticky="w", pady=(10, 4))
        ttk.Label(frame, textvariable=self.info_var, justify="left", foreground="#17365d").grid(row=14, column=0, columnspan=3, sticky="w", pady=(2, 12))
        ttk.Button(frame, text='Cancel', command=self.destroy).grid(row=15, column=1, sticky="e")
        ttk.Button(frame, text='Use these parameters', command=self._accept).grid(row=15, column=2, sticky="e", padx=(8, 0))
        self._update_info()

    def _values(self):
        width = float(self.width_var.get())
        height = float(self.height_var.get())
        max_lado = max(ESRI_MIN_IMAGE_DIMENSION, int(float(self.max_lado_var.get())))
        if width <= 0 or height <= 0:
            raise ValueError('Width and height must be greater than zero.')
        modo = self.modo_var.get()
        if modo == "resolucion_cm":
            valor = float(self.resolucion_cm_var.get())
            if valor <= 0:
                raise ValueError('The target resolution must be greater than zero.')
        else:
            valor = float(self.pixeles_var.get())
            if valor <= 0:
                raise ValueError('The side in pixels must be greater than zero.')
        return width, height, modo, valor, max_lado

    def _update_info(self):
        self.fuente_nota_var.set(
            'Combines several sources automatically per tile (recommended).'
            if self.fuente_var.get() == FUENTE_AUTOMATICA
            else IMAGE_SOURCES.get(self.fuente_var.get(), {}).get("nota", "")
        )
        try:
            width, height, modo, valor, max_lado = self._values()
            total_w, total_h, m_per_px = calcular_pixeles_desde_km(width, height, modo, valor, max_lado)
            plan = planear_teselas(total_w, total_h)
            total_tiles = plan["tiles_x"] * plan["tiles_y"]
            segundos_estimados = max(1, math.ceil(total_tiles / TILE_DOWNLOAD_WORKERS)) * 25
            self.info_var.set(
                f"Final mosaic: {total_w} x {total_h} px  ({total_tiles} tiles: {plan['tiles_x']}x{plan['tiles_y']}, {TILE_DOWNLOAD_WORKERS} in parallel)\nResulting resolution: ~{m_per_px * 100:.2f} cm/px\nExtent: {width:.4f} x {height:.4f} km\nEstimated download time: ~{segundos_estimados:.0f} s (depends on the server)"
            )
        except Exception as exc:
            self.info_var.set(f"Invalid value: {exc}")

    def _accept(self):
        try:
            width, height, modo, valor, max_lado = self._values()
            self.result = {
                "custom_extent": self.custom_extent_var.get(),
                "width_km": width, "height_km": height,
                "fuente": self.fuente_var.get(),
                "modo": modo, "valor": valor,
                "max_lado_total_px": max_lado,
            }
            self.destroy()
        except Exception as exc:
            messagebox.showerror('Orthophoto parameters', str(exc), parent=self)

class GeoMapLabApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1180x820")
        self.minsize(980, 680)
        self.config_data = load_config()
        self.ortho_options = self.config_data.get(
            "ortho_options",
            {
                "custom_extent": True, "width_km": 0.5, "height_km": 0.5,
                "fuente": DEFAULT_IMAGE_SOURCE, "modo": "resolucion_cm", "valor": 5.0,
                "max_lado_total_px": MAX_TOTAL_PIXELS_LADO,
            },
        )
        self.presentacion = {**PRESENTACION_DEFAULT, **self.config_data.get("presentacion", {})}
        self._build_menu()
        self._build_ui()
        self._load_config()
        self.log(f"Compute engine detected: {GPU_INFO} | CPU cores available for parallel work: {CPU_WORKERS}.")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_menu(self):
        menu = tk.Menu(self)
        maps_menu = tk.Menu(menu, tearoff=0)
        maps_menu.add_command(label='Generate maps', command=self.start_generation)
        maps_menu.add_command(label='HD orthophoto parameters...', command=self.configure_ortho)
        maps_menu.add_command(label='Open base folder', command=self.open_output_folder)
        maps_menu.add_separator()
        maps_menu.add_command(label='Exit', command=self._on_close)
        menu.add_cascade(label='Generate maps', menu=maps_menu)
        help_menu = tk.Menu(menu, tearoff=0)
        help_menu.add_command(label='About', command=self.show_about)
        help_menu.add_command(label='Coordinate format', command=self.show_coordinates_help)
        help_menu.add_command(label='HD satellite orthophoto', command=self.show_ortho_help)
        help_menu.add_command(label='Presentation options', command=self.show_presentacion_help)
        menu.add_cascade(label='Help', menu=help_menu)
        self.config(menu=menu)

    def _build_ui(self):
        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)
        root.rowconfigure(0, weight=3)
        root.rowconfigure(1, weight=2)
        root.columnconfigure(0, weight=1)

        self.status_var = tk.StringVar(value='Ready.')
        self.api_var, self.dataset_var = tk.StringVar(), tk.StringVar(value="Auto")
        self.margin_var, self.minimum_var, self.maximum_var, self.exaggeration_var = tk.StringVar(value="3"), tk.StringVar(value="8"), tk.StringVar(value="600"), tk.StringVar(value="1.0")
        self.output_var, self.preset_var = tk.StringVar(value=str(DEFAULT_OUTDIR)), tk.StringVar(value=PRESET_VISTA_RAPIDA)
        self.save_key_var, self.open_folder_var, self.open_viewer_var = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.BooleanVar(value=False)

        notebook = ttk.Notebook(root)
        notebook.grid(row=0, column=0, sticky="nsew", pady=(0, 8))

        tab_ubicacion = ttk.Frame(notebook, padding=12)
        tab_dem = ttk.Frame(notebook, padding=12)
        tab_mapas = ttk.Frame(notebook, padding=12)
        tab_ortofoto = ttk.Frame(notebook, padding=12)
        tab_presentacion = ttk.Frame(notebook, padding=12)
        notebook.add(tab_ubicacion, text='1. Location')
        notebook.add(tab_dem, text="2. DEM")
        notebook.add(tab_mapas, text='3. Maps to generate')
        notebook.add(tab_ortofoto, text='4. HD orthophoto')
        notebook.add(tab_presentacion, text='5. Presentation')

        self._build_tab_ubicacion(tab_ubicacion)
        self._build_tab_dem(tab_dem)
        self._build_tab_mapas(tab_mapas)
        self._build_tab_ortofoto(tab_ortofoto)
        self._build_tab_presentacion(tab_presentacion)

        self._build_panel_inferior(root)

    def _build_tab_ubicacion(self, tab):
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)
        ttk.Label(tab, text='Enter one location per line: Name, latitude, longitude', font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.coords_text = scrolledtext.ScrolledText(tab, height=12, font=("Consolas", 10), wrap="word")
        self.coords_text.grid(row=1, column=0, sticky="nsew")
        self.coords_text.insert("1.0", DEFAULT_COORDS)
        carpeta_frame = ttk.LabelFrame(tab, text='Output folder', padding=8)
        carpeta_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        carpeta_frame.columnconfigure(0, weight=1)
        ttk.Entry(carpeta_frame, textvariable=self.output_var).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Button(carpeta_frame, text='Choose...', command=self.choose_output_folder).grid(row=0, column=1)

    def _build_tab_dem(self, tab):
        tab.columnconfigure(1, weight=1)
        ttk.Label(tab, text='OpenTopography API key:').grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(tab, textvariable=self.api_var, show="•").grid(row=0, column=1, sticky="ew", padx=(8, 6), pady=4)
        ttk.Checkbutton(tab, text='Save', variable=self.save_key_var).grid(row=0, column=2, sticky="w", pady=4)
        ttk.Label(tab, text='Only needed to generate terrain products (not for the orthophoto alone).', foreground="#666").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Label(tab, text='DEM dataset:').grid(row=2, column=0, sticky="w", pady=4)
        ttk.Combobox(tab, textvariable=self.dataset_var, values=DATASETS_LABELS, state="readonly", width=34).grid(row=2, column=1, sticky="w", padx=(8, 6), pady=4)
        params = ttk.LabelFrame(tab, text='Extent of the region (for the DEM)', padding=10)
        params.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(16, 0))
        etiquetas = [
            ('Margin around the points (km):', self.margin_var),
            ('Minimum size of the region (km):', self.minimum_var),
            ('Maximum size allowed (km):', self.maximum_var),
            ('Vertical exaggeration (3D models):', self.exaggeration_var),
        ]
        for index, (etiqueta, variable) in enumerate(etiquetas):
            ttk.Label(params, text=etiqueta).grid(row=index, column=0, sticky="w", pady=3)
            ttk.Entry(params, textvariable=variable, width=10).grid(row=index, column=1, sticky="w", padx=(8, 0), pady=3)
        ttk.Label(tab, text="Note: the orthophoto does NOT use these values if you turn on 'specific extent' in its own tab.", foreground="#666").grid(row=4, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def _build_tab_mapas(self, tab):
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)
        preset_frame = ttk.Frame(tab)
        preset_frame.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(preset_frame, text="Preset:").pack(side="left")
        ttk.Combobox(preset_frame, textvariable=self.preset_var, values=list(PRESET_MAP), state="readonly", width=28).pack(side="left", padx=(6, 8))
        ttk.Button(preset_frame, text='Apply preset', command=self.apply_preset).pack(side="left")
        ttk.Button(preset_frame, text='All', command=self.select_all).pack(side="left", padx=(16, 4))
        ttk.Button(preset_frame, text='None', command=self.select_none).pack(side="left")
        list_frame = ttk.Frame(tab)
        list_frame.grid(row=1, column=0, sticky="nsew")
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        self.map_list = tk.Listbox(list_frame, selectmode="extended", exportselection=False)
        self.map_list.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.map_list.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.map_list.configure(yscrollcommand=scrollbar.set)
        for item in MAP_TYPES:
            self.map_list.insert("end", item)

    def _build_tab_ortofoto(self, tab):
        tab.columnconfigure(0, weight=1)
        ttk.Label(tab, text='HD satellite orthophoto (multi-source mosaic)', font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(
            tab,
            text=(
                "Select 'HD satellite orthophoto (multi-source mosaic)' in the Maps tab\nto include it. Here you set HOW it is generated: image source,\ntarget resolution and exact extent."
            ),
            justify="left", foreground="#444",
        ).grid(row=1, column=0, sticky="w", pady=(6, 14))
        self.ortho_resumen_var = tk.StringVar()
        ttk.Label(tab, textvariable=self.ortho_resumen_var, justify="left", foreground="#17365d", font=("Consolas", 9)).grid(row=2, column=0, sticky="w", pady=(0, 14))
        ttk.Button(tab, text='Open HD orthophoto parameters...', command=self.configure_ortho).grid(row=3, column=0, sticky="w")
        fuentes_txt = "\n".join(f"• {nombre}: {info.get('nota', '')}" for nombre, info in IMAGE_SOURCES.items())
        ttk.Label(tab, text='Available sources:', font=("Segoe UI", 10, "bold")).grid(row=4, column=0, sticky="w", pady=(20, 4))
        ttk.Label(tab, text=fuentes_txt, justify="left", wraplength=760, foreground="#444").grid(row=5, column=0, sticky="w")
        self._actualizar_resumen_ortofoto()

    def _build_tab_presentacion(self, tab):
        tab.columnconfigure(0, weight=1)
        ttk.Label(tab, text='What is drawn on each generated figure', font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(tab, text='These options apply to ALL 2D maps and to the orthophoto. They are kept between sessions.', foreground="#666").grid(row=1, column=0, sticky="w", pady=(2, 14))
        self.solo_imagen_var = tk.BooleanVar(value=self.presentacion.get("modo_solo_imagen", False))
        modo_frame = ttk.LabelFrame(tab, text='Quick shortcut', padding=10)
        modo_frame.grid(row=2, column=0, sticky="ew", pady=(0, 16))
        ttk.Checkbutton(modo_frame, text='Image-only mode (no text, grid, scale or margins -- only the photograph/map)', variable=self.solo_imagen_var, command=self._alternar_modo_solo_imagen).pack(anchor="w")
        ttk.Label(modo_frame, text='Ideal if you only want the clean image to use in another program.', foreground="#666").pack(anchor="w", pady=(4, 0))
        detalle_frame = ttk.LabelFrame(tab, text='Fine adjustment (if image-only mode is off)', padding=10)
        detalle_frame.grid(row=3, column=0, sticky="ew")
        self.mostrar_puntos_var = tk.BooleanVar(value=self.presentacion.get("mostrar_puntos", True))
        self.mostrar_escala_var = tk.BooleanVar(value=self.presentacion.get("mostrar_escala_norte", True))
        self.mostrar_grid_var = tk.BooleanVar(value=self.presentacion.get("mostrar_grid", True))
        self.mostrar_atribucion_var = tk.BooleanVar(value=self.presentacion.get("mostrar_atribucion", True))
        self.mostrar_titulo_var = tk.BooleanVar(value=self.presentacion.get("mostrar_titulo", True))
        opciones = [
            ('Markers of the entered points', self.mostrar_puntos_var),
            ('Scale bar and north arrow', self.mostrar_escala_var),
            ('Grid and coordinate labels', self.mostrar_grid_var),
            ('Attribution of the data source (DEM dataset / image service)', self.mostrar_atribucion_var),
            ('Map title and longitude/latitude axes', self.mostrar_titulo_var),
        ]
        for index, (etiqueta, variable) in enumerate(opciones):
            ttk.Checkbutton(detalle_frame, text=etiqueta, variable=variable, command=self._sincronizar_modo_solo_imagen_desde_detalle).grid(row=index, column=0, sticky="w", pady=3)

    def _alternar_modo_solo_imagen(self):
        activo = self.solo_imagen_var.get()
        for variable in (self.mostrar_puntos_var, self.mostrar_escala_var, self.mostrar_grid_var, self.mostrar_atribucion_var, self.mostrar_titulo_var):
            variable.set(not activo)

    def _sincronizar_modo_solo_imagen_desde_detalle(self):
        todas_activas = all(v.get() for v in (self.mostrar_puntos_var, self.mostrar_escala_var, self.mostrar_grid_var, self.mostrar_atribucion_var, self.mostrar_titulo_var))
        if todas_activas and self.solo_imagen_var.get():
            self.solo_imagen_var.set(False)

    def _recolectar_presentacion(self) -> dict:
        return {
            "modo_solo_imagen": self.solo_imagen_var.get(),
            "mostrar_puntos": self.mostrar_puntos_var.get(),
            "mostrar_escala_norte": self.mostrar_escala_var.get(),
            "mostrar_grid": self.mostrar_grid_var.get(),
            "mostrar_atribucion": self.mostrar_atribucion_var.get(),
            "mostrar_titulo": self.mostrar_titulo_var.get(),
        }

    def _actualizar_resumen_ortofoto(self):
        opciones = self.ortho_options
        modo = opciones.get("modo", "resolucion_cm")
        valor = opciones.get("valor", "?")
        detalle_modo = f"{valor} cm/px" if modo == "resolucion_cm" else f"{valor} px on the long side"
        extension = f"{opciones.get('width_km', '?')} x {opciones.get('height_km', '?')} km" if opciones.get("custom_extent") else 'same as the DEM region'
        self.ortho_resumen_var.set(f"Current source : {opciones.get('fuente', DEFAULT_IMAGE_SOURCE)}\nMode           : {detalle_modo}\nExtent         : {extension}")

    def _build_panel_inferior(self, root):
        panel = ttk.Frame(root)
        panel.grid(row=1, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        post = ttk.Frame(panel)
        post.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Checkbutton(post, text='Open folder when finished', variable=self.open_folder_var).pack(side="left", padx=(0, 20))
        ttk.Checkbutton(post, text='Open 3D viewer when finished', variable=self.open_viewer_var).pack(side="left")
        ttk.Label(panel, text='Activity log:').grid(row=1, column=0, sticky="nw")
        log_frame = ttk.Frame(panel)
        log_frame.grid(row=1, column=0, sticky="nsew", pady=(20, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_text = scrolledtext.ScrolledText(log_frame, height=9, state="disabled", font=("Consolas", 9), wrap="word")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        bottom = ttk.Frame(panel)
        bottom.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        bottom.columnconfigure(0, weight=1)
        ttk.Label(bottom, textvariable=self.status_var, foreground="#17255e").grid(row=0, column=0, sticky="w")
        ttk.Button(bottom, text='◉ 3D viewer', command=self.open_3d_viewer).grid(row=0, column=1, sticky="e", padx=(0, 8))
        self.generate_button = ttk.Button(bottom, text='▶ Generate maps', command=self.start_generation)
        self.generate_button.grid(row=0, column=2, sticky="e")

    def _load_config(self):
        cfg = self.config_data
        self.api_var.set(api_keys.load())
        self.dataset_var.set(cfg.get("dataset", "Auto"))
        self.margin_var.set(str(cfg.get("margen_km", 3)))
        self.minimum_var.set(str(cfg.get("min_size_km", 8)))
        self.maximum_var.set(str(cfg.get("max_km", 600)))
        self.exaggeration_var.set(str(cfg.get("vert_exag_3d", 1.0)))
        self.output_var.set(cfg.get("outdir", str(DEFAULT_OUTDIR)))
        self.save_key_var.set(cfg.get("guardar_key", True))
        self.select_none()
        mapas_por_defecto = PRESET_MAP.get(PRESET_VISTA_RAPIDA, [])
        for index, item in enumerate(MAP_TYPES):
            if item in cfg.get("map_types", mapas_por_defecto):
                self.map_list.selection_set(index)

    def _save_current_config(self):
        if self.save_key_var.get():
            api_keys.save(self.api_var.get())
        else:
            api_keys.delete()
        save_config({
            "guardar_key": self.save_key_var.get(), "dataset": self.dataset_var.get(),
            "margen_km": self.margin_var.get(), "min_size_km": self.minimum_var.get(),
            "max_km": self.maximum_var.get(), "vert_exag_3d": self.exaggeration_var.get(),
            "outdir": self.output_var.get(), "map_types": self.selected_maps(),
            "ortho_options": self.ortho_options,
            "presentacion": self._recolectar_presentacion(),
        })

    def log(self, message: str):
        def write():
            self.log_text.configure(state="normal")
            self.log_text.insert("end", f"[{dt.datetime.now():%H:%M:%S}] {message}\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.after(0, write)

    def selected_maps(self):
        return [self.map_list.get(index) for index in self.map_list.curselection()]

    def select_all(self):
        self.map_list.selection_set(0, "end")

    def select_none(self):
        self.map_list.selection_clear(0, "end")

    def apply_preset(self):
        self.select_none()
        for index, item in enumerate(MAP_TYPES):
            if item in PRESET_MAP.get(self.preset_var.get(), []):
                self.map_list.selection_set(index)

    def choose_output_folder(self):
        folder = filedialog.askdirectory(initialdir=self.output_var.get() or str(DEFAULT_OUTDIR), title='Select the base folder')
        if folder:
            self.output_var.set(folder)

    def configure_ortho(self):
        try:
            points = parse_coord_block(self.coords_text.get("1.0", "end").strip())
            base_region = calcular_region(points, float(self.margin_var.get()), float(self.minimum_var.get()))
        except Exception:
            base_region = {"width_km": 8, "height_km": 8}
        dialog = OrthoOptionsDialog(self, base_region, self.ortho_options)
        self.wait_window(dialog)
        if dialog.result:
            self.ortho_options = dialog.result
            self._actualizar_resumen_ortofoto()
            self.log(
                f"Orthophoto parameters updated: {dialog.result["width_km"]:.4f}x{dialog.result["height_km"]:.4f} km; source {dialog.result["fuente"]}; mode {dialog.result["modo"]}={dialog.result["valor"]}."
            )

    def show_about(self):
        messagebox.showinfo(APP_NAME, f"{APP_NAME}\nGenerator of topographic maps, DEM analysis, high-resolution multi-source orthophotos and 3D meshes.\nDeveloped by and for Integrity Research Program. GPL-3.0.")

    def show_coordinates_help(self):
        messagebox.showinfo('Coordinate format', 'One location per line:\n\nName, latitude, longitude\n\nExample:\nColima volcano, 19.51250, -103.61750\nNevado de Colima, 19.56310, -103.60830')

    def show_ortho_help(self):
        fuentes_txt = "\n".join(f"- {nombre}: {info.get('nota', '')}" for nombre, info in IMAGE_SOURCES.items())
        messagebox.showinfo(
            'HD satellite orthophoto',
            f"The orthophoto downloads real RGB images as a mosaic of parallel tiles,\nwith a fallback base layer (never black gaps), true weighted blending\nbetween neighboring tiles, and color and sharpness matching against a\nrobust reference, overcoming the limit of 4096px per request.\n\nAvailable sources:\n{fuentes_txt}\n\nThe 'Automatic' mode combines several sources: it first tries the most\nsuitable one for the location and, if a tile comes back empty, tries the\nother sources for that same tile before giving up.\n\nThe real resolution always depends on the native coverage available."
        )

    def show_presentacion_help(self):
        messagebox.showinfo(
            'Presentation options',
            "They control what is drawn on each generated figure:\n\n- Points: markers of the locations you entered.\n- Scale and north: scale bar in km and orientation arrow.\n- Grid: coordinate lines and their labels.\n- Attribution: text stating where the information came from\n  (DEM dataset or satellite image service used).\n- Title: map name and longitude/latitude axes.\n\n'Image-only mode' turns all of the above off at once, leaving\nonly the cropped photograph/map without any margin or text."
        )

    def open_output_folder(self):
        folder = Path(self.output_var.get()).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        abrir_carpeta(folder)

    def start_generation(self):
        try:
            selected = self.selected_maps()
            if not selected:
                raise ValueError("Select at least one map type in the '3. Maps to generate' tab.")
            coords = self.coords_text.get("1.0", "end").strip()
            points = parse_coord_block(coords)
            margin, minimum, maximum, exaggeration = float(self.margin_var.get()), float(self.minimum_var.get()), float(self.maximum_var.get()), float(self.exaggeration_var.get())
            base_region = calcular_region(points, margin, minimum)
            validar_region(base_region, maximum)
            only_ortho = all(item == ORTHO_MAP_TYPE for item in selected)
            if not only_ortho and not self.api_var.get().strip():
                raise ValueError("Enter a valid OpenTopography API key for DEM products ('2. DEM' tab).")
            if ORTHO_MAP_TYPE in selected:
                dialog = OrthoOptionsDialog(self, base_region, self.ortho_options)
                self.wait_window(dialog)
                if dialog.result is None:
                    return
                self.ortho_options = dialog.result
                self._actualizar_resumen_ortofoto()
        except Exception as exc:
            messagebox.showerror('Invalid data', str(exc))
            return
        self._save_current_config()
        self.generate_button.configure(state="disabled")
        self.status_var.set('Generating products...')
        self.log('Starting GeoMapLab project.')
        threading.Thread(target=self._generate_worker, daemon=True).start()

    def _generate_worker(self):
        try:
            presentacion = self._recolectar_presentacion()
            result = generar_todo(
                self.api_var.get().strip(), self.coords_text.get("1.0", "end").strip(),
                self.dataset_var.get(), self.selected_maps(), self.output_var.get().strip(),
                float(self.margin_var.get()), float(self.minimum_var.get()), float(self.maximum_var.get()),
                float(self.exaggeration_var.get()), self.ortho_options, self.log, presentacion,
                show_interactive_cb=lambda fn: self.after(0, fn),
            )
            self.after(0, self._generation_done, result[4], result[5])
        except Exception as exc:
            self.after(0, self._generation_error, str(exc))

    def _generation_done(self, outputs, warnings):
        self.generate_button.configure(state="normal")
        self.status_var.set(f"Done. Outputs created: {len(outputs)}.")
        self.log(f"Process finished. Outputs: {len(outputs)}. Warnings: {len(warnings)}.")
        if self.open_folder_var.get():
            self.open_output_folder()
        if self.open_viewer_var.get():
            self.open_3d_viewer()
        messagebox.showinfo("GeoMapLab", f"Process complete.\n\nOutputs created: {len(outputs)}\nWarnings: {len(warnings)}")

    def _generation_error(self, error: str):
        self.generate_button.configure(state="normal")
        self.status_var.set('Error during generation.')
        self.log("ERROR: " + error)
        messagebox.showerror("GeoMapLab -- Error", error)

    def open_3d_viewer(self):
        window = tk.Toplevel(self)
        window.title(f"{APP_NAME} -- 3D viewer")
        window.geometry("660x360")
        frame = ttk.Frame(window, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text='3D file viewer', font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Opens .tif, .stl, .obj, .ply, .png or .jpg files with the system's associated application.\nFor advanced interactive viewing install PyVista.").pack(anchor="w", pady=(10, 16))

        def choose_file():
            path = filedialog.askopenfilename(filetypes=[('Models and rasters', "*.tif *.tiff *.stl *.obj *.ply *.png *.jpg *.jpeg"), ('All', "*.*")])
            if path:
                try:
                    if platform.system() == "Windows":
                        os.startfile(path)
                    elif platform.system() == "Darwin":
                        subprocess.Popen(["open", path])
                    else:
                        subprocess.Popen(["xdg-open", path])
                except Exception as exc:
                    messagebox.showerror('3D viewer', str(exc))
        ttk.Button(frame, text='Select file', command=choose_file).pack(anchor="w")

    def _on_close(self):
        self._save_current_config()
        self.destroy()

