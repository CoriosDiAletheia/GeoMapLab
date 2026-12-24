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

from analysis import (
    calc_aspecto, calc_curv_perfil, calc_curv_plana, calc_drenaje, calc_hillshade,
    calc_hillshade_multi, calc_pendiente, calc_tpi, calc_tri, calc_visibilidad,
    perfil_topografico, tiene_variacion,
)
from cartography import finalizar, titulo_mapa
from dem import descargar_dem, leer_dem, reproyectar_utm, upsample_si_necesario
from exporters import exportar_obj, exportar_ply, exportar_stl
from orthophoto import descargar_ortofoto_mosaico, MAX_TOTAL_PIXELS_LADO
from utils import (
    calcular_region, clasificar_calidad, name_from_coords_text, parse_coord_block,
    pixel_m, region_from_center, slugify, validar_region,
)

_LEER_DEM_CACHE: dict = {}


def _leer_dem_cacheado(path):
    clave = str(path)
    if clave not in _LEER_DEM_CACHE:
        _LEER_DEM_CACHE[clave] = leer_dem(path)
    return _LEER_DEM_CACHE[clave]

def graficar_mapa(tif_path, tif_utm_path, points, region, map_type, dataset_name, output_base, vert_exag_3d=1.0, presentacion=None, log_fn=None, show_interactive_cb=None):
    raw, bounds, raw_transform, _ = _leer_dem_cacheado(tif_path)
    if tif_utm_path and Path(tif_utm_path).exists():
        utm, _utm_bounds, utm_transform, _ = _leer_dem_cacheado(tif_utm_path)
    else:
        utm, utm_transform = raw, raw_transform
    visual, _visual_transform = upsample_si_necesario(raw, raw_transform, region["center_lat"])
    extent = [bounds.left, bounds.right, bounds.bottom, bounds.top]
    rows, columns = visual.shape
    longitudes, latitudes = np.linspace(bounds.left, bounds.right, columns), np.linspace(bounds.top, bounds.bottom, rows)
    meters = pixel_m(raw_transform, region["center_lat"])
    output_base = str(output_base)

    if map_type == 'Export STL':
        output = output_base + ".stl"
        if log_fn:
            log_fn(f"Generating vectorized STL mesh ({raw.shape[0]}x{raw.shape[1]} px)...")
        exportar_stl(raw, bounds, output)
        return output
    if map_type == 'Export OBJ':
        output = output_base + ".obj"
        if log_fn:
            log_fn(f"Generating vectorized OBJ mesh ({raw.shape[0]}x{raw.shape[1]} px)...")
        exportar_obj(raw, bounds, output)
        return output
    if map_type == 'Export PLY':
        output = output_base + ".ply"
        if log_fn:
            log_fn(f"Generating vectorized PLY mesh ({raw.shape[0]}x{raw.shape[1]} px)...")
        exportar_ply(raw, bounds, output)
        return output
    if map_type == 'Interactive 3D (PyVista)':
        if not HAS_PYVISTA:
            raise ImportError('PyVista is not installed. Run: pip install pyvista')
        step = max(1, raw.shape[0] // 300, raw.shape[1] // 300)
        z_values = raw[::step, ::step]
        grid = pv.ImageData()
        grid.dimensions = (z_values.shape[1], z_values.shape[0], 1)
        grid.origin = (bounds.left, bounds.bottom, 0)
        grid.spacing = ((bounds.right - bounds.left) / max(z_values.shape[1] - 1, 1),
                         (bounds.top - bounds.bottom) / max(z_values.shape[0] - 1, 1), 1)
        grid.point_data["elevation"] = z_values.flatten(order="F")
        warped = grid.warp_by_scalar("elevation", factor=vert_exag_3d * 0.0001)

        def _mostrar_pyvista():
            plotter = pv.Plotter(title=f"{APP_NAME} - {map_type}")
            plotter.add_mesh(warped, scalars="elevation", cmap="terrain", show_scalar_bar=True)
            plotter.show()

        if show_interactive_cb is not None:
            show_interactive_cb(_mostrar_pyvista)   # se ejecuta en el hilo principal (ver parche ui.py)
        else:
            _mostrar_pyvista()
        return None
    if map_type == 'Interactive 3D (Plotly)':
        if not HAS_PLOTLY:
            raise ImportError('Plotly is not installed. Run: pip install plotly')
        step = max(1, raw.shape[0] // 200, raw.shape[1] // 200)
        z_values = raw[::step, ::step]
        xs, ys = np.linspace(bounds.left, bounds.right, z_values.shape[1]), np.linspace(bounds.bottom, bounds.top, z_values.shape[0])
        colorscale = [[0.0, "#053061"], [0.1, "#2166ac"], [0.2, "#4dac26"], [0.4, "#b8e186"], [0.6, "#f7f7f7"], [0.75, "#d6604d"], [0.9, "#8b4513"], [1.0, "#ffffff"]]
        figure = go.Figure(go.Surface(z=z_values, x=xs, y=ys, colorscale=colorscale, showscale=True))
        figure.update_layout(title=titulo_mapa(map_type, dataset_name, meters), scene=dict(xaxis_title='Longitude', yaxis_title='Latitude', zaxis_title='Elevation (m)', aspectmode="manual", aspectratio=dict(x=1, y=region["height_km"] / max(region["width_km"], 0.1), z=vert_exag_3d * 0.15)))
        output = output_base + "_3d_plotly.html"
        figure.write_html(output)
        return output
    if map_type in ('3D surface', '3D shaded'):
        step = max(1, visual.shape[0] // 200, visual.shape[1] // 200)
        z_values = visual[::step, ::step]
        rows_3d, columns_3d = z_values.shape
        x_grid, y_grid = np.meshgrid(np.linspace(bounds.left, bounds.right, columns_3d), np.linspace(bounds.bottom, bounds.top, rows_3d))
        figure = plt.figure(figsize=(14, 10))
        axis = figure.add_subplot(111, projection="3d")
        if map_type == '3D surface':
            axis.plot_surface(x_grid, y_grid, z_values, cmap="terrain", linewidth=0, antialiased=True, alpha=0.96)
        else:
            shade = LightSource(azdeg=315, altdeg=45).shade(z_values, cmap=plt.get_cmap("terrain"), vert_exag=vert_exag_3d)
            axis.plot_surface(x_grid, y_grid, z_values, facecolors=shade, linewidth=0, antialiased=True, alpha=0.96)
        axis.set_xlabel('Longitude')
        axis.set_ylabel('Latitude')
        axis.set_zlabel("Elev. (m)")
        axis.set_title(titulo_mapa(map_type, dataset_name, meters))
        output = output_base + ".png"
        plt.tight_layout()
        plt.savefig(output, dpi=200)
        plt.close(figure)
        return output
    if map_type == 'Topographic profile':
        distances, elevations = perfil_topografico(raw, bounds, points)
        if distances is None:
            raise ValueError('At least two points are needed for the topographic profile.')
        figure, axis = plt.subplots(figsize=(13, 5))
        axis.fill_between(distances, np.nanmin(elevations) - 10, elevations, alpha=0.4, color="#8B6914")
        axis.plot(distances, elevations, color="#5a3e28", lw=1.6)
        axis.grid(True, alpha=0.3)
        axis.set_xlabel('Distance (km)')
        axis.set_ylabel('Elevation (m)')
        axis.set_title(f"Profile: {points[0]['nombre']} → {points[-1]['nombre']}")
        output = output_base + ".png"
        plt.tight_layout()
        plt.savefig(output, dpi=300, bbox_inches="tight")
        plt.close(figure)
        return output

    output = output_base + ".png"
    figure, axis = plt.subplots(figsize=(13, 10))
    if map_type == 'Shaded topography':
        axis.imshow(calc_hillshade(visual), extent=extent, origin="upper")
    elif map_type == 'Multidirectional hillshade':
        axis.imshow(calc_hillshade_multi(visual), extent=extent, origin="upper")
    elif map_type == 'Hypsometric':
        image = axis.imshow(visual, extent=extent, origin="upper", cmap="terrain")
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Elevation (m)')
    elif map_type == 'Contour lines':
        image = axis.imshow(visual, extent=extent, origin="upper", cmap="gist_earth", alpha=0.88)
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Elevation (m)')
        if tiene_variacion(visual):
            contours = axis.contour(longitudes, latitudes, visual, levels=20, colors="black", linewidths=0.45, alpha=0.65)
            axis.clabel(contours, inline=True, fontsize=7, fmt="%d m")
    elif map_type == 'Relief + contours':
        axis.imshow(calc_hillshade(visual), extent=extent, origin="upper")
        if tiene_variacion(visual):
            contours = axis.contour(longitudes, latitudes, visual, levels=16, colors="white", linewidths=0.4, alpha=0.72)
            axis.clabel(contours, inline=True, fontsize=7, fmt="%d m", colors="white")
    elif map_type == 'Grayscale elevation':
        image = axis.imshow(visual, extent=extent, origin="upper", cmap="gray")
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Elevation (m)')
    elif map_type == 'Scientific hybrid map':
        axis.imshow(calc_hillshade(visual), extent=extent, origin="upper")
        image = axis.imshow(visual, extent=extent, origin="upper", cmap="cividis", alpha=0.35)
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Elevation (m)')
        if tiene_variacion(visual):
            contours = axis.contour(longitudes, latitudes, visual, levels=12, colors="black", linewidths=0.3, alpha=0.45)
            axis.clabel(contours, inline=True, fontsize=7, fmt="%d m")
    elif map_type == 'Slope':
        values, _ = upsample_si_necesario(calc_pendiente(utm, utm_transform), utm_transform, region["center_lat"])
        image = axis.imshow(values, extent=extent, origin="upper", cmap="magma")
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Slope (°)')
    elif map_type == 'Aspect':
        values, _ = upsample_si_necesario(calc_aspecto(utm, utm_transform), utm_transform, region["center_lat"])
        image = axis.imshow(values, extent=extent, origin="upper", cmap="twilight")
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Aspect (°)')
    elif map_type == 'Profile curvature':
        values, _ = upsample_si_necesario(calc_curv_perfil(utm, utm_transform), utm_transform, region["center_lat"])
        limit = max(float(np.nanpercentile(np.abs(values), 97)), 1e-10)
        image = axis.imshow(values, extent=extent, origin="upper", cmap="RdBu_r", vmin=-limit, vmax=limit)
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Profile curv. (1/m)')
    elif map_type == 'Plan curvature':
        values, _ = upsample_si_necesario(calc_curv_plana(utm, utm_transform), utm_transform, region["center_lat"])
        limit = max(float(np.nanpercentile(np.abs(values), 97)), 1e-10)
        image = axis.imshow(values, extent=extent, origin="upper", cmap="PiYG", vmin=-limit, vmax=limit)
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Plan curv. (1/m)')
    elif map_type == 'TPI (roughness)':
        values = calc_tpi(visual)
        limit = max(float(np.nanpercentile(np.abs(values), 97)), 1e-10)
        image = axis.imshow(values, extent=extent, origin="upper", cmap="RdBu_r", vmin=-limit, vmax=limit)
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label("TPI (m)")
    elif map_type == "TRI":
        image = axis.imshow(calc_tri(visual), extent=extent, origin="upper", cmap="YlOrRd")
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label("TRI (m)")
    elif map_type == 'Drainage network':
        accumulation, threshold = calc_drenaje(visual)
        axis.imshow(calc_hillshade(visual), extent=extent, origin="upper", alpha=0.7)
        overlay = np.zeros((*visual.shape, 4))
        overlay[accumulation >= threshold] = [0.0, 0.35, 0.9, 0.85]
        axis.imshow(overlay, extent=extent, origin="upper")
    elif map_type == 'Visibility map':
        row, column = visual.shape[0] // 2, visual.shape[1] // 2
        image = axis.imshow(calc_visibilidad(visual, row, column), extent=extent, origin="upper", cmap="RdYlGn", vmin=0, vmax=1, alpha=0.85)
        colorbar = plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02, ticks=[0, 0.5, 1])
        colorbar.set_ticklabels(['Hidden', "—", "Visible"])
        axis.scatter(bounds.left + (bounds.right - bounds.left) * (column / visual.shape[1]), bounds.bottom + (bounds.top - bounds.bottom) * (1 - row / visual.shape[0]), c="blue", s=80, marker="*", zorder=12, label='Observer')
        axis.legend(fontsize=8)
    elif map_type in COLORMAPS_PALETA:
        image = axis.imshow(visual, extent=extent, origin="upper", cmap=COLORMAPS_PALETA[map_type])
        plt.colorbar(image, ax=axis, shrink=0.84, pad=0.02).set_label('Elevation (m)')
    else:
        plt.close(figure)
        raise ValueError(f"Unsupported map type: {map_type}")
    finalizar(figure, axis, points, region, dataset_name, meters, map_type, output, presentacion)
    return output

def generar_informe(region, dataset_name, meters, tif_path, outputs, warnings, coords_text, map_types, outdir, base_name):
    quality, quality_label = clasificar_calidad(meters) if meters else ("n/a", "n/a")
    lines = [
        "═" * 72, '  GeoMapLab v0 — Project report', f"  Generated: {dt.datetime.now():%Y-%m-%d %H:%M:%S}", "═" * 72, "",
        'REGION', f"  Center       : {region['center_lat']:.6f}, {region['center_lon']:.6f}", f"  Extent       : {region['width_km']:.2f} × {region['height_km']:.2f} km", f"  Bounding box : S={region['south']:.5f}  N={region['north']:.5f}", f"                 W={region['west']:.5f}  E={region['east']:.5f}", "",
        "DEM", f"  Dataset      : {dataset_name}", f"  Resolution   : ~{meters:.1f} m/px ({quality_label}) [{quality}]" if meters else '  Resolution   : not required', f"  File         : {tif_path}", "",
        "COORDENADAS", coords_text.strip(), "", 'REQUESTED PRODUCTS', *[f"  - {item}" for item in map_types], "", "SALIDAS", *[f"  - {item}" for item in outputs],
    ]
    if warnings:
        lines += ["", "ADVERTENCIAS", *[f"  - {item}" for item in warnings]]
    lines += ["", "═" * 72]
    path = Path(outdir) / f"{base_name}__report.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)

def generar_todo(api_key, coords_text, dataset_label, map_types, outdir, margen_km, min_size_km, max_km, vert_exag_3d=1.0, ortho_options=None, log_fn=None, presentacion=None, show_interactive_cb=None):
    def log(message: str):
        if log_fn:
            log_fn(message)

    _LEER_DEM_CACHE.clear()
    log(f"Compute engine: {GPU_INFO}.")

    points = parse_coord_block(coords_text)
    base_region = calcular_region(points, margen_km=margen_km, min_size_km=min_size_km)
    validar_region(base_region, max_km)
    output_dir = Path(outdir)
    output_dir.mkdir(parents=True, exist_ok=True)
    base_name = name_from_coords_text(coords_text)
    outputs, warnings = [], []

    ortho_options = ortho_options or {}
    if ortho_options.get("custom_extent"):
        ortho_region = region_from_center(
            base_region["center_lat"], base_region["center_lon"],
            ortho_options["width_km"], ortho_options["height_km"],
        )
    else:
        ortho_region = calcular_region(points, margen_km=margen_km, min_size_km=0.0)

    needs_dem = any(item != ORTHO_MAP_TYPE for item in map_types)
    tif_path, tif_utm_path, dataset_real, meters = None, None, 'Not required', 0.0
    if needs_dem:
        log('Downloading DEM...')
        tif_path, dataset_real, _nominal = descargar_dem(base_region, api_key, dataset_label, output_dir, log)
        log('Reprojecting to UTM...')
        tif_utm_path, _ = reproyectar_utm(tif_path, base_region["center_lat"], base_region["center_lon"], output_dir)
        elevation, _bounds, transform, _crs = _leer_dem_cacheado(tif_path)
        meters = pixel_m(transform, base_region["center_lat"])
        quality, _label = clasificar_calidad(meters)
        log(f"Actual DEM resolution: ~{meters:.0f} m/px ({quality}).")
    else:
        log('Only an orthophoto was requested: no DEM will be downloaded and no API key is needed.')

    for map_type in map_types:
        try:
            if map_type == ORTHO_MAP_TYPE:
                fuente_nombre = ortho_options.get("fuente", DEFAULT_IMAGE_SOURCE)
                modo = ortho_options.get("modo", "pixeles_lado")
                valor = ortho_options.get("valor", ortho_options.get("long_side_px", ESRI_MAX_IMAGE_DIMENSION))
                max_lado_total_px = ortho_options.get("max_lado_total_px", MAX_TOTAL_PIXELS_LADO)
                log(
                    f"Generating orthophoto: region {ortho_region["width_km"]:.4f}x{ortho_region["height_km"]:.4f} km; source {fuente_nombre}; mode {modo}={valor}."
                )
                output_base = output_dir / f"{base_name}__ortofoto_satelital_hd"
                result, _metadata = descargar_ortofoto_mosaico(
                    ortho_region, output_base, fuente_nombre, modo, valor, max_lado_total_px, log, presentacion,
                )
                outputs.append(result)
                continue
            limit = QUALITY_LIMITS.get(map_type)
            if limit and meters > limit:
                warning = f"'{map_type}' skipped: {meters:.0f} m/px > limit {limit} m/px."
                warnings.append(warning)
                log("AVISO " + warning)
                continue
            log(f"Generating: {map_type}...")
            result = graficar_mapa(tif_path, tif_utm_path, points, base_region, map_type, dataset_real, output_dir / f"{base_name}__{slugify(map_type)}", vert_exag_3d, presentacion, log_fn=log, show_interactive_cb=show_interactive_cb)
            if result:
                outputs.append(result)
                log(f"Created: {Path(result).name}")
        except Exception as exc:
            warning = f"'{map_type}' failed: {exc}"
            warnings.append(warning)
            log("ERROR " + warning)

    log('Generating report...')
    outputs.append(generar_informe(base_region, dataset_real, meters, tif_path or 'Not downloaded', outputs, warnings, coords_text, map_types, output_dir, base_name))
    return base_region, str(tif_path) if tif_path else "", dataset_real, meters, outputs, warnings
