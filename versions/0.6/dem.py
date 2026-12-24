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

from constants import (
    DATASETS_PRIORITY, DATASETS_DICT,
)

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
        # Las esquinas sin dato quedan como nodata; sin esto se rellenaban con 0 m.
        vacio = source.nodata if source.nodata is not None else -9999
        metadata.update(crs=destination_crs, transform=transform, width=width, height=height, nodata=vacio, dtype="float32")
        with rasterio.open(out_path, "w", **metadata) as destination:
            rasterio.warp.reproject(source=rasterio.band(source, 1), destination=rasterio.band(destination, 1), src_transform=source.transform, src_crs=source.crs, dst_transform=transform, dst_crs=destination_crs, src_nodata=source.nodata, dst_nodata=vacio, resampling=Resampling.bilinear)
    return out_path, destination_crs

def upsample_si_necesario(elevation: np.ndarray, transform, latitude: float, target_m: float = 60):
    meters = pixel_m(transform, latitude)
    if meters <= target_m:
        return elevation, transform
    factor = min(meters / target_m, 4.0)
    return ndimage_zoom(elevation, factor, order=1), transform * transform.scale(1 / factor, 1 / factor)

