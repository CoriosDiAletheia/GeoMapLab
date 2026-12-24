"""Herramientas de geologo sobre el modelo de elevacion (Copernicus GLO-30, sin clave)."""
from __future__ import annotations
import heapq
import math

import numpy as np
import rasterio
from matplotlib.path import Path as Poligono
from rasterio.enums import Resampling
from scipy.ndimage import binary_dilation, binary_erosion, gaussian_filter, label

from geociencias import _leer_remoto, _rellenar

VECINOS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def url_cop30(lat: int, lon: int) -> str:
    nombre = f"Copernicus_DSM_COG_10_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM"
    return f"https://copernicus-dem-30m.s3.amazonaws.com/{nombre}/{nombre}.tif"


def tamano_celda(region: dict, forma: tuple) -> tuple[float, float]:
    """(ancho, alto) de cada celda en metros."""
    return region["width_km"] * 1000 / forma[1], region["height_km"] * 1000 / forma[0]


def dem_abierto(region: dict, maximo: int = 700) -> np.ndarray:
    """Elevacion en metros sobre una rejilla lat/lon de la region (fila 0 = norte)."""
    ancho = max(32, min(maximo, round(region["width_km"] * 1000 / 30)))
    alto = max(32, min(maximo, round(region["height_km"] * 1000 / 30)))
    total = np.full((alto, ancho), np.nan, dtype="float32")
    for lat in range(math.floor(region["south"]), math.floor(region["north"]) + 1):
        for lon in range(math.floor(region["west"]), math.floor(region["east"]) + 1):
            try:
                _rellenar(total, _leer_remoto(url_cop30(lat, lon), region, (alto, ancho), Resampling.bilinear))
            except rasterio.errors.RasterioIOError:
                pass  # las teselas de puro mar no existen
    if not np.isfinite(total).any():
        raise RuntimeError('There is no GLO-30 elevation for this region (open sea or no connection).')
    return total


def a_celda(region: dict, forma: tuple, lat: float, lon: float) -> tuple[int, int]:
    fila = int((region["north"] - lat) / (region["north"] - region["south"]) * forma[0])
    columna = int((lon - region["west"]) / (region["east"] - region["west"]) * forma[1])
    return min(max(fila, 0), forma[0] - 1), min(max(columna, 0), forma[1] - 1)


def a_latlon(region: dict, forma: tuple, fila: float, columna: float) -> tuple[float, float]:
    return (region["north"] - (fila + 0.5) / forma[0] * (region["north"] - region["south"]),
            region["west"] + (columna + 0.5) / forma[1] * (region["east"] - region["west"]))


def pendiente_horn(z: np.ndarray, dx: float, dy: float) -> tuple[np.ndarray, np.ndarray]:
    """Pendiente y orientacion (grados) con el metodo de Horn, el mismo de GDAL y QGIS."""
    p = np.pad(z, 1, mode="edge")
    este = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:] - p[:-2, :-2] - 2 * p[1:-1, :-2] - p[2:, :-2]) / (8 * dx)
    sur = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:] - p[:-2, :-2] - 2 * p[:-2, 1:-1] - p[:-2, 2:]) / (8 * dy)
    return np.degrees(np.arctan(np.hypot(este, sur))), (np.degrees(np.arctan2(-este, sur)) + 360) % 360


def sombreado(z: np.ndarray, dx: float, dy: float, azimut: float = 315, altura: float = 45) -> np.ndarray:
    pendiente, orientacion = pendiente_horn(z, dx, dy)
    p, o = np.radians(pendiente), np.radians(orientacion)
    az, al = math.radians(azimut), math.radians(altura)
    return np.clip(math.sin(al) * np.cos(p) + math.cos(al) * np.sin(p) * np.cos(az - o), 0, 1)


def flujo_d8(z: np.ndarray, dx: float = 1.0, dy: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """(acumulacion en celdas, indice plano de la celda receptora o -1).

    Priority-flood: se recorre desde los bordes hacia arriba, de modo que las depresiones
    quedan resueltas y cada celda drena hacia fuera. Cada celda cuenta una sola vez.
    """
    filas, columnas = z.shape
    alturas = np.where(np.isfinite(z), z, np.nanmin(z) - 1).astype(float)
    receptor = np.full(z.size, -1, dtype=np.int64)
    visitada = np.zeros(z.shape, dtype=bool)
    cola, orden, turno = [], [], 0
    for f in range(filas):
        for c in range(columnas):
            if f in (0, filas - 1) or c in (0, columnas - 1):
                visitada[f, c] = True
                heapq.heappush(cola, (alturas[f, c], turno, f, c))
                turno += 1
    while cola:
        nivel, _, f, c = heapq.heappop(cola)
        orden.append(f * columnas + c)
        for df, dc in VECINOS:
            nf, nc = f + df, c + dc
            if 0 <= nf < filas and 0 <= nc < columnas and not visitada[nf, nc]:
                visitada[nf, nc] = True
                # receptor = vecino ya procesado con la bajada mas empinada
                mejor, destino = -math.inf, f * columnas + c
                for vf, vc in VECINOS:
                    a, b = nf + vf, nc + vc
                    if 0 <= a < filas and 0 <= b < columnas and visitada[a, b] and receptor_o_borde(receptor, a, b, filas, columnas):
                        bajada = (alturas[nf, nc] - alturas[a, b]) / math.hypot(vf * dy, vc * dx)
                        if bajada > mejor and bajada > 0:
                            mejor, destino = bajada, a * columnas + b
                receptor[nf * columnas + nc] = destino
                heapq.heappush(cola, (max(alturas[nf, nc], nivel), turno, nf, nc))
                turno += 1
    acumulacion = np.ones(z.size)
    # Orden topologico del arbol de receptores: primero las hojas.
    entrantes = np.zeros(z.size, dtype=np.int64)
    for destino in receptor[receptor >= 0]:
        entrantes[destino] += 1
    pila = list(np.flatnonzero(entrantes == 0))
    while pila:
        celda = pila.pop()
        destino = receptor[celda]
        if destino >= 0:
            acumulacion[destino] += acumulacion[celda]
            entrantes[destino] -= 1
            if entrantes[destino] == 0:
                pila.append(destino)
    return acumulacion.reshape(z.shape), receptor


def receptor_o_borde(receptor, f, c, filas, columnas) -> bool:
    """Solo se puede drenar hacia una celda que ya tiene salida (o que es borde)."""
    return f in (0, filas - 1) or c in (0, columnas - 1) or receptor[f * columnas + c] >= 0


def cuenca(z: np.ndarray, dx: float, dy: float, celda: tuple, radio_ajuste: int = 4) -> tuple[np.ndarray, tuple]:
    """Mascara de la cuenca que drena a `celda`, ajustada al cauce mas cercano."""
    acumulacion, receptor = flujo_d8(z, dx, dy)
    f, c = celda
    f0, c0 = max(f - radio_ajuste, 0), max(c - radio_ajuste, 0)
    ventana = acumulacion[f0:f + radio_ajuste + 1, c0:c + radio_ajuste + 1]
    df, dc = np.unravel_index(np.argmax(ventana), ventana.shape)
    salida = (f0 + int(df), c0 + int(dc))
    hijos: dict = {}
    for hijo, padre in enumerate(receptor):
        if padre >= 0:
            hijos.setdefault(int(padre), []).append(hijo)
    mascara = np.zeros(z.size, dtype=bool)
    pila = [salida[0] * z.shape[1] + salida[1]]
    while pila:
        actual = pila.pop()
        mascara[actual] = True
        pila.extend(hijos.get(actual, []))
    return mascara.reshape(z.shape), salida


def lineamientos(z: np.ndarray, dx: float, dy: float, longitud_min_m: float = 300) -> list[dict]:
    """Candidatos a lineamiento: bordes alargados y rectos del relieve sombreado desde 4 azimuts.

    Son candidatos para revisar; pueden ser fallas, contactos, cauces o caminos.
    """
    suave = gaussian_filter(np.nan_to_num(z, nan=float(np.nanmean(z))), 1.2)
    bordes = np.zeros(z.shape, dtype=bool)
    for azimut in (0, 45, 90, 135):
        sombra = sombreado(suave, dx, dy, azimut, 35)
        gy, gx = np.gradient(sombra)
        fuerza = np.hypot(gx, gy)
        bordes |= fuerza > np.percentile(fuerza, 93)
    bordes &= ~binary_erosion(bordes)
    etiquetas, cantidad = label(binary_dilation(bordes), structure=np.ones((3, 3)))
    hallados = []
    for i in range(1, cantidad + 1):
        filas, columnas = np.nonzero(etiquetas == i)
        if len(filas) < 12:
            continue
        x, y = columnas * dx, -filas * dy
        puntos = np.stack([x - x.mean(), y - y.mean()])
        valores, vectores = np.linalg.eigh(np.cov(puntos))
        if valores[0] <= 0 or math.sqrt(valores[1] / valores[0]) < 4:
            continue
        eje = vectores[:, 1]
        proyeccion = eje @ puntos
        largo = float(proyeccion.max() - proyeccion.min())
        if largo < longitud_min_m:
            continue
        extremos = [(-(y.mean() + eje[1] * t) / dy, (x.mean() + eje[0] * t) / dx) for t in (proyeccion.min(), proyeccion.max())]
        hallados.append({"extremos": extremos, "largo_m": largo, "azimut": math.degrees(math.atan2(eje[0], eje[1])) % 180})
    return sorted(hallados, key=lambda l: -l["largo_m"])


def perfil(z: np.ndarray, region: dict, vertices: list, muestras: int = 500) -> tuple[np.ndarray, np.ndarray]:
    """(distancia en km, elevacion) a lo largo de la linea quebrada [(lat, lon), ...]."""
    if len(vertices) < 2:
        raise ValueError('At least two points are needed for a profile.')
    escala_x = 111.32 * math.cos(math.radians(region["center_lat"]))
    tramos = [math.hypot((b[1] - a[1]) * escala_x, (b[0] - a[0]) * 111.32) for a, b in zip(vertices, vertices[1:])]
    acumulado = np.concatenate([[0], np.cumsum(tramos)])
    distancia = np.linspace(0, acumulado[-1], muestras)
    lats = np.interp(distancia, acumulado, [v[0] for v in vertices])
    lons = np.interp(distancia, acumulado, [v[1] for v in vertices])
    dentro = (lats <= region["north"]) & (lats >= region["south"]) & (lons >= region["west"]) & (lons <= region["east"])
    elevacion = np.array([z[a_celda(region, z.shape, la, lo)] if ok else np.nan for la, lo, ok in zip(lats, lons, dentro)])
    return distancia, elevacion


def volumen(z: np.ndarray, region: dict, vertices: list) -> dict:
    """Volumen sobre y bajo el plano base ajustado al contorno del poligono [(lat, lon), ...]."""
    if len(vertices) < 3:
        raise ValueError('At least three points are needed for a polygon.')
    dx, dy = tamano_celda(region, z.shape)
    esquinas = [a_celda(region, z.shape, la, lo) for la, lo in vertices]
    filas, columnas = np.indices(z.shape)
    dentro = Poligono([(c, f) for f, c in esquinas]).contains_points(np.c_[columnas.ravel(), filas.ravel()]).reshape(z.shape)
    if not dentro.any():
        raise ValueError('The polygon is smaller than one DEM cell (30 m).')
    borde = dentro & ~binary_erosion(dentro)
    f, c = np.nonzero(borde & np.isfinite(z))
    matriz = np.c_[c * dx, f * dy, np.ones(len(f))]
    coef = np.linalg.lstsq(matriz, z[f, c], rcond=None)[0]
    base = coef[0] * columnas * dx + coef[1] * filas * dy + coef[2]
    diferencia = np.where(dentro & np.isfinite(z), z - base, 0)
    return {
        "area_m2": float(dentro.sum() * dx * dy),
        "volumen_sobre_base_m3": float(diferencia[diferencia > 0].sum() * dx * dy),
        "volumen_bajo_base_m3": float(-diferencia[diferencia < 0].sum() * dx * dy),
        "mascara": dentro,
    }
