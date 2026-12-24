"""Incertidumbre: cuanto se puede confiar en cada dato de un punto."""
from __future__ import annotations
import concurrent.futures as cf
import math

import numpy as np

import relieve
from captura import esri_en_punto
from geociencias import SUELOS, _soilgrids
from utils import region_from_center

SIGMA_DEM_RELATIVO_M = 2.0  # ruido celda a celda supuesto para GLO-30 (absoluto: LE90 < 4 m)


def sigma_pendiente(pendiente_grados: float, celda_m: float, sigma_z: float = SIGMA_DEM_RELATIVO_M) -> float:
    """Error tipico (grados) de la pendiente de Horn por el ruido vertical del DEM."""
    g = math.tan(math.radians(pendiente_grados))
    sigma_g = sigma_z * math.sqrt(12) / (8 * celda_m)
    return math.degrees(sigma_g / (1 + g * g))


def _ficha(dato, valor, margen, confianza, base) -> dict:
    return {"dato": dato, "valor": valor, "margen": margen, "confianza": confianza, "base": base}


def _topografia(lat, lon) -> list:
    region = region_from_center(lat, lon, 1.0, 1.0)
    z = relieve.dem_abierto(region)
    dx, dy = relieve.tamano_celda(region, z.shape)
    pendiente, _ = relieve.pendiente_horn(z, dx, dy)
    celda = relieve.a_celda(region, z.shape, lat, lon)
    altura, grados = float(z[celda]), float(pendiente[celda])
    abrupto = grados > 30
    return [
        _ficha('Elevation', f"{altura:.0f} m", "± 4 m (90 %)" if not abrupto else '± 4 m or more', "medium" if abrupto else "high",
               'Copernicus GLO-30 specification; worse on steep slopes and in dense forest (it measures the canopy).'),
        _ficha('Slope', f"{grados:.1f}°", f"± {sigma_pendiente(grados, (dx + dy) / 2):.1f}°", "medium",
               'Propagation of ~2 m of vertical noise with 30 m cells; it does not see features smaller than 60 m.'),
    ]


def _suelo(lat, lon, propiedad) -> dict:
    nombre, divisor, unidad, _ = SUELOS[propiedad]
    region = region_from_center(lat, lon, 0.6, 0.6)

    def leer(capa):
        v = float(_soilgrids(propiedad, f"{propiedad}_0-5cm_{capa}", region, (3, 3))[1, 1])
        return v / divisor if math.isfinite(v) and v > 0 else None

    media, bajo, alto = leer("mean"), leer("Q0.05"), leer("Q0.95")
    etiqueta = f"Soil: {nombre}"
    if None in (media, bajo, alto):
        return _ficha(etiqueta, 'no data', "-", 'no data', 'SoilGrids does not cover this pixel (rock, water or city).')
    relativo = (alto - bajo) / max(abs(media), 1e-9)
    confianza = "high" if relativo < 0.25 else "medium" if relativo < 0.8 else "low"
    return _ficha(etiqueta, f"{media:g} {unidad}", f"{bajo:g} a {alto:g} (90 %)", confianza,
                  'Interval published by SoilGrids 2.0 (5th and 95th percentiles), 250 m model.')


def _imagen(lat, lon) -> dict:
    info = esri_en_punto(lat, lon) or {}
    try:
        precision = float(info.get("precision_m"))
    except (TypeError, ValueError):
        precision = None
    return _ficha('Position in the imagery (Esri)', f"captured {info.get('fecha', 'no date')}",
                  f"± {precision:g} m" if precision else 'not published', "high" if precision and precision <= 5 else "medium",
                  f"Metadata of the point; native resolution {info.get('resolucion_nativa_m', '?')} m.")


def evaluar(lat: float, lon: float) -> list[dict]:
    tareas = [lambda: _topografia(lat, lon), lambda: _imagen(lat, lon),
              *[lambda p=p: _suelo(lat, lon, p) for p in ("clay", "sand", "phh2o")]]

    def correr(tarea):
        try:
            return tarea()
        except Exception as exc:
            return _ficha('Request failed', "-", "-", 'no data', str(exc)[:120])

    with cf.ThreadPoolExecutor(max_workers=4) as ejecutor:
        fichas = []
        for resultado in ejecutor.map(correr, tareas):
            fichas += resultado if isinstance(resultado, list) else [resultado]
    fichas += [
        _ficha('Geology', 'mapped unit', 'contacts ± hundreds of m', "low", 'Regional mapping (Macrostrat).'),
        _ficha('Climate', 'model at the point', 'temperature ~1-2 °C', "medium", 'Reanalysis/model (Open-Meteo), not a station.'),
        _ficha('Deposits', 'point record', 'approximate position', "low", 'USGS MRDS, not updated since 2011.'),
    ]
    return fichas
