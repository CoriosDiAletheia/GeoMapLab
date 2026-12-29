"""Compara los mapas del motor móvil con los de escritorio, píxel por píxel.   python comparar.py grupo_movil grupo_escritorio"""
import json, sys, warnings
from pathlib import Path
import numpy as np, rasterio
warnings.simplefilter('ignore')
B = Path(__file__).resolve().parent.parent / 'build'
def carga(d):
    r = {}
    for i in d.glob('*/3_data/index.json'):
        for p in json.loads(i.read_text(encoding='utf-8')):
            r.setdefault(p['clave'], (i.parent.parent, p))
    return r
malos = 0
for g in sys.argv[1:]:
    a, b = carga(B / f'sitio_{g}' / 'resultados'), carga(B / f'escritorio_{g}' / 'res')
    for k in b:
        if k not in a:
            print(f'{k:14} FALTA en el móvil'); malos += 1; continue
        (da, pa), (db, pb) = a[k], b[k]
        t = [f"{k:14} {pa['px']} {'=' if pa['px'] == pb['px'] else pb['px']}"]
        for suf in ('_values.tif', '_color.tif'):
            fa, fb = (next((d / x for x in p['archivos'] if x.endswith(suf)), None) for d, p in ((da, pa), (db, pb)))
            if not fa or not fb: continue
            with rasterio.open(fa) as x, rasterio.open(fb) as y:
                if x.shape != y.shape: t.append(f'{suf} tamaños {x.shape} {y.shape}'); malos += 1; continue
                u, v = (q.read(masked=True).astype('f8').filled(np.nan) for q in (x, y))
            d = np.abs(u - v); esc = np.nanpercentile(v, 98) - np.nanpercentile(v, 2) or 1
            hueco = float((np.isfinite(u) != np.isfinite(v)).mean() * 100)
            p99, mx = (np.nanpercentile(d, 99), np.nanmax(d)) if np.isfinite(d).any() else (np.nan, np.nan)
            mal = hueco > .5 or not p99 / esc < .01
            malos += mal
            t.append(f"{suf[1:7]}: dif. máx {mx:.4g}, p99 {p99:.4g} ({100 * p99 / esc:.3f} % del rango), huecos {hueco:.2f} %{'  <<<' if mal else ''}")
        igual = pa['texto'] == pb['texto']
        t.append('texto igual' if igual else f"\n    M: {pa['texto'][:260]}\n    E: {pb['texto'][:260]}")
        if pa['stats'] != pb['stats']:
            t.append('cifras: ' + '; '.join(f"{q}: {pa['stats'].get(q)} / {w}" for q, w in pb['stats'].items() if pa['stats'].get(q) != w)[:300])
        print(' | '.join(t))
print('DIFERENCIAS:', malos)
