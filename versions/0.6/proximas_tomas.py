"""Cuando volvera a fotografiar un satelite publico unas coordenadas.

Sentinel y Landsat repiten la misma orbita en un ciclo fijo. Se buscan las tomas
recientes del punto en el catalogo publico y se proyecta cada orbita hacia adelante.
Es una prediccion: la mision puede omitir una toma o maniobrar el satelite.
"""
from __future__ import annotations
import datetime as dt
import re

from web import buscar_stac, pedir_json

UTC = dt.timezone.utc
CONSTELACIONES = [
    {"coleccion": "sentinel-2-l2a", "ciclo": 10, "tipo": "optico",
     "resolucion": '10 m visible/NIR, 20 m shortwave infrared'},
    {"coleccion": "landsat-c2-l2", "ciclo": 16, "tipo": 'optical + thermal',
     "resolucion": '30 m color, 15 m panchromatic, 100 m thermal'},
    {"coleccion": "sentinel-1-grd", "ciclo": 12, "tipo": 'radar (sees through clouds)',
     "resolucion": '10 m pixel (real detail ~20 m)'},
]
NOTAS = [
    'MODIS (250 m) and VIIRS (375 m) pass daily over almost the whole planet.',
    'Commercial satellites (Vantor/Maxar, Airbus, Planet: 30-50 cm) capture on request and do not publish their schedule, so they cannot be predicted with public data.',
]


def _leer_fecha(texto: str) -> dt.datetime:
    return dt.datetime.fromisoformat(texto.replace("Z", "+00:00"))


def _orbita(propiedades: dict) -> str:
    if propiedades.get("landsat:wrs_path"):
        return f"path {int(propiedades['landsat:wrs_path'])}"
    if propiedades.get("sat:relative_orbit") is not None:
        return f"orbit {propiedades['sat:relative_orbit']}"
    hallado = re.search(r"_R(\d{3})_", propiedades.get("s2:product_uri", ""))
    return f"orbit {int(hallado.group(1))}" if hallado else 'unknown orbit'


def tomas_recientes(lat: float, lon: float, coleccion: str, desde: dt.datetime, hasta: dt.datetime) -> dict:
    """{(satelite, orbita): [fechas de toma, una por dia, de la mas nueva a la mas vieja]}"""
    features = buscar_stac({
        "collections": [coleccion], "intersects": {"type": "Point", "coordinates": [lon, lat]},
        "datetime": f"{desde:%Y-%m-%dT%H:%M:%SZ}/{hasta:%Y-%m-%dT%H:%M:%SZ}", "limit": 200,
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
    })
    grupos: dict = {}
    for feature in features:
        propiedades = feature["properties"]
        fecha = _leer_fecha(propiedades["datetime"])
        dias = grupos.setdefault((propiedades.get("platform", "?"), _orbita(propiedades)), {})
        dias.setdefault(fecha.date(), fecha)
    return {clave: sorted(dias.values(), reverse=True) for clave, dias in grupos.items()}


def proyectar(fechas: list, ciclo: int, ahora: dt.datetime, hasta: dt.datetime) -> tuple[list, str]:
    """Fechas futuras de una orbita y la confianza segun cuantas veces se ha repetido."""
    ultima = fechas[0]
    if (ahora - ultima).days > 3 * ciclo:
        return [], ""
    coinciden = 0
    for fecha in fechas:
        vueltas = (ultima - fecha).total_seconds() / 86400 / ciclo
        coinciden += abs(vueltas - round(vueltas)) * ciclo < 0.05
    confianza = "high" if coinciden >= 3 else "medium" if coinciden == 2 else "low"
    futuras, siguiente = [], ultima + dt.timedelta(days=ciclo)
    while siguiente <= hasta:
        if siguiente > ahora:
            futuras.append(siguiente)
        siguiente += dt.timedelta(days=ciclo)
    return futuras, confianza


def nubosidad_prevista(lat: float, lon: float) -> dict:
    """{'AAAA-MM-DDTHH': % de nubes} para los proximos 16 dias (Open-Meteo)."""
    datos = pedir_json("https://api.open-meteo.com/v1/forecast", params={
        "latitude": lat, "longitude": lon, "hourly": "cloud_cover", "forecast_days": 16, "timezone": "UTC",
    }, timeout=40)
    horas = datos["hourly"]
    return {t[:13]: v for t, v in zip(horas["time"], horas["cloud_cover"])}


def proximas_tomas(lat: float, lon: float, dias: int = 20, ahora: dt.datetime | None = None) -> tuple[list, list]:
    """(tomas previstas ordenadas por fecha, avisos)."""
    ahora = ahora or dt.datetime.now(UTC)
    hasta = ahora + dt.timedelta(days=dias)
    avisos, previstas = [], []
    try:
        nubes = nubosidad_prevista(lat, lon)
    except Exception as exc:
        nubes = {}
        avisos.append(f"No cloud forecast: {exc}")
    for constelacion in CONSTELACIONES:
        try:
            grupos = tomas_recientes(lat, lon, constelacion["coleccion"], ahora - dt.timedelta(days=90), ahora)
        except Exception as exc:
            avisos.append(f"{constelacion['coleccion']} could not be checked: {exc}")
            continue
        for (satelite, orbita), fechas in grupos.items():
            futuras, confianza = proyectar(fechas, constelacion["ciclo"], ahora, hasta)
            for fecha in futuras:
                previstas.append({
                    "fecha_utc": fecha, "fecha_local": fecha.astimezone(), "satelite": satelite.title(),
                    "orbita": orbita, "tipo": constelacion["tipo"], "resolucion": constelacion["resolucion"],
                    "confianza": confianza, "ultima": fechas[0],
                    "nubes_pct": None if "radar" in constelacion["tipo"] else nubes.get(f"{fecha:%Y-%m-%dT%H}"),
                })
    previstas.sort(key=lambda p: p["fecha_utc"])
    return previstas, avisos
