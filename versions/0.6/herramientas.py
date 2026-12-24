"""Productos de las herramientas de geologo: figura PNG + datos + trazabilidad."""
from __future__ import annotations
import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import relieve
from geociencias import _decorar, _extent, _guardar_tif
from trazabilidad import registrar

HERRAMIENTAS = [
    'Shaded relief and slope', 'Topographic profile', 'Basin and drainage network',
    'Lineaments and rose diagram', 'Volume of a polygon',
]


def _cerrar(figura, salidas, nombre, region, parametros=None):
    plt.close(figura)
    registrar(salidas, nombre, ["cop30"], region, parametros, resolucion="30 m")
    return [str(s) for s in salidas]


def ejecutar(nombre: str, region: dict, puntos: list, carpeta: Path, base: str, presentacion=None) -> tuple[list, str]:
    """(archivos creados, resumen en texto). `puntos` son los de la pestana 1 o de campo."""
    carpeta.mkdir(parents=True, exist_ok=True)
    z = relieve.dem_abierto(region)
    dx, dy = relieve.tamano_celda(region, z.shape)
    vertices = [(p["lat"], p["lon"]) for p in puntos]
    fuente = "Copernicus DEM GLO-30 (~30 m)"
    slug = carpeta / f"{base}__{nombre.split()[0].lower()}"
    png = slug.with_suffix(".png")

    if nombre == 'Topographic profile':
        distancia, elevacion = relieve.perfil(z, region, vertices)
        figura, eje = plt.subplots(figsize=(12, 4.5))
        eje.fill_between(distancia, np.nanmin(elevacion) - 10, elevacion, color="#3e7d5a", alpha=0.35)
        eje.plot(distancia, elevacion, color="#163626", lw=1.5)
        eje.set_xlabel('Distance (km)')
        eje.set_ylabel('Elevation (m)')
        eje.set_title(f"Topographic profile: {distancia[-1]:.2f} km  |  {fuente}", fontsize=10)
        eje.grid(alpha=0.3)
        figura.savefig(png, dpi=220, bbox_inches="tight")
        tabla = slug.with_suffix(".csv")
        with tabla.open("w", newline="", encoding="utf-8") as archivo:
            escritor = csv.writer(archivo)
            escritor.writerow(["distancia_km", "elevacion_m"])
            escritor.writerows((f"{d:.4f}", f"{e:.1f}") for d, e in zip(distancia, elevacion))
        texto = f"{distancia[-1]:.2f} km profile, from {np.nanmin(elevacion):.0f} to {np.nanmax(elevacion):.0f} m."
        return _cerrar(figura, [png, tabla], nombre, region, {"vertices": vertices}), texto

    figura, eje = plt.subplots(figsize=(11, 9))
    fondo = relieve.sombreado(z, dx, dy)
    eje.imshow(fondo, extent=_extent(region), cmap="gray", vmin=0, vmax=1)
    salidas, parametros = [png], {}

    if nombre == 'Shaded relief and slope':
        pendiente, orientacion = relieve.pendiente_horn(z, dx, dy)
        capa = eje.imshow(pendiente, extent=_extent(region), cmap="magma", alpha=0.6)
        figura.colorbar(capa, ax=eje, shrink=0.8).set_label('Slope (degrees)')
        for sufijo, datos in (("elevacion", z), ("pendiente", pendiente), ("orientacion", orientacion)):
            tif = carpeta / f"{base}__{sufijo}.tif"
            _guardar_tif(tif, datos, region)
            salidas.append(tif)
        texto = (f"Elevation {np.nanmin(z):.0f}-{np.nanmax(z):.0f} m. Mean slope {np.nanmean(pendiente):.1f} degrees, maximum {np.nanmax(pendiente):.1f}.")
    elif nombre == 'Basin and drainage network':
        acumulacion, _ = relieve.flujo_d8(z, dx, dy)
        mascara, salida = relieve.cuenca(z, dx, dy, relieve.a_celda(region, z.shape, *vertices[0]))
        umbral = max(50, z.size * 0.002)
        rojo = np.zeros((*z.shape, 4))
        rojo[acumulacion >= umbral] = [0.05, 0.35, 0.95, 0.9]
        verde = np.zeros((*z.shape, 4))
        verde[mascara] = [0.24, 0.75, 0.45, 0.35]
        eje.imshow(verde, extent=_extent(region))
        eje.imshow(rojo, extent=_extent(region))
        la, lo = relieve.a_latlon(region, z.shape, *salida)
        eje.plot(lo, la, "o", mfc="#ffd400", mec="black", ms=8, zorder=9)
        tif = carpeta / f"{base}__basin.tif"
        _guardar_tif(tif, mascara.astype("float32"), region)
        salidas.append(tif)
        area = mascara.sum() * dx * dy / 1e6
        toca = mascara[0].any() or mascara[-1].any() or mascara[:, 0].any() or mascara[:, -1].any()
        texto = f"Basin of {area:.3f} km2 with its outlet at {la:.5f}, {lo:.5f}."
        if toca:
            texto += ' NOTICE: it reaches the edge of the region; enlarge it to get the complete basin.'
        parametros = {"salida": [la, lo], "umbral_red_celdas": umbral}
    elif nombre == 'Lineaments and rose diagram':
        lineas = relieve.lineamientos(z, dx, dy)
        figura.clear()
        eje = figura.add_axes([0.05, 0.08, 0.62, 0.86])
        eje.imshow(fondo, extent=_extent(region), cmap="gray")
        tabla = slug.with_suffix(".csv")
        with tabla.open("w", newline="", encoding="utf-8") as archivo:
            escritor = csv.writer(archivo)
            escritor.writerow(["lat1", "lon1", "lat2", "lon2", "largo_m", "azimut_grados"])
            for linea in lineas:
                (a, b) = (relieve.a_latlon(region, z.shape, *e) for e in linea["extremos"])
                eje.plot([a[1], b[1]], [a[0], b[0]], color="#ff7a1a", lw=1.2)
                escritor.writerow([f"{a[0]:.6f}", f"{a[1]:.6f}", f"{b[0]:.6f}", f"{b[1]:.6f}", f"{linea['largo_m']:.0f}", f"{linea['azimut']:.1f}"])
        salidas.append(tabla)
        if lineas:
            azimutes = np.radians([l["azimut"] for l in lineas])
            pesos = [l["largo_m"] for l in lineas]
            roseta = figura.add_axes([0.70, 0.3, 0.27, 0.35], projection="polar")
            roseta.set_theta_zero_location("N")
            roseta.set_theta_direction(-1)
            conteo, bordes = np.histogram(np.concatenate([azimutes, azimutes + math.pi]), bins=36, range=(0, 2 * math.pi), weights=pesos * 2)
            roseta.bar(bordes[:-1], conteo, width=2 * math.pi / 36, align="edge", color="#1f4b35")
            roseta.set_yticklabels([])
            roseta.set_title('Azimuth (weighted by length)', fontsize=8)
        texto = f"{len(lineas)} candidate lineaments. Check in the field: they may be faults, contacts, channels or roads."
    elif nombre == 'Volume of a polygon':
        datos = relieve.volumen(z, region, vertices)
        capa = np.zeros((*z.shape, 4))
        capa[datos["mascara"]] = [1.0, 0.48, 0.1, 0.45]
        eje.imshow(capa, extent=_extent(region))
        texto = (f"Area {datos['area_m2']:,.0f} m2. Above the base plane: {datos['volumen_sobre_base_m3']:,.0f} m3; below the plane: {datos['volumen_bajo_base_m3']:,.0f} m3. With 30 m cells and a vertical error of ~4 m it is only indicative for large shapes.")
        parametros = {"vertices": vertices}
    else:
        plt.close(figura)
        raise ValueError(f"Unknown tool: {nombre}")

    _decorar(figura, eje, region, puntos, nombre, f"Source: {fuente}", png, presentacion)
    return _cerrar(figura, salidas, nombre, region, parametros), texto
