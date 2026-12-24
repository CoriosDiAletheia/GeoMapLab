"""Informacion geocientifica publica: informe de un punto y capas de una region.

Fuentes (todas sin clave): Macrostrat (geologia), ISRIC SoilGrids (suelos),
Open-Meteo (clima), Landsat via Planetary Computer (temperatura del suelo),
Sentinel-2 via Earth Search (indices), ESA WorldCover (cobertura), USGS
(sismos y yacimientos), Smithsonian GVP (volcanes), OpenAerialMap (drones).
"""
from __future__ import annotations
import concurrent.futures as cf
import datetime as dt
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch
import numpy as np
import rasterio
from scipy.ndimage import binary_dilation
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject

from captura import esri_en_punto
from cartography import add_grid, add_north_arrow, add_scalebar, poner_puntos
from constants import GML_VERSION, PRESENTACION_DEFAULT
from utils import region_from_center
from trazabilidad import registrar
from web import buscar_stac, lonlat_a_mercator, mosaico_xyz, pedir, pedir_json

UTC = dt.timezone.utc
GDAL_REMOTO = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="60", GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="1")
MACROSTRAT = "https://macrostrat.org/api/v2/geologic_units/map"
MACROSTRAT_TESELAS = "https://tiles.macrostrat.org/carto/{z}/{x}/{y}.png"
SOILGRIDS = "https://maps.isric.org/mapserv"
PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PC_TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2"

# propiedad SoilGrids: (nombre, divisor a unidades utiles, unidad, paleta)
SUELOS = {
    "clay": ('Clay', 10, "%", "YlOrBr"),
    "sand": ('Sand', 10, "%", "YlOrBr"),
    "silt": ('Silt', 10, "%", "YlOrBr"),
    "phh2o": ("pH", 10, "pH", "RdYlBu"),
    "soc": ('Organic carbon', 10, "g/kg", "YlGn"),
    "nitrogen": ('Total nitrogen', 100, "g/kg", "YlGn"),
    "cec": ('Cation exchange capacity', 10, "cmol(c)/kg", "viridis"),
    "bdod": ('Bulk density', 100, "kg/dm3", "cividis"),
}
GRUPOS_WRB = [
    "Acrisols", "Albeluvisols", "Alisols", "Andosols", "Arenosols", "Calcisols", "Cambisols", "Chernozems",
    "Cryosols", "Durisols", "Ferralsols", "Fluvisols", "Gleysols", "Gypsisols", "Histosols", "Kastanozems",
    "Leptosols", "Lixisols", "Luvisols", "Nitisols", "Phaeozems", "Planosols", "Plinthosols", "Podzols",
    "Regosols", "Solonchaks", "Solonetz", "Stagnosols", "Umbrisols", "Vertisols",
]
COBERTURA = {
    10: ('Trees', "#006400"), 20: ('Shrubland', "#ffbb22"), 30: ('Grassland', "#ffff4c"), 40: ('Cropland', "#f096ff"),
    50: ('Built-up', "#fa0000"), 60: ('Bare soil', "#b4b4b4"), 70: ('Snow or ice', "#f0f0f0"),
    80: ('Water', "#0064c8"), 90: ('Wetland', "#0096a0"), 95: ('Mangrove', "#00cf75"), 100: ('Moss and lichen', "#fae6a0"),
}
# indice: (nombre, banda_a, banda_b, forma, paleta, ocultar_vegetacion)
INDICES = {
    "ndvi": ('Vegetation (NDVI)', "nir", "red", "normalizado", "RdYlGn", False),
    "ndwi": ('Water (NDWI)', "green", "nir", "normalizado", "BrBG", False),
    "oxidos": ('Iron oxide indicator', "red", "blue", "cociente", "inferno", True),
    "arcillas": ('Clay and hydroxyl indicator', "swir16", "swir22", "cociente", "magma", True),
    "ferrosos": ('Ferrous mineral indicator', "swir16", "nir08", "cociente", "cividis", True),
}
AVISO_INDICES = 'Relative spectral indicator: it shows anomalies to check in the field, it is NOT a mineral concentration.'

CAPAS = {
    'Geology (units)': ("geologia",),
    'Deposits, volcanoes and earthquakes': ("recursos",),
    'Soil type (WRB)': ("wrb",),
    **{f"Soil: {v[0]} (0-5 cm)": ("suelo", k) for k, v in SUELOS.items()},
    'Surface temperature (Landsat)': ("temperatura",),
    'Land cover (ESA WorldCover)': ("cobertura",),
    **{v[0]: ("indice", k) for k, v in INDICES.items()},
}


# --------------------------------------------------------------------------- consultas
def geologia_en_punto(lat, lon) -> list:
    unidades = pedir_json(MACROSTRAT, params={"lat": lat, "lng": lon}).get("success", {}).get("data", [])
    return [{
        "nombre": u.get("name") or u.get("strat_name") or '(unnamed)', "litologia": u.get("lith", ""),
        "edad": u.get("best_int_name", ""), "edad_ma": [u.get("t_age"), u.get("b_age")],
        "escala_del_mapa": u.get("scale", ""), "color": u.get("color"),
    } for u in unidades]


def _wcs(mapa: str, cobertura: str, region: dict) -> bytes:
    margen = 0.005
    respuesta = pedir(SOILGRIDS, params=[
        ("map", f"/map/{mapa}.map"), ("SERVICE", "WCS"), ("VERSION", "2.0.1"), ("REQUEST", "GetCoverage"),
        ("COVERAGEID", cobertura), ("FORMAT", "image/tiff"),
        ("SUBSET", f"long({region['west'] - margen},{region['east'] + margen})"),
        ("SUBSET", f"lat({region['south'] - margen},{region['north'] + margen})"),
        ("SUBSETTINGCRS", "http://www.opengis.net/def/crs/EPSG/0/4326"),
        ("OUTPUTCRS", "http://www.opengis.net/def/crs/EPSG/0/4326"),
    ], timeout=120)
    if "tiff" not in respuesta.headers.get("Content-Type", ""):
        raise RuntimeError('SoilGrids did not return a raster for this region.')
    return respuesta.content


def _soilgrids(mapa: str, cobertura: str, region: dict, forma: tuple) -> np.ndarray:
    with rasterio.MemoryFile(_wcs(mapa, cobertura, region)) as memoria, memoria.open() as fuente:
        datos = fuente.read(1).astype("float32")
        if fuente.nodata is not None:
            datos[datos == fuente.nodata] = np.nan
        destino = np.full(forma, np.nan, dtype="float32")
        reproject(datos, destino, src_transform=fuente.transform, src_crs=fuente.crs, src_nodata=np.nan,
                  dst_transform=_transform(region, forma), dst_crs="EPSG:4326", dst_nodata=np.nan,
                  resampling=Resampling.nearest)
    return destino


def suelo_en_punto(lat, lon) -> dict:
    region = region_from_center(lat, lon, 0.6, 0.6)

    def valor(propiedad):
        nombre, divisor, unidad, _ = SUELOS[propiedad]
        datos = _soilgrids(propiedad, f"{propiedad}_0-5cm_mean", region, (3, 3))
        v = float(datos[1, 1]) if np.isfinite(datos[1, 1]) else 0.0
        return nombre, (f"{v / divisor:g} {unidad}" if v > 0 else 'no data')

    def grupo():
        codigo = _soilgrids("wrb", "MostProbable", region, (3, 3))[1, 1]
        if not np.isfinite(codigo) or not 0 <= codigo < len(GRUPOS_WRB):
            return 'no data'
        return GRUPOS_WRB[int(codigo)]

    with cf.ThreadPoolExecutor(max_workers=4) as ejecutor:
        valores = dict(ejecutor.map(valor, SUELOS))
    return {"grupo_wrb_mas_probable": grupo(), **valores}


def clima_en_punto(lat, lon) -> dict:
    anio = dt.date.today().year - 1
    ahora = pedir_json("https://api.open-meteo.com/v1/forecast", params={
        "latitude": lat, "longitude": lon, "current": "temperature_2m,relative_humidity_2m,wind_speed_10m", "timezone": "auto",
    })
    historico = pedir_json("https://archive-api.open-meteo.com/v1/archive", params={
        "latitude": lat, "longitude": lon, "start_date": f"{anio}-01-01", "end_date": f"{anio}-12-31",
        "daily": "temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum", "timezone": "auto",
    })["daily"]

    def limpio(clave):
        return [v for v in historico[clave] if v is not None]

    actual = ahora["current"]
    return {
        "elevacion_m": ahora.get("elevation"),
        "ahora": f"{actual['temperature_2m']} °C, humidity {actual['relative_humidity_2m']}%, wind {actual['wind_speed_10m']} km/h ({actual['time']})",
        "anio": anio,
        "temperatura_media_C": round(float(np.mean(limpio("temperature_2m_mean"))), 1),
        "maxima_C": max(limpio("temperature_2m_max")), "minima_C": min(limpio("temperature_2m_min")),
        "lluvia_total_mm": round(float(np.sum(limpio("precipitation_sum")))),
    }


def _distancia_km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def sismos_cercanos(lat, lon, radio_km=100, magnitud=4.0, limite=200) -> list:
    datos = pedir_json("https://earthquake.usgs.gov/fdsnws/event/1/query", params={
        "format": "geojson", "latitude": lat, "longitude": lon, "maxradiuskm": radio_km,
        "starttime": "1970-01-01", "minmagnitude": magnitud, "limit": limite, "orderby": "magnitude",
    })
    salida = []
    for f in datos["features"]:
        x, y, profundidad = f["geometry"]["coordinates"]
        salida.append({
            "magnitud": f["properties"]["mag"], "lugar": f["properties"]["place"],
            "fecha": dt.datetime.fromtimestamp(f["properties"]["time"] / 1000, UTC).date().isoformat(),
            "profundidad_km": profundidad, "lat": y, "lon": x, "distancia_km": round(_distancia_km(lat, lon, y, x), 1),
        })
    return salida


def volcanes_cercanos(lat, lon, radio_km=200) -> list:
    dlat = radio_km / 111.32
    dlon = dlat / max(math.cos(math.radians(lat)), 0.1)
    datos = pedir_json("https://webservices.volcano.si.edu/geoserver/GVP-VOTW/ows", params={
        "service": "WFS", "version": "1.0.0", "request": "GetFeature", "outputFormat": "application/json",
        "typeName": "GVP-VOTW:Smithsonian_VOTW_Holocene_Volcanoes",
        "cql_filter": f"BBOX(GeoLocation,{lon - dlon},{lat - dlat},{lon + dlon},{lat + dlat})",
    })
    salida = []
    for f in datos["features"]:
        x, y = f["geometry"]["coordinates"][:2]
        distancia = _distancia_km(lat, lon, y, x)
        if distancia <= radio_km:
            salida.append({
                "nombre": f["properties"]["Volcano_Name"], "tipo": f["properties"].get("Primary_Volcano_Type"),
                "ultima_erupcion": f["properties"].get("Last_Eruption_Year"), "lat": y, "lon": x,
                "distancia_km": round(distancia, 1),
            })
    return sorted(salida, key=lambda v: v["distancia_km"])


def yacimientos_cercanos(lat, lon, radio_km=50) -> list:
    """Sitios minerales registrados en USGS MRDS (la base dejo de actualizarse en 2011)."""
    dlat = radio_km / 111.32
    dlon = dlat / max(math.cos(math.radians(lat)), 0.1)
    xml = pedir("https://mrdata.usgs.gov/services/wfs/mrds", params={
        "service": "WFS", "version": "1.1.0", "request": "GetFeature", "typename": "mrds", "maxFeatures": 2000,
        "bbox": f"{lat - dlat},{lon - dlon},{lat + dlat},{lon + dlon},urn:ogc:def:crs:EPSG::4326",
    }, timeout=90).content
    ns = {"ms": "http://mapserver.gis.umn.edu/mapserver", "gml": "http://www.opengis.net/gml"}
    salida = []
    for sitio in ET.fromstring(xml).iterfind(".//ms:mrds", ns):
        posicion = sitio.find(".//ms:geometry//gml:pos", ns)
        if posicion is None:
            continue
        y, x = (float(v) for v in posicion.text.split())
        distancia = _distancia_km(lat, lon, y, x)
        if distancia <= radio_km:
            salida.append({
                "nombre": sitio.findtext("ms:site_name", "", ns), "estado": sitio.findtext("ms:dev_stat", "", ns),
                "elementos": " ".join((sitio.findtext("ms:code_list", "", ns) or "").split()),
                "lat": y, "lon": x, "distancia_km": round(distancia, 1),
            })
    return sorted(salida, key=lambda s: s["distancia_km"])


def drones_disponibles(lat, lon) -> list:
    """Vuelos de dron abiertos (OpenAerialMap) que cubren el punto, del mas detallado al menos."""
    datos = pedir_json("https://api.openaerialmap.org/meta", params={
        "bbox": f"{lon - 1e-4},{lat - 1e-4},{lon + 1e-4},{lat + 1e-4}", "limit": 20, "order_by": "gsd", "sort": "asc",
    })
    salida = []
    for r in datos.get("results", []):
        oeste, sur, este, norte = r["bbox"]
        if oeste <= lon <= este and sur <= lat <= norte:
            salida.append({
                "resolucion_cm": round(float(r["gsd"]) * 100, 1), "fecha": str(r.get("acquisition_start", ""))[:10],
                "bbox": r["bbox"], "tms": r["properties"].get("tms"),
            })
    return sorted(salida, key=lambda d: d["resolucion_cm"])


# --------------------------------------------------------------------------- rasters
def _forma(region: dict, resolucion_m: float, maximo: int = 1200) -> tuple:
    ancho = max(64, min(maximo, round(region["width_km"] * 1000 / resolucion_m)))
    alto = max(64, min(maximo, round(region["height_km"] * 1000 / resolucion_m)))
    return int(alto), int(ancho)


def _transform(region: dict, forma: tuple):
    return from_bounds(region["west"], region["south"], region["east"], region["north"], forma[1], forma[0])


def _leer_remoto(href: str, region: dict, forma: tuple, resampling=Resampling.bilinear, nodata=None) -> np.ndarray:
    """Lee de un COG remoto solo la region pedida, sobre una rejilla lat/lon."""
    destino = np.full(forma, np.nan, dtype="float32")
    with rasterio.Env(**GDAL_REMOTO), rasterio.open(href) as fuente:
        reproject(rasterio.band(fuente, 1), destino, src_nodata=fuente.nodata if nodata is None else nodata,
                  dst_transform=_transform(region, forma), dst_crs="EPSG:4326", dst_nodata=np.nan,
                  resampling=resampling)
    return destino


def _rellenar(destino: np.ndarray, nuevo: np.ndarray) -> np.ndarray:
    huecos = ~np.isfinite(destino)
    destino[huecos] = nuevo[huecos]
    return destino


def _bbox(region: dict) -> list:
    return [region["west"], region["south"], region["east"], region["north"]]


def temperatura_superficie(region: dict, log=None) -> tuple[np.ndarray, str]:
    """Temperatura del suelo en °C de la toma Landsat reciente mas despejada de nubes."""
    features = buscar_stac({
        "collections": ["landsat-c2-l2"], "bbox": _bbox(region),
        "datetime": f"{dt.datetime.now(UTC) - dt.timedelta(days=365):%Y-%m-%dT%H:%M:%SZ}/..",
        "query": {"platform": {"in": ["landsat-8", "landsat-9"]}, "eo:cloud_cover": {"lt": 40}},
        "sortby": [{"field": "datetime", "direction": "desc"}], "limit": 40,
    }, url=PC_STAC)
    if not features:
        raise RuntimeError('There are no clear Landsat scenes from the last year.')
    token = pedir_json(PC_TOKEN)["token"]
    forma = _forma(region, 30)
    por_dia: dict = {}
    for f in features:
        por_dia.setdefault((f["properties"]["datetime"][:10], f["properties"]["platform"]), []).append(f)
    mejor = None
    for (dia, satelite), escenas in list(por_dia.items())[:6]:
        total = np.full(forma, np.nan, dtype="float32")
        for escena in escenas:
            firmar = lambda a: f"{escena['assets'][a]['href']}?{token}"
            dn = _leer_remoto(firmar("lwir11"), region, forma, nodata=0)
            qa = _leer_remoto(firmar("qa_pixel"), region, forma, Resampling.nearest, nodata=1)
            nublado = (np.nan_to_num(qa).astype("uint16") & 0b11110) != 0
            # Las orillas de las nubes dan temperaturas falsamente frias: ampliar la mascara ~150 m.
            dn[binary_dilation(nublado, iterations=5)] = np.nan
            _rellenar(total, dn * 0.00341802 + 149.0 - 273.15)
        despejado = float(np.isfinite(total).mean())
        if mejor is None or despejado > mejor[0]:
            mejor = (despejado, total, f"{satelite.title()} from {dia}")
        if despejado >= 0.9:
            break
    despejado, total, etiqueta = mejor
    if despejado == 0:
        raise RuntimeError('The recent scenes are covered by clouds in this region.')
    return total, f"{etiqueta}, {despejado:.0%} cloud-free"


def cobertura_terreno(region: dict) -> np.ndarray:
    forma = _forma(region, 10, 1600)
    total = np.full(forma, np.nan, dtype="float32")
    lat0, lat1 = math.floor(region["south"] / 3) * 3, math.floor(region["north"] / 3) * 3
    lon0, lon1 = math.floor(region["west"] / 3) * 3, math.floor(region["east"] / 3) * 3
    errores = []
    for lat in range(lat0, lat1 + 1, 3):
        for lon in range(lon0, lon1 + 1, 3):
            tesela = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
            href = f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tesela}_Map.tif"
            try:
                _rellenar(total, _leer_remoto(href, region, forma, Resampling.nearest, nodata=0))
            except rasterio.errors.RasterioIOError as exc:
                errores.append(str(exc))  # las teselas de puro mar no existen
    if not np.isfinite(total).any():
        raise RuntimeError('WorldCover has no data here. ' + " ".join(errores[:1]))
    return total


def indice_espectral(clave: str, region: dict) -> tuple[np.ndarray, str]:
    _nombre, banda_a, banda_b, forma_indice, _paleta, sin_vegetacion = INDICES[clave]
    features = buscar_stac({
        "collections": ["sentinel-2-l2a"], "bbox": _bbox(region),
        "datetime": f"{dt.datetime.now(UTC) - dt.timedelta(days=365):%Y-%m-%dT%H:%M:%SZ}/..",
        "query": {"eo:cloud_cover": {"lt": 10}},
        "sortby": [{"field": "properties.datetime", "direction": "desc"}], "limit": 30,
    })
    if not features:
        raise RuntimeError('There are no clear Sentinel-2 scenes from the last year.')
    forma = _forma(region, 10 if banda_a in ("nir", "red", "green") and banda_b in ("nir", "red", "green", "blue") else 20)
    dia = features[0]["properties"]["datetime"][:10]
    escenas = [f for f in features if f["properties"]["datetime"][:10] == dia]
    bandas = {banda_a, banda_b} | ({"nir", "red"} if sin_vegetacion else set()) | {"scl"}
    datos = {b: np.full(forma, np.nan, dtype="float32") for b in bandas}
    for escena in escenas:
        # Earth Search ya resta el desplazamiento radiometrico cuando marca boa_offset_applied.
        aplicado = escena["properties"].get("earthsearch:boa_offset_applied")

        def leer(banda):
            activo = escena["assets"][banda]
            arreglo = _leer_remoto(activo["href"], region, forma, Resampling.nearest if banda == "scl" else Resampling.bilinear, nodata=0)
            if banda != "scl" and not aplicado:
                info = (activo.get("raster:bands") or [{}])[0]
                arreglo = arreglo + info.get("offset", 0) / info.get("scale", 1)
            return banda, arreglo

        with cf.ThreadPoolExecutor(max_workers=4) as ejecutor:
            for banda, arreglo in ejecutor.map(leer, bandas):
                _rellenar(datos[banda], arreglo)
    a, b = datos[banda_a], datos[banda_b]
    with np.errstate(divide="ignore", invalid="ignore"):
        valores = (a - b) / (a + b) if forma_indice == "normalizado" else a / b
        valores[~np.isfinite(valores) | (a <= 0) | (b <= 0)] = np.nan
        valores[np.isin(datos["scl"], (1, 3, 8, 9, 10, 11))] = np.nan  # defectos, nubes, sombras, nieve
        if sin_vegetacion:
            ndvi = (datos["nir"] - datos["red"]) / (datos["nir"] + datos["red"])
            valores[(ndvi > 0.4) | (datos["scl"] == 6)] = np.nan
    if not np.isfinite(valores).any():
        raise RuntimeError('No usable pixels (all vegetation, water or clouds).')
    return valores, f"Sentinel-2 from {dia}"


# --------------------------------------------------------------------------- mapas
def _guardar_tif(ruta: Path, datos: np.ndarray, region: dict) -> None:
    with rasterio.open(ruta, "w", driver="GTiff", height=datos.shape[0], width=datos.shape[1], count=1,
                       dtype="float32", crs="EPSG:4326", transform=_transform(region, datos.shape),
                       nodata=np.nan, compress="deflate") as destino:
        destino.write(datos.astype("float32"), 1)


def _decorar(figura, eje, region, puntos, titulo, pie, salida: Path, presentacion):
    p = {**PRESENTACION_DEFAULT, **(presentacion or {})}
    eje.set_xlim(region["west"], region["east"])
    eje.set_ylim(region["south"], region["north"])
    eje.set_aspect(1 / math.cos(math.radians(region["center_lat"])))
    if p["modo_solo_imagen"]:
        for extra in list(figura.axes):
            if extra is not eje:
                figura.delaxes(extra)
        eje.set_axis_off()
        if eje.get_legend():
            eje.get_legend().remove()
    else:
        if p["mostrar_puntos"]:
            poner_puntos(eje, puntos)
        if p["mostrar_escala_norte"]:
            add_scalebar(eje, region)
            add_north_arrow(eje, region)
        if p["mostrar_grid"]:
            add_grid(eje, region)
        if p["mostrar_titulo"]:
            eje.set_title(titulo, fontsize=11)
            eje.set_xlabel('Longitude (°)')
            eje.set_ylabel('Latitude (°)')
        if p["mostrar_atribucion"]:
            figura.text(0.5, 0.005, f"{pie}  |  GeoMapLab {GML_VERSION}", ha="center", va="bottom", fontsize=7, color="#555", wrap=True)
    figura.savefig(salida, dpi=220, bbox_inches="tight", pad_inches=0 if p["modo_solo_imagen"] else 0.15)
    plt.close(figura)


def _extent(region):
    return [region["west"], region["east"], region["south"], region["north"]]


def _fondo_geologico(region: dict):
    xmin, ymin = lonlat_a_mercator(region["west"], region["south"])
    xmax, ymax = lonlat_a_mercator(region["east"], region["north"])
    ancho = 1400
    alto = max(64, round(ancho * (ymax - ymin) / (xmax - xmin)))
    imagen = mosaico_xyz(MACROSTRAT_TESELAS, (xmin, ymin, xmax, ymax), ancho, alto, zoom_max=13)
    if imagen is None:
        raise RuntimeError('Macrostrat returned no tiles for this region.')
    return imagen, (xmin, ymin, xmax, ymax)


_FUENTES_DE = {"geologia": ["macrostrat"], "recursos": ["mrds", "gvp", "comcat", "macrostrat"], "cobertura": ["worldcover"],
               "wrb": ["soilgrids"], "suelo": ["soilgrids"], "temperatura": ["landsat"], "indice": ["sentinel2"]}
_RESOLUCION_DE = {"cobertura": "10 m", "wrb": "250 m", "suelo": "250 m", "temperatura": "100 m", "indice": "10-20 m"}


def generar_capa(nombre: str, region: dict, puntos: list, carpeta: Path, base: str, presentacion=None, log=None) -> list[str]:
    """Genera una capa de CAPAS; devuelve las rutas creadas."""
    tipo, *clave = CAPAS[nombre]
    carpeta.mkdir(parents=True, exist_ok=True)
    slug = base + "__" + "_".join([tipo, *clave])
    png, tif = carpeta / f"{slug}.png", carpeta / f"{slug}.tif"
    figura, eje = plt.subplots(figsize=(11, 9))
    salidas = [str(png)]
    try:
        if tipo == "geologia":
            imagen, limites = _fondo_geologico(region)
            eje.imshow(imagen, extent=_extent(region))
            with rasterio.open(tif, "w", driver="GTiff", height=imagen.height, width=imagen.width, count=4,
                               dtype="uint8", crs="EPSG:3857", compress="deflate",
                               transform=from_bounds(*limites, imagen.width, imagen.height)) as destino:
                destino.write(np.moveaxis(np.asarray(imagen), 2, 0))
            salidas.append(str(tif))
            unidades = {}
            for fy in (0.17, 0.5, 0.83):
                for fx in (0.17, 0.5, 0.83):
                    hallado = geologia_en_punto(region["south"] + (region["north"] - region["south"]) * fy,
                                                region["west"] + (region["east"] - region["west"]) * fx)
                    if hallado:
                        mas_local = hallado[0]
                        unidades[mas_local["color"]] = f"{mas_local['litologia'] or mas_local['nombre']} ({mas_local['edad']})"[:60]
            if unidades:
                eje.legend(handles=[Patch(color=c or "#999", label=t) for c, t in unidades.items()],
                           fontsize=7, loc="upper left", bbox_to_anchor=(1.01, 1))
            _decorar(figura, eje, region, puntos, nombre, 'Source: Macrostrat (CC-BY 4.0)', png, presentacion)
        elif tipo == "recursos":
            lat, lon = region["center_lat"], region["center_lon"]
            radio = math.hypot(region["width_km"], region["height_km"]) / 2
            grupos = [
                ('Deposit/mine (MRDS)', yacimientos_cercanos(lat, lon, radio), "s", "#ffd400"),
                ('Volcano (GVP)', volcanes_cercanos(lat, lon, radio), "^", "#d40000"),
                ('Earthquake M≥4 (USGS)', sismos_cercanos(lat, lon, radio), "o", "#1f4ed8"),
            ]
            try:
                eje.imshow(_fondo_geologico(region)[0], extent=_extent(region), alpha=0.55)
            except Exception as exc:
                if log:
                    log(f"No geological background: {exc}")
            objetos = []
            for etiqueta, elementos, marca, color in grupos:
                dentro = [e for e in elementos if region["west"] <= e["lon"] <= region["east"] and region["south"] <= e["lat"] <= region["north"]]
                eje.scatter([e["lon"] for e in dentro], [e["lat"] for e in dentro], marker=marca, c=color,
                            edgecolors="black", s=48, zorder=8, label=f"{etiqueta}: {len(dentro)}")
                for e in dentro:
                    objetos.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [e["lon"], e["lat"]]},
                                    "properties": {"clase": etiqueta, **{k: v for k, v in e.items() if k not in ("lat", "lon")}}})
            eje.legend(fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1))
            geojson = carpeta / f"{slug}.geojson"
            geojson.write_text(json.dumps({"type": "FeatureCollection", "features": objetos}, ensure_ascii=False, indent=1), encoding="utf-8")
            salidas.append(str(geojson))
            _decorar(figura, eje, region, puntos, nombre, 'Sources: USGS MRDS (not updated since 2011), Smithsonian GVP, USGS ComCat', png, presentacion)
        elif tipo == "cobertura":
            datos = cobertura_terreno(region)
            codigos = sorted(COBERTURA)
            mapa = ListedColormap([COBERTURA[c][1] for c in codigos])
            norma = BoundaryNorm([c - 1 for c in codigos] + [codigos[-1] + 1], mapa.N)
            eje.imshow(datos, extent=_extent(region), cmap=mapa, norm=norma, interpolation="nearest")
            presentes = [c for c in codigos if (datos == c).any()]
            eje.legend(handles=[Patch(color=COBERTURA[c][1], label=COBERTURA[c][0]) for c in presentes],
                       fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1))
            _guardar_tif(tif, datos, region)
            salidas.append(str(tif))
            _decorar(figura, eje, region, puntos, nombre, 'Source: ESA WorldCover 2021, 10 m (CC-BY 4.0)', png, presentacion)
        elif tipo == "wrb":
            datos = _soilgrids("wrb", "MostProbable", region, _forma(region, 250))
            datos[(datos < 0) | (datos >= len(GRUPOS_WRB))] = np.nan
            presentes = [int(v) for v in np.unique(datos[np.isfinite(datos)])]
            if not presentes:
                raise RuntimeError('SoilGrids has no data in this region.')
            paleta = plt.get_cmap("tab20")
            colores = [paleta(i % 20) for i in range(len(presentes))]
            indices = np.full(datos.shape, np.nan)
            for i, codigo in enumerate(presentes):
                indices[datos == codigo] = i
            eje.imshow(indices, extent=_extent(region), cmap=ListedColormap(colores), vmin=-0.5, vmax=len(presentes) - 0.5, interpolation="nearest")
            eje.legend(handles=[Patch(color=colores[i], label=GRUPOS_WRB[c]) for i, c in enumerate(presentes)],
                       fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1))
            _guardar_tif(tif, datos, region)
            salidas.append(str(tif))
            _decorar(figura, eje, region, puntos, nombre, 'Source: ISRIC SoilGrids 2.0, 250 m (statistical model, CC-BY 4.0)', png, presentacion)
        else:
            if tipo == "suelo":
                _n, divisor, unidad, paleta = SUELOS[clave[0]]
                datos = _soilgrids(clave[0], f"{clave[0]}_0-5cm_mean", region, _forma(region, 250)) / divisor
                datos[datos <= 0] = np.nan
                pie = 'Source: ISRIC SoilGrids 2.0, 250 m (statistical model, CC-BY 4.0)'
                remuestreo = "nearest"
            elif tipo == "temperatura":
                datos, detalle = temperatura_superficie(region, log)
                unidad, paleta, remuestreo = "°C", "inferno", "antialiased"
                pie = f"Source: USGS Landsat Collection 2 ({detalle}); thermal resolution 100 m"
            else:
                datos, detalle = indice_espectral(clave[0], region)
                unidad, paleta, remuestreo = "indice", INDICES[clave[0]][4], "antialiased"
                pie = f"Source: Copernicus {detalle}" + (f". {AVISO_INDICES}" if INDICES[clave[0]][5] else "")
            if not np.isfinite(datos).any():
                raise RuntimeError('No data in this region.')
            bajo, alto = np.nanpercentile(datos, [2, 98])
            imagen = eje.imshow(datos, extent=_extent(region), cmap=paleta, vmin=bajo, vmax=alto if alto > bajo else bajo + 1, interpolation=remuestreo)
            figura.colorbar(imagen, ax=eje, shrink=0.84, pad=0.02).set_label(unidad)
            _guardar_tif(tif, datos, region)
            salidas.append(str(tif))
            _decorar(figura, eje, region, puntos, nombre, pie, png, presentacion)
    finally:
        plt.close(figura)
    registrar(salidas, nombre, _FUENTES_DE[tipo], region, resolucion=_RESOLUCION_DE.get(tipo))
    return salidas


# --------------------------------------------------------------------------- informe
def informe_punto(nombre: str, lat: float, lon: float, carpeta: Path, base: str, log=None) -> tuple[str, str]:
    """Consulta todas las fuentes sobre un punto y escribe .txt y .json."""
    import incertidumbre  # importa este modulo, por eso se carga aqui

    consultas = {
        'Climate and elevation': lambda: clima_en_punto(lat, lon),
        'Geology': lambda: geologia_en_punto(lat, lon),
        'Soil (0-5 cm, 250 m model)': lambda: suelo_en_punto(lat, lon),
        'Deposits and mines within 50 km': lambda: yacimientos_cercanos(lat, lon),
        'Volcanoes within 200 km': lambda: volcanes_cercanos(lat, lon),
        'Earthquakes M>=4 within 100 km since 1970': lambda: sismos_cercanos(lat, lon),
        'Current Esri image': lambda: esri_en_punto(lat, lon),
        'Open drone flights over the point': lambda: drones_disponibles(lat, lon),
        'Uncertainty': lambda: incertidumbre.evaluar(lat, lon),
    }

    def correr(par):
        titulo, funcion = par
        try:
            resultado = funcion()
        except Exception as exc:
            resultado = {"no_disponible": str(exc)[:200]}
        if log:
            log(f"  {titulo}: ready.")
        return titulo, resultado

    with cf.ThreadPoolExecutor(max_workers=4) as ejecutor:
        datos = dict(ejecutor.map(correr, consultas.items()))

    lineas = ["═" * 72, f"  GeoMapLab {GML_VERSION} — {nombre}", f"  {lat:.6f}, {lon:.6f}",
              f"  Retrieved: {dt.datetime.now():%Y-%m-%d %H:%M}", "═" * 72]
    for titulo, resultado in datos.items():
        lineas += ["", titulo.upper()]
        if not resultado:
            lineas.append('  No records.')
        elif isinstance(resultado, dict):
            lineas += [f"  {k}: {v}" for k, v in resultado.items()]
        else:
            for elemento in resultado[:12]:
                lineas.append("  - " + "; ".join(f"{k}: {v}" for k, v in elemento.items() if k not in ("color", "lat", "lon", "tms", "bbox")))
            if len(resultado) > 12:
                lineas.append(f"  ... and {len(resultado) - 12} more (full list in the .json)")
    lineas += ["", 'Mineral sites are point records, not concentrations. Check in the field.', "═" * 72]
    carpeta.mkdir(parents=True, exist_ok=True)
    texto = "\n".join(lineas)
    ruta = carpeta / f"{base}__geoscience_report.txt"
    ruta.write_text(texto, encoding="utf-8")
    ruta.with_suffix(".json").write_text(
        json.dumps({"nombre": nombre, "lat": lat, "lon": lon, "datos": datos}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    registrar([ruta, ruta.with_suffix(".json")], f"Report of the point {nombre}",
              ["openmeteo", "macrostrat", "soilgrids", "mrds", "gvp", "comcat", "esri", "cop30"],
              {"center_lat": lat, "center_lon": lon})
    return str(ruta), texto
