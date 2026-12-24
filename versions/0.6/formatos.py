"""Exportar para QGIS (GeoPackage) y Google Earth (KMZ)."""
from __future__ import annotations
import csv
import io
import json
import sqlite3
import struct
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
import numpy as np
import rasterio
from PIL import Image
from rasterio.vrt import WarpedVRT

WKT_4326 = ('GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
            'UNIT["degree",0.0174532925199433],AUTHORITY["EPSG","4326"]]')


# --------------------------------------------------------------------------- GeoPackage
def _geometria(tipo: int, coordenadas: list) -> bytes:
    """Encabezado GeoPackage + WKB. tipo 1 = punto, 2 = linea."""
    wkb = struct.pack("<BI", 1, tipo)
    if tipo == 2:
        wkb += struct.pack("<I", len(coordenadas))
    wkb += b"".join(struct.pack("<dd", x, y) for x, y in coordenadas)
    return b"GP\x00\x01" + struct.pack("<i", 4326) + wkb


def escribir_gpkg(ruta: Path, capas: dict) -> Path:
    """capas = {nombre: (tipo, [(coordenadas, atributos)])}"""
    ruta.unlink(missing_ok=True)
    con = sqlite3.connect(ruta)
    try:
        con.executescript("""
            PRAGMA application_id = 1196444487;
            PRAGMA user_version = 10300;
            CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY, organization TEXT NOT NULL,
                organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL, description TEXT);
            CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT UNIQUE, description TEXT DEFAULT '',
                last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, srs_id INTEGER);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL,
                srs_id INTEGER NOT NULL, z TINYINT NOT NULL, m TINYINT NOT NULL, PRIMARY KEY (table_name, column_name));
        """)
        con.executemany("INSERT INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,?)", [
            ("Undefined cartesian", -1, "NONE", -1, "undefined", None),
            ("Undefined geographic", 0, "NONE", 0, "undefined", None),
            ("WGS 84", 4326, "EPSG", 4326, WKT_4326, None),
        ])
        for nombre, (tipo, elementos) in capas.items():
            if not elementos:
                continue
            claves = list(dict.fromkeys(k for _, a in elementos for k in a if k.lower() not in ("fid", "geom")))
            columnas = "".join(f', "{k.replace(chr(34), "")}" TEXT' for k in claves)
            con.execute(f'CREATE TABLE "{nombre}" (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom BLOB{columnas})')
            marcas = ",".join("?" * (len(claves) + 1))
            con.executemany(f'INSERT INTO "{nombre}" VALUES (NULL,{marcas})', [
                [_geometria(tipo, c), *(None if a.get(k) is None else str(a.get(k)) for k in claves)] for c, a in elementos
            ])
            xs, ys = [x for c, _ in elementos for x, _y in c], [y for c, _ in elementos for _x, y in c]
            con.execute("INSERT INTO gpkg_contents (table_name,data_type,identifier,min_x,min_y,max_x,max_y,srs_id) VALUES (?,?,?,?,?,?,?,4326)",
                        (nombre, "features", nombre, min(xs), min(ys), max(xs), max(ys)))
            con.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', ?, 4326, 0, 0)", (nombre, "POINT" if tipo == 1 else "LINESTRING"))
        con.commit()
    finally:
        con.close()
    return ruta


# --------------------------------------------------------------------------- recoleccion
def _capas_vectoriales(carpeta: Path) -> dict:
    """Puntos de GeoJSON y lineas de los CSV de lineamientos que haya en la carpeta."""
    capas: dict = {}
    for archivo in carpeta.rglob("*.geojson"):
        elementos = []
        for f in json.loads(archivo.read_text(encoding="utf-8")).get("features", []):
            if f.get("geometry", {}).get("type") == "Point":
                elementos.append(([tuple(f["geometry"]["coordinates"][:2])], f.get("properties") or {}))
        if elementos:
            capas[archivo.stem] = (1, elementos)
    for archivo in carpeta.rglob("*__lineamientos.csv"):
        with archivo.open(encoding="utf-8") as f:
            capas[archivo.stem] = (2, [([(float(r["lon1"]), float(r["lat1"])), (float(r["lon2"]), float(r["lat2"]))],
                                        {"largo_m": r["largo_m"], "azimut": r["azimut_grados"]}) for r in csv.DictReader(f)])
    return capas


def _superposicion(tif: Path) -> tuple[bytes, list]:
    """PNG coloreado y [norte, sur, este, oeste] de un GeoTIFF en cualquier proyeccion."""
    with rasterio.open(tif) as fuente, WarpedVRT(fuente, crs="EPSG:4326") as vrt:
        escala = min(1.0, 2048 / max(vrt.width, vrt.height))
        forma = (max(1, int(vrt.height * escala)), max(1, int(vrt.width * escala)))
        if vrt.count >= 3:
            datos = np.moveaxis(vrt.read(list(range(1, min(vrt.count, 4) + 1)), out_shape=(min(vrt.count, 4), *forma)), 0, 2)
            imagen = Image.fromarray(datos.astype("uint8"))
        else:
            datos = vrt.read(1, out_shape=forma, masked=True).astype("float32").filled(np.nan)
            validos = np.isfinite(datos)
            if not validos.any():
                raise ValueError('no data')
            bajo, alto = np.percentile(datos[validos], [2, 98])
            rgba = matplotlib.colormaps["viridis"](np.clip((np.nan_to_num(datos) - bajo) / max(alto - bajo, 1e-9), 0, 1))
            rgba[..., 3] = validos * 0.75
            imagen = Image.fromarray((rgba * 255).astype("uint8"), "RGBA")
        limites = vrt.bounds
    memoria = io.BytesIO()
    imagen.save(memoria, "PNG")
    return memoria.getvalue(), [limites.top, limites.bottom, limites.right, limites.left]


def escribir_kmz(ruta: Path, capas: dict, rasters: list) -> tuple[Path, list]:
    partes, imagenes, omitidos = [], {}, []
    for i, tif in enumerate(rasters):
        try:
            png, (n, s, e, o) = _superposicion(tif)
        except Exception as exc:
            omitidos.append(f"{tif.name}: {exc}")
            continue
        imagenes[f"files/{i}.png"] = png
        partes.append(f"<GroundOverlay><name>{escape(tif.stem)}</name><visibility>0</visibility><Icon><href>files/{i}.png</href></Icon>"
                      f"<LatLonBox><north>{n}</north><south>{s}</south><east>{e}</east><west>{o}</west></LatLonBox></GroundOverlay>")
    for nombre, (tipo, elementos) in capas.items():
        marcas = []
        for j, (coords, atributos) in enumerate(elementos, 1):
            texto = " ".join(f"{x},{y},0" for x, y in coords)
            geometria = f"<Point><coordinates>{texto}</coordinates></Point>" if tipo == 1 else f"<LineString><tessellate>1</tessellate><coordinates>{texto}</coordinates></LineString>"
            ficha = "\n".join(f"{k}: {v}" for k, v in atributos.items())
            marcas.append(f"<Placemark><name>{escape(str(atributos.get('nombre', j)))}</name><description>{escape(ficha)}</description>{geometria}</Placemark>")
        partes.append(f"<Folder><name>{escape(nombre)}</name>{''.join(marcas)}</Folder>")
    kml = ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>GeoMapLab</name>'
           + "".join(partes) + "</Document></kml>")
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
        for nombre, datos in imagenes.items():
            z.writestr(nombre, datos)
    return ruta, omitidos


def exportar_proyecto(carpeta: Path) -> tuple[list, str]:
    """Junta todo lo de la carpeta en un .gpkg (QGIS) y un .kmz (Google Earth)."""
    capas = _capas_vectoriales(carpeta)
    rasters = [p for p in carpeta.rglob("*.tif") if not p.name.startswith("_")]
    if not capas and not rasters:
        raise ValueError('There are no layers or points in the output folder to export yet.')
    destino = carpeta / "export"
    destino.mkdir(exist_ok=True)
    salidas = []
    if capas:
        salidas.append(escribir_gpkg(destino / "geomaplab.gpkg", capas))
    kmz, omitidos = escribir_kmz(destino / "geomaplab.kmz", capas, rasters)
    salidas.append(kmz)
    texto = (f"Google Earth: {kmz.name} ({len(rasters) - len(omitidos)} images, off by default).\nQGIS: {'geomaplab.gpkg for points and lines; ' if capas else ''}the .tif files open directly.")
    if omitidos:
        texto += '\nSkipped: ' + "; ".join(omitidos)
    return [str(s) for s in salidas], texto
