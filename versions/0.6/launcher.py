"""Punto unico de entrada de GeoMapLab GMLv0.6.

Ejecutar siempre este archivo, sin importar el directorio de trabajo activo:
    python launcher.py
"""
from __future__ import annotations
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
os.chdir(PROJECT_ROOT)
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ui import GeoMapLabApp


def main() -> None:
    GeoMapLabApp().mainloop()


if __name__ == "__main__":
    main()
