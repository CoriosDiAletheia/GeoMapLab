"""Paletas y trazo de líneas con suavizado sobre imágenes grandes."""
from __future__ import annotations
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .catalogo import PALETAS
from .nucleo import WEB

Image.MAX_IMAGE_PIXELS = None


def tabla(paleta, n=1024):
    p = np.array(PALETAS[paleta], 'f4')
    return np.stack([np.interp(np.linspace(0, len(p) - 1, n), np.arange(len(p)), p[:, i]) for i in range(3)], -1)


def colorear(a, paleta, rango, sombra=None, mezcla=0.0):
    """Matriz a RGB (uint8) y máscara de datos válidos."""
    lo, hi = rango
    ok = np.isfinite(a)
    t = np.clip((np.where(ok, a, lo) - lo) / ((hi - lo) or 1), 0, 1)
    rgb = tabla(paleta)[(t * 1023 + .5).astype('i4')]
    if sombra is not None:
        rgb = rgb * (1 - mezcla + mezcla * (.35 + .9 * sombra))[..., None]
    return np.clip(rgb + .5, 0, 255).astype('u1'), ok


_fuentes = {}


def letra(nombre, tam):
    arch = {'titulo': 'big-shoulders-display-800', 'cab': 'big-shoulders-display-600', 'txt': 'inter-400', 'txtB': 'inter-600', 'mono': 'ibm-plex-mono-400', 'monoB': 'ibm-plex-mono-500'}[nombre]
    k = (nombre, max(1, round(tam)))
    if k not in _fuentes:
        _fuentes[k] = ImageFont.truetype(str(WEB / 'fonts' / f'{arch}.ttf'), k[1])
    return _fuentes[k]


def trazar(img: Image.Image, lineas, tesela=1024, k=3):
    """Dibuja líneas suavizadas sobre img. lineas = [(puntos Nx2 en píxeles, grosor, (r, g, b, a))], en orden de fondo a frente.

    Trabaja por cuadros a k veces la resolución: el uso de memoria no depende del tamaño de la imagen.
    """
    if not lineas:
        return
    cajas = np.array([[*(p.min(0) - g - 1), *(p.max(0) + g + 1)] for p, g, _ in lineas])
    for y in range(0, img.height, tesela):
        for x in range(0, img.width, tesela):
            w, h = min(tesela, img.width - x), min(tesela, img.height - y)
            toca = np.flatnonzero((cajas[:, 2] >= x) & (cajas[:, 0] <= x + w) & (cajas[:, 3] >= y) & (cajas[:, 1] <= y + h))
            if not len(toca):
                continue
            zona = img.crop((x, y, x + w, y + h)).convert('RGBA')
            i = 0
            while i < len(toca):                                    # las líneas seguidas del mismo color comparten máscara
                col = lineas[toca[i]][2]
                m = Image.new('L', (w * k, h * k), 0)
                d = ImageDraw.Draw(m)
                while i < len(toca) and lineas[toca[i]][2] == col:
                    p, g, _ = lineas[toca[i]]
                    q = [tuple(t) for t in ((p - (x, y)) * k)]
                    d.line(q, fill=255, width=max(1, round(g * k)), joint='curve')
                    i += 1
                m = m.resize((w, h), Image.Resampling.BOX)
                if col[3] < 255:
                    m = m.point(lambda v, a=col[3]: v * a // 255)
                zona.paste(Image.new('RGBA', (w, h), col[:3] + (255,)), (0, 0), m)
            img.paste(zona.convert(img.mode), (x, y))


def rotulo(img: Image.Image, texto, xy, tam, angulo=0.0, color=(16, 18, 16), halo=(255, 255, 255)):
    f = letra('monoB', tam)
    b = max(1, round(tam * .16))
    x0, y0, x1, y1 = f.getbbox(texto, stroke_width=b)
    t = Image.new('RGBA', (x1 - x0 + 2, y1 - y0 + 2), halo + (0,))
    ImageDraw.Draw(t).text((1 - x0, 1 - y0), texto, font=f, fill=color + (255,), stroke_width=b, stroke_fill=halo + (235,))
    if angulo:
        t = t.rotate(angulo, expand=True, resample=Image.Resampling.BICUBIC)
    img.paste(t.convert(img.mode) if img.mode == 'RGB' else t, (round(xy[0] - t.width / 2), round(xy[1] - t.height / 2)), t.getchannel('A'))


def angulo_de(p, i):
    a, b = p[max(0, i - 3)], p[min(len(p) - 1, i + 3)]
    g = -math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    return g - 180 if g > 90 else g + 180 if g < -90 else g
