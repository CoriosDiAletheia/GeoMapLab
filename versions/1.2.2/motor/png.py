"""PNG de cualquier tamaño escrito por franjas. En memoria solo hay una franja, y de paso sale la copia reducida para la lámina."""
from __future__ import annotations
import math
import struct
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numba import njit
from rasterio.windows import Window

FILAS = 512                                                           # igual que los bloques del GeoTIFF: cada uno se abre una sola vez
_MOD = 65521


@njit(cache=True, nogil=True)
def _filtrar(a, previa, bpp):
    """Por renglón, el filtro PNG (ninguno, izquierda, arriba, media o Paeth) que deja los números más chicos."""
    h, n = a.shape
    r = np.empty((h, n + 1), np.uint8)
    prueba = np.empty((5, n), np.uint8)
    for y in range(h):
        arriba = previa if y == 0 else a[y - 1]
        s0 = s1 = s2 = s3 = s4 = 0
        for x in range(n):
            v, u = np.int32(a[y, x]), np.int32(arriba[x])
            i = np.int32(a[y, x - bpp]) if x >= bpp else np.int32(0)
            d = np.int32(arriba[x - bpp]) if x >= bpp else np.int32(0)
            pa, pb, pc = abs(u - d), abs(i - d), abs(i + u - 2 * d)
            e = i if pa <= pb and pa <= pc else (u if pb <= pc else d)
            q0, q1, q2, q3, q4 = v & 255, (v - i) & 255, (v - u) & 255, (v - ((i + u) >> 1)) & 255, (v - e) & 255
            prueba[0, x], prueba[1, x], prueba[2, x], prueba[3, x], prueba[4, x] = q0, q1, q2, q3, q4
            s0 += min(q0, 256 - q0)
            s1 += min(q1, 256 - q1)
            s2 += min(q2, 256 - q2)
            s3 += min(q3, 256 - q3)
            s4 += min(q4, 256 - q4)
        m, k = 0, s0
        if s1 < k:
            m, k = 1, s1
        if s2 < k:
            m, k = 2, s2
        if s3 < k:
            m, k = 3, s3
        if s4 < k:
            m = 4
        r[y, 0] = m
        r[y, 1:] = prueba[m]
    return r


def _junta_adler(a, b, n):
    """Suma de control de dos tramos seguidos a partir de la de cada uno; n es el largo del segundo."""
    a1, a2, b1, b2 = a & 0xffff, a >> 16, b & 0xffff, b >> 16
    s1 = (a1 + b1 - 1) % _MOD
    return ((a2 + b2 + n % _MOD * (a1 - 1)) % _MOD) << 16 | s1


def _pieza(a, previa, bpp, nivel, ultima):
    f = _filtrar(a, previa, bpp)
    c = zlib.compressobj(nivel, zlib.DEFLATED, -15)
    b = c.compress(f) + c.flush(zlib.Z_FINISH if ultima else zlib.Z_FULL_FLUSH)
    return b, zlib.adler32(f), f.size


def _trozo(f, t, b):
    f.write(struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b)))


class Reductor:
    """Promedio por cuadros de q × q píxeles mientras pasan las franjas. El color se promedia pesado por su opacidad."""

    def __init__(self, w, h, nb, q):
        self.q, self.w, self.h, self.nb = q, max(1, w // q), max(1, h // q), nb
        self.sal = np.zeros((self.h, self.w, nb), 'u1')
        self.resto, self.fila = None, 0

    def pasa(self, a):
        q = self.q
        if q == 1:
            self.sal[self.fila:self.fila + len(a)] = a
            self.fila += len(a)
            return
        a = a[:, :self.w * q]
        if self.resto is not None:
            a = np.concatenate([self.resto, a])
        n = len(a) // q
        self.resto = a[n * q:].copy()
        n = min(n, self.h - self.fila)
        for i in range(0, n, 16):                                     # de a poco: la suma ocupa cuatro veces más que la imagen
            k = min(16, n - i)
            x = a[i * q:(i + k) * q].reshape(k, q, self.w, q, self.nb).astype('u4')
            if self.nb == 4:
                p = x[..., 3:]
                t = p.sum((1, 3))
                c = (x[..., :3] * p).sum((1, 3)) / np.maximum(t, 1)
                y = np.concatenate([c, t / (q * q)], -1)
            else:
                y = x.sum((1, 3)) / (q * q)
            self.sal[self.fila + i:self.fila + i + k] = (y + .5).astype('u1')
        self.fila += n


class DeImagen:
    """Una imagen de PIL con la forma de lectura de un GeoTIFF, para guardarla con el mismo escritor."""

    def __init__(self, img):
        self.a = np.asarray(img)
        self.height, self.width = self.a.shape[:2]

    def read(self, bandas, window):
        y = int(window.row_off)
        return self.a[y:y + int(window.height), :, :len(bandas)].transpose(2, 0, 1)


def escribir(d, bandas, ruta, *, reducir=1, nivel=4, hilos=4, extra=b'', revisar=lambda: None, avanza=lambda: None):
    """Del GeoTIFF abierto «d» a un PNG. «extra» son trozos PNG ya armados (metadatos). Devuelve la imagen reducida entre «reducir» como arreglo."""
    w, h, nb = d.width, d.height, len(bandas)
    red = Reductor(w, h, nb, reducir) if reducir else None             # 0 = no hace falta copia
    hilos = max(1, min(hilos, math.ceil(4e8 / (FILAS * w * nb))))     # en imágenes muy anchas cada franja ya pesa cientos de megas
    with open(ruta, 'wb') as f, ThreadPoolExecutor(hilos) as ex:
        f.write(b'\x89PNG\r\n\x1a\n')
        _trozo(f, b'IHDR', struct.pack('>IIBBBBB', w, h, 8, {3: 2, 4: 6}[nb], 0, 0, 0))
        f.write(extra)
        suma, primera, cola = 1, True, deque()

        def saca():
            nonlocal suma, primera
            b, s, n = cola.popleft().result()
            suma = _junta_adler(suma, s, n)
            _trozo(f, b'IDAT', (b'\x78\x5e' if primera else b'') + b)
            primera = False
        previa = np.zeros(w * nb, 'u1')
        for y in range(0, h, FILAS):
            revisar()
            k = min(FILAS, h - y)
            a = np.ascontiguousarray(d.read(bandas, window=Window(0, y, w, k)).transpose(1, 2, 0))
            if red:
                red.pasa(a)
            plano = a.reshape(k, w * nb)
            cola.append(ex.submit(_pieza, plano, previa, nb, nivel, y + k >= h))
            previa = plano[-1].copy()
            while len(cola) >= hilos:
                saca()
            avanza()
        while cola:
            saca()
        _trozo(f, b'IDAT', struct.pack('>I', suma))
        _trozo(f, b'IEND', b'')
    return red.sal if red else None
