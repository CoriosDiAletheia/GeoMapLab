"""Prueba cog.py en la computadora contra GDAL, con archivos reales de cada fuente."""
import sys, types, time
from pathlib import Path
import numpy as np, requests
from concurrent.futures import ThreadPoolExecutor
M = Path(__file__).resolve().parent.parent
pk = types.ModuleType('motor'); pk.__path__ = [str(M / 'engine')]; sys.modules['motor'] = pk
red = types.ModuleType('motor.red'); red.time = time; red.gml_js = types.SimpleNamespace(cancelado=lambda: False)
S = requests.Session()
def una(p):
    r = S.get(p[0], headers={'Range': f'bytes={p[1]}-{p[2]}', 'Accept-Encoding': 'identity'}, timeout=30)
    if r.status_code not in (200, 206): print('   ', r.status_code, p)
    t = r.headers.get('Content-Range', '').rsplit('/', 1)[-1]
    return r.status_code, r.content, int(t) if t.isdigit() else len(r.content)
red.lote = lambda ps, s=40: list(ThreadPoolExecutor(8).map(una, ps)); pk.red = red; sys.modules['motor.red'] = red
from motor import cog
import rasterio
from rasterio.windows import Window
for u, w in [('https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_110W_20Nv1_4_2021.tif', Window(25000, 1800, 300, 300))]:
    try:
        c = cog.Cog(u); q = c.niveles[0]
        print(u[-40:], q.w, q.h, q.tw, q.th, 'comp', q.comp, 'pred', q.pred, q.dtype, 'niveles', len(c.niveles), c.nodata, q.off[:2])
        a = cog.Vista(c).read(1, window=w)
        with rasterio.open(u) as d: print('igual a GDAL:', np.array_equal(a, d.read(1, window=w)), d.transform == c.transform, d.crs == c.crs)
    except Exception as e:
        import traceback; traceback.print_exc()
