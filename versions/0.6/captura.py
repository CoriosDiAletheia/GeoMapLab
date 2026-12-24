"""Fecha de TOMA de las imagenes (no la fecha en que se genera el archivo)."""
from __future__ import annotations
import concurrent.futures as cf
import datetime as dt
import math

from web import pedir_json

SIN_FECHA = 'not published by the source'
_ESRI_IDENTIFY = "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/identify"
_NAIP_QUERY = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPPlus/ImageServer/query"


def zoom_esri(metros_por_pixel: float, latitud: float) -> int:
    """Nivel de teselas equivalente a una resolucion sobre el terreno."""
    mpp_mercator = max(metros_por_pixel / math.cos(math.radians(latitud)), 1e-3)
    return max(0, min(18, round(math.log2(156543.03392 / mpp_mercator))))


def esri_en_punto(lat: float, lon: float, zoom: int = 18) -> dict | None:
    """Metadatos de la imagen de Esri World Imagery que se ve en ese punto y nivel."""
    datos = pedir_json(_ESRI_IDENTIFY, params={
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "sr": 4326,
        "layers": "all", "tolerance": 1, "mapExtent": f"{lon - .01},{lat - .01},{lon + .01},{lat + .01}",
        "imageDisplay": "600,600,96", "returnGeometry": "false", "f": "json",
    }, timeout=40)
    candidatos = []
    for resultado in datos.get("results", []):
        atributos = resultado.get("attributes", {})
        fecha = str(atributos.get("DATE (YYYYMMDD)", ""))
        try:
            minimo, maximo = int(atributos["MinMapLevel"]), int(atributos["MaxMapLevel"])
            orden = int(atributos["DrawOrder"])
        except (KeyError, ValueError):
            continue
        if len(fecha) == 8 and fecha.isdigit() and minimo <= zoom <= maximo and "RESOLUTION (M)" in atributos:
            candidatos.append((orden, {
                "fecha": f"{fecha[:4]}-{fecha[4:6]}-{fecha[6:]}",
                "resolucion_nativa_m": float(atributos["RESOLUTION (M)"]),
                "precision_m": atributos.get("ACCURACY (M)"),
                "proveedor": atributos.get("SOURCE"),
            }))
    return max(candidatos, key=lambda c: c[0])[1] if candidatos else None


def naip_en_punto(lat: float, lon: float) -> dict | None:
    datos = pedir_json(_NAIP_QUERY, params={
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326, "where": "Category=1",
        "outFields": "acquisition_date,resolution_value,vendor", "returnGeometry": "false", "f": "json",
    }, timeout=60)
    filas = [f["attributes"] for f in datos.get("features", []) if f["attributes"].get("acquisition_date")]
    if not filas:
        return None
    fila = max(filas, key=lambda f: f["acquisition_date"])
    fecha = dt.datetime.fromtimestamp(fila["acquisition_date"] / 1000, dt.timezone.utc).date().isoformat()
    return {"fecha": fecha, "resolucion_nativa_m": fila.get("resolution_value"), "proveedor": fila.get("vendor")}


def puntos_de_muestreo(region: dict, n: int = 3) -> list[tuple[float, float]]:
    fracciones = [(i + 0.5) / n for i in range(n)]
    return [
        (region["south"] + (region["north"] - region["south"]) * fy,
         region["west"] + (region["east"] - region["west"]) * fx)
        for fy in fracciones for fx in fracciones
    ]


def resumen_fechas(fechas) -> str:
    unicas = sorted(set(fechas))
    if not unicas:
        return SIN_FECHA
    return unicas[0] if len(unicas) == 1 else f"{unicas[0]} to {unicas[-1]}"


def fechas_de_toma(region: dict, fuentes_usadas, metros_por_pixel: float, fechas_de_teselas: dict | None = None) -> dict:
    """Por cada fuente usada: fechas, resolucion nativa y proveedor de las tomas.

    `fechas_de_teselas` trae las fechas que la propia descarga ya conoce (Sentinel-2, drones).
    Esri y NAIP se consultan en una rejilla de 3x3 puntos dentro de la region.
    """
    fechas_de_teselas = fechas_de_teselas or {}
    resultado = {}
    for fuente in fuentes_usadas:
        muestras, error = [], None
        consulta = None
        if fuente.startswith("Esri"):
            zoom = zoom_esri(metros_por_pixel, region["center_lat"])
            consulta = lambda p, z=zoom: esri_en_punto(p[0], p[1], z)
        elif fuente.startswith("USGS NAIP"):
            consulta = lambda p: naip_en_punto(*p)
        if consulta:
            try:
                with cf.ThreadPoolExecutor(max_workers=5) as ejecutor:
                    muestras = [m for m in ejecutor.map(consulta, puntos_de_muestreo(region)) if m]
            except Exception as exc:
                error = str(exc)
        fechas = [m["fecha"] for m in muestras] + sorted(fechas_de_teselas.get(fuente, []))
        entrada = {"fecha_toma": resumen_fechas(fechas), "fechas": sorted(set(fechas))}
        resoluciones = [m["resolucion_nativa_m"] for m in muestras if m.get("resolucion_nativa_m")]
        if resoluciones:
            entrada["resolucion_nativa_m"] = [min(resoluciones), max(resoluciones)]
        proveedores = sorted({m["proveedor"] for m in muestras if m.get("proveedor")})
        if proveedores:
            entrada["proveedor"] = proveedores
        if error:
            entrada["fecha_toma"] = 'could not be checked'
            entrada["error"] = error
        resultado[fuente] = entrada
    return resultado
