"""Prepara las texturas de la Tierra a partir de las imágenes de NASA GIBS (dominio público): bm.png, noche.png y dia.png de 8192 x 4096.
    python texturas_tierra.py <carpeta con las tres> <carpeta web/tierra>
Superficie: Blue Marble con relieve; nubes: VIIRS NOAA-20 del 2024-09-21 (equinoccio: los dos polos con luz); luces: VIIRS Black Marble 2016."""
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

Image.MAX_IMAGE_PIXELS = None
ent, sal = Path(sys.argv[1]), Path(sys.argv[2])
sal.mkdir(parents=True, exist_ok=True)
suave = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))      # también al revés, con a > b
abre = lambda n, w: np.asarray(Image.open(ent / n).convert('RGB').resize((w, w // 2), Image.LANCZOS) if w < 8192 else Image.open(ent / n).convert('RGB'), np.float32) / 255


def agua_de(c):
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    return suave(.015, .06, b - np.maximum(r, g * .82)) * (1 - suave(.45, .7, r))


def bc1(img):
    import etcpak
    h, w = img.shape[:2]
    a = np.dstack([img, np.full((h, w), 255, np.uint8)])[..., [2, 1, 0, 3]].tobytes()
    return etcpak.compress_bc1(a, w, h)


# --- superficie: el mar pierde el relieve del fondo, que desde órbita no se ve
c = abre('bm.png', 8192)
agua = agua_de(c)
somero = suave(.10, .42, c[..., 2]) * .55
hondo = np.stack([.006 + .010 * somero, .028 + .075 * somero, .075 + .125 * somero], -1)
tierra = np.clip((c ** .90) * np.array([1.06, 1.03, 1.0], np.float32), 0, 1)
c = tierra * (1 - agua[..., None]) + hondo * agua[..., None]
ruido = np.random.default_rng(3).random(c.shape[:2])[..., None] - .5      # tramado: sin él, el mar comprimido se ve a franjas
u8 = lambda x, k: np.clip(x * 255 + (ruido[:x.shape[0], :x.shape[1]] * k) + .5, 0, 255).astype(np.uint8)
niveles, im = [], c
while True:
    niveles.append(bc1(u8(im, 1.6)))
    if im.shape[0] <= 4:
        break
    h, w = im.shape[:2]
    im = im.reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
with open(sal / 'superficie.bc1', 'wb') as f:                            # ancho, alto, niveles y los bloques, del mayor al menor
    f.write(struct.pack('<4sIII', b'GMT1', 8192, 4096, len(niveles)))
    for n in niveles:
        f.write(n)
Image.fromarray(u8(c.reshape(2048, 2, 4096, 2, 3).mean((1, 3)), 0)).save(sal / 'superficie.jpg', quality=88)      # para gráficas sin ese formato

# --- nubes, agua y luces en un solo archivo
W = 4096
d, b4, n4 = abre('dia.png', W), abre('bm.png', W), abre('noche.png', W)
lat = (90 - 180 * (np.arange(W // 2) + .5) / (W // 2))[:, None]
mn = d.min(-1)
mar = agua_de(b4)
suelo = np.where(mar > .5, .10, np.clip(nd.gaussian_filter(b4.min(-1), 6) * 1.05 + .10, 0, .62))
niebla = nd.gaussian_filter(nd.minimum_filter(nd.gaussian_filter(mn, 2), 45, mode='wrap'), 22, mode='wrap')      # reflejo del sol y humo: brillo parejo y sin forma
base = np.maximum(suelo, np.clip(niebla, 0, .42))
nub = np.clip((mn - base) / (.96 - base), 0, 1) ** .85
# el reflejo del sol en el mar es una franja gris y lisa: donde no hay textura y el brillo es medio, no hay nube
m1 = nd.gaussian_filter(mn, 5, mode='wrap')
liso = 1 - suave(.018, .05, np.sqrt(np.clip(nd.gaussian_filter(mn * mn, 5, mode='wrap') - m1 * m1, 0, 1)))
nub *= 1 - nd.gaussian_filter(liso * suave(.62, .45, m1) * mar, 3, mode='wrap')
hueco = nd.binary_dilation(nd.binary_opening(d.max(-1) < .02, iterations=8), iterations=14)                  # polo norte sin dato
nub[hueco] = 0
nub *= np.where(lat > 60, 1 - .75 * suave(60, 76, lat), 1)      # nieve y hielo no son nubes
nub *= np.where(lat < -58, 1 - .9 * suave(58, 70, -lat), 1)
hielo = (b4.min(-1) > .72)
nub *= 1 - .65 * nd.gaussian_filter(hielo.astype(np.float32), 4)
nub = nd.gaussian_filter(nub, .6)
luz = np.clip(n4[..., 0] - n4[..., 2] * .92 - .02, 0, 1) * 1.9 + np.clip(n4.min(-1) - .45, 0, 1) * 1.6
Image.fromarray((np.clip(np.dstack([nub, mar, luz]), 0, 1) * 255 + .5).astype(np.uint8)).save(sal / 'capas.jpg', quality=90, subsampling=0)
print({p.name: round(p.stat().st_size / 1048576, 1) for p in sal.iterdir()})
