from __future__ import annotations
"""GeoMapLab v0.5.1 -- exporters.py (PARCHE)

Corrige el congelamiento al generar STL/OBJ/PLY: las versiones anteriores
recorrian cada pixel del DEM con bucles Python puros (incluyendo una llamada
a numpy.cross POR TRIANGULO dentro del loop), lo que para un DEM de cientos
de miles de pixeles tardaba minutos u horas sin emitir ningun error ni log:
la app simplemente parecia congelada.

Esta version vectoriza por completo la generacion de malla (vertices,
caras y normales) con numpy y escribe los archivos en bloques binarios/ascii
de una sola vez, en vez de linea por linea. Mismo formato de salida,
misma resolucion (no se recorta ni se degrada malla alguna), solo se elimina
el cuello de botella de Python puro.
"""
import struct
from pathlib import Path

import numpy as np

GML_VERSION_HEADER = b"GeoMapLab v0.5.1"


def _malla(elevation: np.ndarray, bounds, vertical_exaggeration: float = 0.00005):
    rows, columns = elevation.shape
    xs = np.linspace(bounds.left, bounds.right, columns)
    ys = np.linspace(bounds.top, bounds.bottom, rows)
    x_grid, y_grid = np.meshgrid(xs, ys)
    z_grid = np.nan_to_num(elevation, nan=float(np.nanmin(elevation))) * vertical_exaggeration
    return x_grid, y_grid, z_grid


def _indices_caras(rows: int, columns: int):
    """Indices vectorizados de las dos caras triangulares por cada celda de la malla."""
    idx = np.arange(rows * columns, dtype=np.int64).reshape(rows, columns)
    a = idx[:-1, :-1].ravel()
    b = idx[:-1, 1:].ravel()
    c = idx[1:, :-1].ravel()
    d = idx[1:, 1:].ravel()
    tri1 = np.column_stack([a, b, c])
    tri2 = np.column_stack([b, d, c])
    return np.vstack([tri1, tri2])


def exportar_stl(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    """Exporta STL binario. Totalmente vectorizado (numpy), sin bucles Python por triangulo."""
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    rows, columns = elevation.shape
    vertices = np.column_stack([x_grid.ravel(), y_grid.ravel(), z_grid.ravel()])
    faces = _indices_caras(rows, columns)

    triangles = vertices[faces]  # (N, 3, 3)
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    lengths[lengths == 0] = 1.0
    normals = (normals / lengths).astype("<f4")
    triangles = triangles.astype("<f4")

    n_tri = triangles.shape[0]
    record_dtype = np.dtype([
        ("normal", "<f4", 3),
        ("v1", "<f4", 3),
        ("v2", "<f4", 3),
        ("v3", "<f4", 3),
        ("attr", "<u2"),
    ])
    records = np.zeros(n_tri, dtype=record_dtype)
    records["normal"] = normals
    records["v1"] = triangles[:, 0]
    records["v2"] = triangles[:, 1]
    records["v3"] = triangles[:, 2]

    with open(output, "wb") as file:
        file.write(GML_VERSION_HEADER.ljust(80, b"\0"))
        file.write(struct.pack("<I", n_tri))
        file.write(records.tobytes())
    return str(output)


def exportar_obj(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    """Exporta OBJ. Indices y coordenadas vectorizados; escritura en bloque con numpy.savetxt."""
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    rows, columns = elevation.shape
    vertices = np.column_stack([x_grid.ravel(), y_grid.ravel(), z_grid.ravel()])
    faces = _indices_caras(rows, columns) + 1  # OBJ es 1-indexado

    with open(output, "w", encoding="utf-8") as file:
        file.write("# GeoMapLab v0.5.1\n")
        np.savetxt(file, vertices, fmt="v %.8f %.8f %.8f")
        np.savetxt(file, faces, fmt="f %d %d %d")
    return str(output)


def exportar_ply(elevation: np.ndarray, bounds, output: str | Path, vertical_exaggeration: float = 0.00005):
    """Exporta PLY ascii. Vectorizado igual que OBJ/STL."""
    x_grid, y_grid, z_grid = _malla(elevation, bounds, vertical_exaggeration)
    rows, columns = elevation.shape
    vertices = np.column_stack([x_grid.ravel(), y_grid.ravel(), z_grid.ravel()])
    faces = _indices_caras(rows, columns)
    faces_con_conteo = np.column_stack([np.full(len(faces), 3, dtype=np.int64), faces])

    header = (
        "ply\n"
        "format ascii 1.0\n"
        f"element vertex {len(vertices)}\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        f"element face {len(faces)}\n"
        "property list uchar int vertex_indices\n"
        "end_header\n"
    )
    with open(output, "w", encoding="utf-8") as file:
        file.write(header)
        np.savetxt(file, vertices, fmt="%.8f %.8f %.8f")
        np.savetxt(file, faces_con_conteo, fmt="%d %d %d %d")
    return str(output)
