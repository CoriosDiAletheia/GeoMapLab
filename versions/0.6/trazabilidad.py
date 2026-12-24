"""Trazabilidad: de donde salio cada archivo, con que exactitud y bajo que licencia.

Cada carpeta de salida lleva un `traceability.json` con una entrada por producto.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import threading
from pathlib import Path

import rasterio

from constants import GML_VERSION

MANIFIESTO = "traceability.json"
_CANDADO = threading.Lock()

# clave: (nombre, licencia / condiciones, exactitud publicada por el proveedor)
FUENTES = {
    "esri": ("Esri World Imagery", 'Esri terms of use; review before commercial use', 'Positional: as stated per point (typically 5 m)'),
    "naip": ("USDA/USGS NAIP", 'Public domain (USA)', 'Positional ~4-6 m'),
    "inegi": ('INEGI orthophotos', 'INEGI free-use terms, with attribution', 'Not published by the service'),
    "pnoa": ('IGN Spain PNOA', "CC-BY 4.0", 'Not published by the service'),
    "swissimage": ("swisstopo SWISSIMAGE", 'swisstopo open data, with attribution', 'Not published by the service'),
    "pdok": ("PDOK / Beeldmateriaal", "CC-BY 4.0", 'Not published by the service'),
    "drones": ("OpenAerialMap", "CC-BY 4.0", 'Depends on each flight; no central quality control'),
    "sentinel2": ("Copernicus Sentinel-2", 'Copernicus data, free use with attribution', 'Positional ~10 m'),
    "landsat": ("USGS Landsat C2 L2", 'Public domain', 'Surface temperature: typical error of 1-3 K'),
    "cop30": ("Copernicus DEM GLO-30", 'Copernicus DEM license, with attribution', 'Vertical < 4 m (LE90); worse under dense forest or on steep slopes'),
    "opentopography": ("DEM via OpenTopography", 'Depends on the chosen dataset', 'Depends on the chosen dataset'),
    "soilgrids": ("ISRIC SoilGrids 2.0", "CC-BY 4.0", 'Statistical model at 250 m; see the uncertainty layers'),
    "macrostrat": ("Macrostrat", "CC-BY 4.0", 'Regional-scale mapping'),
    "worldcover": ("ESA WorldCover 2021", "CC-BY 4.0", 'Global accuracy ~76%'),
    "mrds": ("USGS MRDS", 'Public domain', 'Not updated since 2011; approximate positions'),
    "gvp": ("Smithsonian GVP", 'Use with citation', 'Catalog of Holocene volcanoes'),
    "comcat": ("USGS ComCat", 'Public domain', 'Location uncertainty of several km for old earthquakes'),
    "openmeteo": ("Open-Meteo", 'Free ONLY for non-commercial use; CC-BY 4.0', 'Weather model, not a station on site'),
    "campo": ("The user's field data", 'Property of the user', 'That of the GPS or instrument used'),
}

_POR_NOMBRE = {
    "Esri": "esri", "USGS NAIP": "naip", "INEGI": "inegi", "PNOA": "pnoa", "SWISSIMAGE": "swissimage",
    "PDOK": "pdok", "OpenAerialMap": "drones", "Copernicus Sentinel": "sentinel2",
}


def clave_de_imagen(nombre_fuente: str) -> str:
    return next((v for k, v in _POR_NOMBRE.items() if nombre_fuente.startswith(k)), "esri")


def _huella(ruta: Path) -> str:
    resumen = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1 << 20), b""):
            resumen.update(bloque)
    return resumen.hexdigest()


def _describir(ruta: Path) -> dict:
    ficha = {"archivo": ruta.name, "bytes": ruta.stat().st_size, "sha256": _huella(ruta)}
    if ruta.suffix.lower() in (".tif", ".tiff"):
        with rasterio.open(ruta) as raster:
            ficha.update(crs=str(raster.crs), pixeles=[raster.width, raster.height], tamano_pixel=[raster.res[0], raster.res[1]])
    return ficha


def leer(carpeta) -> list:
    ruta = Path(carpeta) / MANIFIESTO
    if not ruta.exists():
        return []
    return json.loads(ruta.read_text(encoding="utf-8"))


def registrar(rutas, producto: str, fuentes, region: dict | None = None, parametros: dict | None = None,
              fecha_toma: str | None = None, resolucion: str | None = None) -> None:
    """Agrega (o reemplaza) la entrada de `producto` en el manifiesto de su carpeta."""
    archivos = [Path(r) for r in rutas if r and Path(r).is_file()]
    if not archivos:
        return
    carpeta = archivos[0].parent
    entrada = {
        "producto": producto,
        "generado": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "programa": f"GeoMapLab {GML_VERSION}",
        "fuentes": [dict(zip(("nombre", "licencia", "exactitud"), FUENTES[c])) for c in dict.fromkeys(fuentes) if c in FUENTES],
        "fecha_toma": fecha_toma, "resolucion": resolucion, "region_wgs84": region, "parametros": parametros,
        "archivos": [_describir(a) for a in archivos],
    }
    nombres = {a["archivo"] for a in entrada["archivos"]}
    with _CANDADO:
        previas = [e for e in leer(carpeta) if not nombres & {a["archivo"] for a in e["archivos"]}]
        (carpeta / MANIFIESTO).write_text(json.dumps(previas + [entrada], ensure_ascii=False, indent=1, default=str), encoding="utf-8")
