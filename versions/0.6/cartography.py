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
    PRESENTACION_DEFAULT, GML_VERSION,
)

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
    text = f"Dataset: {dataset_name}  |  Resolution: {label}  |  Extent: {region['width_km']:.1f}×{region['height_km']:.1f} km  |  Center: ({region['center_lat']:.5f}, {region['center_lon']:.5f})  |  {dt.datetime.now():%Y-%m-%d %H:%M}  |  GeoMapLab {GML_VERSION}"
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
