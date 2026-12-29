import numpy as np, rasterio, time
from rasterio.warp import reproject
from rasterio.enums import Resampling
from affine import Affine
from scipy.sparse import csr_matrix
print('gdal', rasterio.__gdal_version__)
def pesos(ini, paso, n, m):
    """Fila i: cuánto de cada celda de origen cae dentro del píxel i de salida."""
    a = ini + np.arange(n) * paso; b = a + paso
    f, c, v = [], [], []
    for i, (x, y) in enumerate(zip(a, b)):
        k = np.arange(max(0, int(np.floor(x + 1e-9))), min(m, int(np.ceil(y - 1e-9))))
        w = np.minimum(y, k + 1) - np.maximum(x, k)
        f += [i] * len(k); c += k.tolist(); v += w.tolist()
    return csr_matrix((v, (f, c)), (n, m))
def modo(a, f0, pf, h, c0, pc, w, orden):
    F, C = pesos(f0, pf, h, a.shape[0]), pesos(c0, pc, w, a.shape[1])
    u = np.unique(a); u = u[u != 0]
    if orden == 'desc': u = u[::-1]
    r, m = np.zeros((h, w), a.dtype), np.zeros((h, w)); 
    for k in u:
        x = (C @ (F @ (a == k).astype('f8')).T).T
        g = x > m + 1e-6; r[g] = k; m[g] = x[g]
    return r
rng = np.random.default_rng(1)
from scipy.ndimage import uniform_filter, zoom
base = rng.integers(0, 5, (60, 60)); a = (np.kron(base, np.ones((5, 5), int)) * 10).astype('u1'); a[rng.random(a.shape) < .2] = 20
for f0, pf, c0, pc in ((3.3, 3.21, 5.7, 3.4), (3.0, 3.0, 3.0, 3.0), (2.5, 2.4, 2.1, 2.7)):
    h, w = 80, 80; r = np.zeros((h, w), 'u1')
    reproject(a, r, src_transform=Affine(1e-4, 0, -103, 0, -1e-4, 19), src_crs='EPSG:4326', dst_transform=Affine(pc * 1e-4, 0, -103 + c0 * 1e-4, 0, -pf * 1e-4, 19 - f0 * 1e-4), dst_crs='EPSG:4326', src_nodata=0, dst_nodata=0, resampling=Resampling.mode)
    print(pf, pc, {o: round(float((modo(a, f0, pf, h, c0, pc, w, o) != r).mean()) * 100, 2) for o in ('asc', 'desc')})
    def primero(tolera):   # voto por celdas tocadas, primer valor en alcanzar el máximo
        s = np.zeros((h, w), 'u1')
        for i in range(h):
            y0, y1 = f0 + i * pf, f0 + (i + 1) * pf
            for j in range(w):
                x0, x1 = c0 + j * pc, c0 + (j + 1) * pc
                q = {}; mejor, mv = 0, 0
                for yy in range(int(np.floor(y0 + tolera)), int(np.ceil(y1 - tolera))):
                    for xx in range(int(np.floor(x0 + tolera)), int(np.ceil(x1 - tolera))):
                        v = a[yy, xx]
                        if v == 0: continue
                        g = (min(y1, yy + 1) - max(y0, yy)) * (min(x1, xx + 1) - max(x0, xx))
                        q[v] = q.get(v, 0) + g
                        if q[v] > mv + 1e-9: mv, mejor = q[v], v
                s[i, j] = mejor
        return s
    print('   primero en llegar, con peso', round(float((primero(1e-9) != r).mean()) * 100, 2))
