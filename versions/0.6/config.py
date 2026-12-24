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
    CONFIG_FILE,
)

def load_config() -> dict:
    try:
        if CONFIG_FILE.exists():
            with CONFIG_FILE.open("r", encoding="utf-8") as file:
                result = json.load(file)
                return result if isinstance(result, dict) else {}
    except Exception:
        pass
    return {}

def save_config(config: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

