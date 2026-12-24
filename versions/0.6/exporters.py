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
    APP_NAME,
)

# ---------------------------------------------------------------------------
# v0.5.1: exportacion 3D 100% vectorizada con numpy (antes: bucles Python por
# triangulo que congelaban la app durante minutos/horas con DEMs grandes).
# ---------------------------------------------------------------------------

def _malla(elevation: np.ndarray, bounds, vertical_exaggeration: float = 0.00005):
    elevation = np.asarray(elevation, dtype=np.float64)
    if elevation.ndim != 2 or elevation.shape[0] < 2 or elevation.shape[1] < 2:
        raise ValueError(f"Invalid DEM for a 3D mesh: shape {elevation.shape} (at least 2x2 pixels are required).")
    if not np.isfinite(elevation).any():
        raise ValueError('The DEM has no valid elevation value (all NaN/NoData).')
    rows, columns = elevation.shape
    xs = np.linspace(bounds.left, bounds.right, columns)
    ys = np.linspace(bounds.top, bounds.bottom, rows)
    x_grid, y_grid = np.meshgrid(xs, ys)
    relleno = float(np.nanmin(elevation[np.isfinite(elevation)]))
    z_grid = np.nan_to_num(elevation, nan=relleno, posinf=relleno, neginf=relleno) * vertical_exaggeration
    return x_grid, y_grid, z_grid


def _vertices(x_grid, y_grid, z_grid):
    return np.column_stack([x_grid.ravel(), y_grid.ravel(), z_grid.ravel()])


def _indices_caras(rows: int, columns: int):
    """Dos triangulos por celda, en orden antihorario visto desde arriba (normales hacia +Z)."""
    idx = np.arange(rows * columns, dtype=np.int64).reshape(rows, columns)
    a = idx[:-1, :-1].ravel()   # arriba-izquierda
    b = idx[:-1, 1:].ravel()    # arriba-derecha
    c = idx[1:, :-1].ravel()    # abajo-izquierda
    d = idx[1:, 1:].ravel()     # abajo-derecha
    return np.vstack([np.column_stack([a, c, b]), np.column_stack([b, c, d])])


def exportar_stl(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    """STL binario."""
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    vertices = _vertices(x_grid, y_grid, z_grid)
    faces = _indices_caras(*z_grid.shape)
    triangles = vertices[faces]  # (N, 3, 3)
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    lengths[lengths == 0] = 1.0
    record_dtype = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])
    records = np.zeros(len(faces), dtype=record_dtype)
    records["normal"] = normals / lengths
    records["vertices"] = triangles
    del triangles, normals
    with open(output, "wb") as file:
        file.write(f"{APP_NAME} STL".encode("ascii", "replace").ljust(80, b"\0")[:80])
        file.write(struct.pack("<I", len(records)))
        file.write(records.tobytes())
    return str(output)


def _escribir_texto(file, array: np.ndarray, fmt: str, chunk: int = 200_000):
    """Escribe filas formateadas por bloques (mas rapido que savetxt y con memoria acotada)."""
    for start in range(0, len(array), chunk):
        block = array[start:start + chunk]
        file.write("\n".join(fmt % tuple(row) for row in block.tolist()))
        file.write("\n")


def exportar_obj(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    """OBJ (indices 1-based)."""
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    vertices = _vertices(x_grid, y_grid, z_grid)
    faces = _indices_caras(*z_grid.shape) + 1
    with open(output, "w", encoding="utf-8") as file:
        file.write(f"# {APP_NAME}\n")
        _escribir_texto(file, vertices, "v %.8f %.8f %.8f")
        _escribir_texto(file, faces, "f %d %d %d")
    return str(output)


def exportar_ply(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    """PLY ascii."""
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    vertices = _vertices(x_grid, y_grid, z_grid)
    faces = _indices_caras(*z_grid.shape)
    header = (
        "ply\nformat ascii 1.0\n"
        f"comment {APP_NAME}\n"
        f"element vertex {len(vertices)}\n"
        "property float x\nproperty float y\nproperty float z\n"
        f"element face {len(faces)}\n"
        "property list uchar int vertex_indices\nend_header\n"
    )
    with open(output, "w", encoding="utf-8") as file:
        file.write(header)
        _escribir_texto(file, vertices, "%.8f %.8f %.8f")
        _escribir_texto(file, faces, "3 %d %d %d")
    return str(output)
