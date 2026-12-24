"""Datos de campo: importar puntos (CSV, GPX, KML/KMZ, GeoJSON, fotos con GPS) y compararlos."""
from __future__ import annotations
import csv
import json
import math
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image

import relieve
from utils import region_from_center

ARCHIVO_PROYECTO = "field_points.geojson"
EXTENSIONES_FOTO = (".jpg", ".jpeg")
_ALIAS = {
    "lat": ("lat", "latitud", "latitude", "y"), "lon": ("lon", "lng", "long", "longitud", "longitude", "x"),
    "nombre": ("nombre", "name", "id", "punto", "muestra"), "elevacion": ("elevacion", "elevacion_m", "elev", "ele", "altitud", "altitude", "z"),
}


def _punto(nombre, lat, lon, elevacion=None, **atributos) -> dict:
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Coordinate out of range: {lat}, {lon}")
    return {"nombre": str(nombre), "lat": lat, "lon": lon,
            "elevacion": float(elevacion) if elevacion not in (None, "") else None,
            "atributos": {k: v for k, v in atributos.items() if v not in (None, "")}}


def _de_csv(ruta: Path) -> list:
    texto = ruta.read_text(encoding="utf-8-sig", errors="replace")
    delimitador = ";" if texto.split("\n", 1)[0].count(";") > texto.split("\n", 1)[0].count(",") else ","
    filas = csv.DictReader(texto.splitlines(), delimiter=delimitador)
    columnas = {c.strip().lower(): c for c in (filas.fieldnames or [])}
    elegidas = {k: next((columnas[a] for a in alias if a in columnas), None) for k, alias in _ALIAS.items()}
    if not elegidas["lat"] or not elegidas["lon"]:
        raise ValueError('The CSV needs latitude and longitude columns (lat, lon).')
    puntos = []
    for i, fila in enumerate(filas, 1):
        extra = {k: v for k, v in fila.items() if k not in elegidas.values() and k}
        puntos.append(_punto(fila.get(elegidas["nombre"]) or f"P{i}", fila[elegidas["lat"]], fila[elegidas["lon"]],
                             fila.get(elegidas["elevacion"]) if elegidas["elevacion"] else None, **extra))
    return puntos


def _texto(nodo, nombre: str) -> str:
    return next((h.text or "" for h in nodo if h.tag.rsplit("}", 1)[-1] == nombre), "").strip()


def _de_gpx(ruta: Path) -> list:
    return [_punto(_texto(n, "name") or f"P{i}", n.get("lat"), n.get("lon"), _texto(n, "ele"),
                   notas=_texto(n, "desc") or _texto(n, "cmt"), fecha=_texto(n, "time"))
            for i, n in enumerate((n for n in ET.parse(ruta).iter() if n.tag.endswith("wpt")), 1)]


def _de_kml(contenido: bytes) -> list:
    puntos = []
    for i, marca in enumerate((n for n in ET.fromstring(contenido).iter() if n.tag.endswith("Placemark")), 1):
        punto = next((n for n in marca.iter() if n.tag.endswith("Point")), None)
        if punto is None:
            continue
        partes = _texto(punto, "coordinates").split(",")
        elevacion = partes[2] if len(partes) > 2 and float(partes[2]) != 0 else None
        puntos.append(_punto(_texto(marca, "name") or f"P{i}", partes[1], partes[0], elevacion, notas=_texto(marca, "description")))
    return puntos


def _de_geojson(ruta: Path) -> list:
    datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    puntos = []
    for i, feature in enumerate(datos.get("features", []), 1):
        geometria = feature.get("geometry") or {}
        if geometria.get("type") != "Point":
            continue
        atributos = dict(feature.get("properties") or {})
        coordenadas = geometria["coordinates"]
        nombre = atributos.pop("nombre", atributos.pop("name", f"P{i}"))
        elevacion = atributos.pop("elevacion", coordenadas[2] if len(coordenadas) > 2 else None)
        puntos.append(_punto(nombre, coordenadas[1], coordenadas[0], elevacion, **atributos))
    return puntos


def _de_foto(ruta: Path) -> list:
    with Image.open(ruta) as imagen:
        exif = imagen.getexif()
        gps = exif.get_ifd(0x8825)
        fecha = exif.get_ifd(0x8769).get(36867) or exif.get(306)
    if not gps or 2 not in gps or 4 not in gps:
        return []

    def grados(valores, referencia):
        g, m, s = (float(v) for v in valores)
        return (g + m / 60 + s / 3600) * (-1 if referencia in ("S", "W") else 1)

    altitud = float(gps[6]) if 6 in gps else None
    return [_punto(ruta.stem, grados(gps[2], gps.get(1)), grados(gps[4], gps.get(3)), altitud, foto=str(ruta), fecha=fecha)]


def importar(ruta) -> list:
    ruta = Path(ruta)
    if ruta.is_dir():
        return [p for f in sorted(ruta.iterdir()) if f.suffix.lower() in EXTENSIONES_FOTO for p in _de_foto(f)]
    extension = ruta.suffix.lower()
    if extension == ".csv":
        return _de_csv(ruta)
    if extension == ".gpx":
        return _de_gpx(ruta)
    if extension == ".kml":
        return _de_kml(ruta.read_bytes())
    if extension == ".kmz":
        with zipfile.ZipFile(ruta) as comprimido:
            return _de_kml(comprimido.read(next(n for n in comprimido.namelist() if n.lower().endswith(".kml"))))
    if extension in (".geojson", ".json"):
        return _de_geojson(ruta)
    if extension in EXTENSIONES_FOTO:
        return _de_foto(ruta)
    raise ValueError(f"Format not recognized: {extension}")


def guardar(puntos: list, carpeta: Path) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / ARCHIVO_PROYECTO
    ruta.write_text(json.dumps({"type": "FeatureCollection", "features": [{
        "type": "Feature", "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
        "properties": {"nombre": p["nombre"], "elevacion": p["elevacion"], **p["atributos"]},
    } for p in puntos]}, ensure_ascii=False, indent=1), encoding="utf-8")
    return ruta


def cargar(carpeta: Path) -> list:
    ruta = carpeta / ARCHIVO_PROYECTO
    return _de_geojson(ruta) if ruta.exists() else []


def region_de(puntos: list, margen_km: float = 1.0) -> dict:
    lats, lons = [p["lat"] for p in puntos], [p["lon"] for p in puntos]
    lat, lon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
    alto = (max(lats) - min(lats)) * 111.32 + 2 * margen_km
    ancho = (max(lons) - min(lons)) * 111.32 * math.cos(math.radians(lat)) + 2 * margen_km
    if max(alto, ancho) > 100:
        raise ValueError('The points span more than 100 km; split them into several projects.')
    return region_from_center(lat, lon, ancho, alto)


def muestrear(tif, puntos: list) -> list:
    """Valor de un GeoTIFF (lat/lon) en cada punto; None fuera de la imagen."""
    with rasterio.open(tif) as raster:
        datos = raster.read(1)
        valores = []
        for p in puntos:
            fila, columna = raster.index(p["lon"], p["lat"])
            dentro = 0 <= fila < raster.height and 0 <= columna < raster.width
            v = float(datos[fila, columna]) if dentro else math.nan
            valores.append(None if not math.isfinite(v) else v)
    return valores


def comparar_elevacion(puntos: list) -> dict:
    """Elevacion de campo contra Copernicus GLO-30: diferencia por punto, sesgo y RMSE."""
    region = region_de(puntos)
    z = relieve.dem_abierto(region)
    filas = []
    for p in puntos:
        dem = float(z[relieve.a_celda(region, z.shape, p["lat"], p["lon"])])
        dif = None if p["elevacion"] is None or not math.isfinite(dem) else p["elevacion"] - dem
        filas.append({"nombre": p["nombre"], "campo_m": p["elevacion"], "dem_m": round(dem, 1),
                      "diferencia_m": None if dif is None else round(dif, 1)})
    difs = np.array([f["diferencia_m"] for f in filas if f["diferencia_m"] is not None], dtype=float)
    resumen = {"puntos": len(filas), "con_elevacion": int(difs.size)}
    if difs.size:
        resumen.update(sesgo_m=round(float(difs.mean()), 2), rmse_m=round(float(np.sqrt((difs ** 2).mean())), 2),
                       desviacion_m=round(float(difs.std()), 2))
    return {"resumen": resumen, "filas": filas}
