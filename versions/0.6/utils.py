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


def slugify(text: str) -> str:
    result = "".join(ch.lower() if ch.isalnum() else "_" for ch in str(text).strip())
    return "_".join(part for part in result.split("_") if part)[:80] or "punto"

def name_from_coords_text(coords_text: str) -> str:
    lines = [line.strip() for line in coords_text.strip().splitlines() if line.strip()]
    return slugify(lines[0].split(",")[0].strip()) if lines else "sin_nombre"

def km_to_deg_lat(km: float) -> float:
    return km / 111.32

def km_to_deg_lon(km: float, latitude: float) -> float:
    cosine = math.cos(math.radians(latitude))
    if abs(cosine) < 1e-10:
        raise ValueError('Latitude too close to the poles.')
    return km / (111.32 * cosine)

def parse_coord_block(text: str) -> list[dict]:
    points = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 3:
            raise ValueError(f"Line {number}: use 'Name, lat, lon'.")
        try:
            latitude, longitude = float(parts[1]), float(parts[2])
        except ValueError as exc:
            raise ValueError(f"Line {number}: latitude and longitude must be numbers.") from exc
        if not -90 <= latitude <= 90:
            raise ValueError(f"Line {number}: latitude out of range.")
        if not -180 <= longitude <= 180:
            raise ValueError(f"Line {number}: longitude out of range.")
        points.append({"nombre": parts[0] or f"Point {number}", "lat": latitude, "lon": longitude})
    if not points:
        raise ValueError('No valid coordinates were found.')
    return points

def calcular_region(points: list[dict], margen_km: float = 3, min_size_km: float = 8) -> dict:
    lats = np.array([point["lat"] for point in points], dtype=float)
    lons = np.array([point["lon"] for point in points], dtype=float)
    center_lat = float((lats.min() + lats.max()) / 2)
    center_lon = float((lons.min() + lons.max()) / 2)
    height = max((lats.max() - lats.min()) * 111.32 + 2 * margen_km, min_size_km)
    width = max((lons.max() - lons.min()) * 111.32 * math.cos(math.radians(center_lat)) + 2 * margen_km, min_size_km)
    return region_from_center(center_lat, center_lon, width, height)

def region_from_center(latitude: float, longitude: float, width_km: float, height_km: float | None = None) -> dict:
    height_km = width_km if height_km is None else height_km
    if width_km <= 0 or height_km <= 0:
        raise ValueError('The extent in kilometers must be greater than zero.')
    dlat = km_to_deg_lat(height_km / 2)
    dlon = km_to_deg_lon(width_km / 2, latitude)
    return {
        "south": latitude - dlat, "north": latitude + dlat,
        "west": longitude - dlon, "east": longitude + dlon,
        "center_lat": latitude, "center_lon": longitude,
        "width_km": float(width_km), "height_km": float(height_km),
    }

def validar_region(region: dict, max_km: float = 600) -> None:
    if region["width_km"] > max_km or region["height_km"] > max_km:
        raise ValueError(f"Region too large: maximum allowed {max_km:g} km.")

def pixel_m(transform, latitude: float) -> float:
    return float(max(abs(transform.a) * 111320 * math.cos(math.radians(latitude)), abs(transform.e) * 111320))

def clasificar_calidad(meters_per_pixel: float) -> tuple[str, str]:
    if meters_per_pixel <= 35:
        return "alta", "≤35 m/px"
    if meters_per_pixel <= 100:
        return "media", "≤100 m/px"
    if meters_per_pixel <= 250:
        return "baja", "≤250 m/px"
    return "muy_baja", f"~{meters_per_pixel:.0f} m/px"

def abrir_carpeta(path: str | Path) -> None:
    path = str(path)
    if platform.system() == "Windows":
        os.startfile(path)
    elif platform.system() == "Darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])

