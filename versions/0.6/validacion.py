"""Validacion: los calculos contra superficies cuya respuesta se conoce de antemano."""
from __future__ import annotations
import datetime as dt
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

import relieve
from analysis import calc_aspecto, calc_curv_perfil, calc_curv_plana, calc_drenaje, calc_pendiente
from constants import GML_VERSION
from dem import reproyectar_utm


def _plano(azimut_bajada: float, pendiente_grados: float, n: int = 61, celda: float = 30.0) -> np.ndarray:
    """Plano que baja hacia `azimut_bajada` (fila 0 = norte)."""
    filas, columnas = np.indices((n, n))
    este, norte = columnas * celda, -filas * celda
    a = np.radians(azimut_bajada)
    return 1000 - np.tan(np.radians(pendiente_grados)) * (este * np.sin(a) + norte * np.cos(a))


def _caso(nombre, obtenido, esperado, tolerancia, unidad="") -> dict:
    return {"prueba": nombre, "obtenido": round(float(obtenido), 6), "esperado": round(float(esperado), 6),
            "tolerancia": tolerancia, "unidad": unidad, "pasa": bool(abs(obtenido - esperado) <= tolerancia)}


def ejecutar() -> list[dict]:
    casos, transform = [], from_origin(0, 0, 30, 30)
    centro = (slice(5, -5), slice(5, -5))
    for azimut in (0, 90, 225):
        z = _plano(azimut, 20)
        casos.append(_caso(f"Slope, 20-degree plane facing {azimut}", calc_pendiente(z, transform)[centro].mean(), 20, 0.01, "grados"))
        casos.append(_caso(f"Aspect of the same plane ({azimut})", (calc_aspecto(z, transform)[centro].mean() - azimut + 180) % 360 - 180, 0, 0.01, "grados"))
        pendiente, orientacion = relieve.pendiente_horn(z, 30, 30)
        casos.append(_caso(f"Horn (QGIS method), facing {azimut}", pendiente[centro].mean(), 20, 0.01, "grados"))

    # z = k x^2 (convencion del programa: negativa = concava). Se evalua a 300 m del eje.
    x = (np.arange(61) - 30) * 30.0
    k = 1e-4
    z = np.tile(k * x ** 2, (61, 1))
    casos.append(_caso('Profile curvature of a parabola', calc_curv_perfil(z, transform)[30, 40], -2 * k / (1 + (2 * k * 300) ** 2) ** 1.5, 2e-6, "1/m"))
    # Cono: las curvas de nivel son circulos, asi que la curvatura plana a 600 m del centro es 1/600.
    fy, fx = np.indices((81, 81))
    cono = 0.5 * np.hypot((fx - 40) * 30.0, (fy - 40) * 30.0)
    casos.append(_caso('Plan curvature of a cone', calc_curv_plana(cono, transform)[40, 60], 1 / 600, 3e-5, "1/m"))

    # Valle en V que baja hacia el sur: el fondo en la fila i recibe todo lo que hay aguas arriba.
    filas, columnas = np.indices((41, 41))
    valle = np.abs(columnas - 20) * 5.0 + (40 - filas) * 1.0
    acumulacion, _ = relieve.flujo_d8(valle)
    casos.append(_caso('Drainage: cells that reach the valley bottom', acumulacion[39, 20], 39 * 39, 80, "celdas"))
    casos.append(_caso('Drainage: no cell is counted twice', max(0.0, acumulacion.max() - valle.size), 0, 0, "celdas"))
    red, _umbral = calc_drenaje(valle)
    casos.append(_caso("The 'Drainage network' map uses the same accumulation", red[39, 20], acumulacion[39, 20], 0, "celdas"))

    # Un raster plano reproyectado a UTM debe seguir plano (sin ceros inventados en las esquinas).
    with tempfile.TemporaryDirectory() as temporal:
        origen = Path(temporal) / "plano.tif"
        with rasterio.open(origen, "w", driver="GTiff", height=80, width=80, count=1, dtype="float32",
                           crs="EPSG:4326", transform=from_origin(-103.0, 20.0, 0.001, 0.001)) as salida:
            salida.write(np.full((80, 80), 1500, dtype="float32"), 1)
        utm, _ = reproyectar_utm(origen, 19.96, -102.96, temporal)
        with rasterio.open(utm) as reproyectado:
            valores = reproyectado.read(1, masked=True)  # las esquinas son nodata
        casos.append(_caso('UTM reprojection: minimum elevation of a 1500 m plane', valores.min(), 1500, 0.01, "m"))
    return casos


def informe(carpeta: Path) -> tuple[str, str]:
    casos = ejecutar()
    bien = sum(c["pasa"] for c in casos)
    lineas = [f"Validation of calculations - GeoMapLab {GML_VERSION} - {dt.datetime.now():%Y-%m-%d %H:%M}",
              f"{bien} of {len(casos)} tests within tolerance.", ""]
    for c in casos:
        lineas.append(f"[{'PASA' if c['pasa'] else 'FAILS'}] {c['prueba']}: obtained {c['obtenido']} {c['unidad']}, expected {c['esperado']} (tolerance {c['tolerancia']})")
    lineas += ["", 'Scope: it validates the formulas, not the accuracy of the DEM. For that, use field points.']
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "validacion.txt"
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return str(ruta), "\n".join(lineas)
