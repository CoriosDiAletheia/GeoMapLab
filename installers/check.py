"""Installs every version with its one-file installer and checks that it really works on this computer.

    python installers/check.py [version ...]

For each version: run the installer, run its tests, open it, and make a map with public data. Used by GitHub Actions on Windows, macOS and Linux.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIN, MAC = os.name == 'nt', sys.platform == 'darwin'
KEY = 'notarealkey0123456789abcdef012345'


def run(cmd, **kw):
    t = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)
    return r, round(time.time() - t)


def install(version, where):
    d = ROOT / 'dist' / version
    env = {**os.environ, 'GML_SILENT': '1', 'GML_DIR': str(where)}
    if WIN:
        cmd = ['cmd', '/c', str(d / f'GeoMapLab-{version}-Windows.cmd')]
    elif MAC:
        with zipfile.ZipFile(d / f'GeoMapLab-{version}-macOS.zip') as z:
            z.extractall(where.parent)
        cmd = ['sh', str(where.parent / f'GeoMapLab-{version}.command')]
    else:
        cmd = ['sh', str(d / f'GeoMapLab-{version}-Linux.sh')]
    r, s = run(cmd, env=env, timeout=1500)
    print(f'[{version}] installer: {"ok" if r.returncode == 0 else "FAILED"} in {s} s')
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    return where / '.venv' / ('Scripts/python.exe' if WIN else 'bin/python')


def tests(version, where, py):
    folder = next((f for f in ('pruebas', 'tests') if (where / f).is_dir()), None)
    if not folder:
        return print(f'[{version}] tests: this version never had any')
    cmd = [str(py), '-W', 'ignore', '-m', 'unittest', 'discover', '-s', folder] + (['-t', '.'] if folder == 'pruebas' else [])
    r, s = run(cmd, cwd=where, timeout=900, env={**os.environ, 'PYTHONUTF8': '1'})
    last = [x for x in r.stderr.strip().splitlines() if x][-3:]
    print(f'[{version}] tests: {" ".join(last)} ({s} s)')
    if r.returncode:
        raise SystemExit(r.stderr[-6000:])


def call(path, body=None, port=46120):
    q = urllib.request.Request(f'http://127.0.0.1:{port}/api/{path}', None if body is None else json.dumps(body).encode(), {'X-GeoMapLab': '1', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(q, timeout=300) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {'http': e.code, **json.loads(e.read() or b'{}')}


def browser_version(version, where, py):
    results = where.parent / 'results'
    results.mkdir(exist_ok=True)
    log = open(where.parent / 'app.log', 'w', encoding='utf-8')
    p = subprocess.Popen([str(py), '-W', 'ignore', 'iniciar.pyw', '--sin-ventana'], cwd=where, stdout=log, stderr=log, env={**os.environ, 'PYTHONUTF8': '1', 'GML_SERVICIO_CLAVES': 'GeoMapLab-check'})   # never the real key of whoever runs this
    try:
        for _ in range(120):
            try:
                e = call('estado')
                break
            except OSError:
                time.sleep(1)
                if p.poll() is not None:
                    raise SystemExit(f'it closed: {(where.parent / "app.log").read_text(encoding="utf-8")}')
        else:
            raise SystemExit('it did not open in two minutes')
        assert e['version'] == version and e['config']['idioma'] == 'en', e['config']
        assert e['catalogo'][0]['nombre'] == 'Satellite mosaic', e['catalogo'][0]
        assert 'token' not in json.dumps(e) and len(e['catalogo']) == (59 if version == '1.3.0' else 51)
        call('config', {'resultados': str(results)})
        k = call('claves/guardar', {'proveedor': 'opentopography', 'valor': KEY})
        assert k[0]['puesta'] and KEY not in json.dumps(k) + json.dumps(call('estado')), k
        print(f'[{version}] key: {k[0]["donde"]}')
        t = call('claves/probar', {'proveedor': 'opentopography'})
        assert t.get('http') == 400 and KEY not in t['error'], t
        assert not call('claves/borrar', {'proveedor': 'opentopography'})[0]['puesta']
        leaks = [str(f) for f in where.rglob('*') if f.is_file() and '.venv' not in f.parts and f.stat().st_size < 5e6 and KEY.encode() in f.read_bytes()]
        assert not leaks, leaks
        a = call('areas', {'tipo': 'circulo', 'centro': [19.513, -103.62], 'radio_m': 1500, 'nombre': 'Colima volcano'})
        call('generar', {'area': a['id'], 'claves': ['sombra', 'pendiente', 'drenaje', 'cobertura'], 'opciones': {}})
        start = time.time()
        while (j := call('trabajo'))['estado'] == 'activo' and time.time() - start < 600:
            time.sleep(1)
        done = (j.get('resultado') or {})
        made = sorted(results.rglob('1_graphics/*.png'))
        print(f'[{version}] maps: {j["estado"]} {len(made)} of 4 in {round(time.time() - start)} s {j["error"]} {done.get("fallos")}')
        if len(made) != 4:
            print(*(f'--- {f.name}\n{f.read_text(encoding="utf-8", errors="replace")[-3000:]}' for f in (where / 'datos').glob('*.log')), sep='\n')
        assert j['estado'] == 'listo' and len(made) == 4 and any('ELEVATION' in f.name for f in made), j
        call('reporte', {'area': a['id'], 'opciones': {'distancias_m': [1000], 'mapas': True}})
        start, stages = time.time(), {}
        while (j := call('trabajo'))['estado'] == 'activo' and time.time() - start < 900:
            stages[j['texto']] = stages.get(j['texto'], 0) + 1
            time.sleep(1)
        slow = max(stages, key=stages.get, default='')
        html, pdf = list(results.rglob('4_reports/*/report.html')), list(results.rglob('4_reports/*/report.pdf'))
        print(f'[{version}] report: {j["estado"]} in {round(time.time() - start)} s {j["error"]} html {len(html)} pdf {len(pdf)}; longest: {slow} ({stages.get(slow)} s)')
        assert j['estado'] == 'listo' and html and '<html lang="en">' in html[0].read_text(encoding='utf-8')
        browser = subprocess.run([str(py), '-c', 'from motor.sistema import navegador; print(navegador() or "")'], cwd=where, capture_output=True, text=True).stdout.strip()
        assert pdf or not browser, f'there is a browser ({browser}) but no PDF'
        page = urllib.request.urlopen('http://127.0.0.1:46120/idioma.js', timeout=30).read().decode()
        assert '"idioma": "en"' in page
    finally:
        p.kill()
        p.wait()
        log.close()
        shutil.rmtree(results, ignore_errors=True)


GUI = r'''
import os, sys
sys.path.insert(0, os.getcwd())
import keyring
from keyring.backend import KeyringBackend
class Memory(KeyringBackend):
    priority = 9
    d = {}
    def get_password(self, s, u): return self.d.get((s, u))
    def set_password(self, s, u, p): self.d[s, u] = p
    def delete_password(self, s, u): self.d.pop((s, u))
keyring.set_keyring(Memory())
import ui
from tkinter import ttk
app = ui.GeoMapLabApp()
app.update()
def walk(w):
    yield w
    for c in w.winfo_children(): yield from walk(c)
tabs = 0
for w in list(walk(app)):
    if isinstance(w, ttk.Notebook):
        for i in range(len(w.tabs())): w.select(i); app.update(); tabs += 1
app.api_var.set(sys.argv[1]); app.save_key_var.set(True); app._save_current_config()
import api_keys
from pathlib import Path
assert api_keys.load() == sys.argv[1]
for f in Path.home().glob('.geomaplab_*.json'): assert sys.argv[1] not in f.read_text(encoding='utf-8'), f
app.save_key_var.set(False); app._save_current_config(); assert api_keys.load() == ''
print('tabs', tabs)
app.destroy()
import inspect, generation, dem, numpy as np, rasterio
from rasterio.transform import from_bounds
def fake(region, key, kind, path):
    y, x = np.mgrid[0:120, 0:120]; z = 1500 + 900 * np.exp(-((x - 60) ** 2 + (y - 50) ** 2) / 1200)
    with rasterio.open(path, 'w', driver='GTiff', width=120, height=120, count=1, dtype='float32', crs='EPSG:4326', nodata=-9999, transform=from_bounds(region['west'], region['south'], region['east'], region['north'], 120, 120)) as d: d.write(z.astype('f4'), 1)
    return True, None
dem._una_descarga = fake
try: from constants import MAP_TYPES
except ImportError: from config import MAP_TYPES
kinds = [m for m in MAP_TYPES if 'PyVista' not in m and 'orthophoto' not in m.lower()]
r = generation.generar_todo('X' * 20, 'Colima volcano, 19.5125, -103.6175\nNevado de Colima, 19.5631, -103.6083', 'Auto', kinds, sys.argv[2], 3, 8, 600, 1.0, None, None)
print('products', len(r[4]), 'of', len(kinds), 'failures', r[5])
assert len(r[4]) >= len(kinds) and not r[5]
'''


def tk_version(version, where, py):
    with tempfile.TemporaryDirectory() as home:
        f = Path(home) / 'gui.py'
        f.write_text(GUI, encoding='utf-8')
        env = {**os.environ, 'PYTHONUTF8': '1', 'HOME': home, 'USERPROFILE': home, 'PUBLIC': home, 'MPLBACKEND': 'Agg'}
        cmd = [str(py), '-W', 'ignore', str(f), KEY, str(Path(home) / 'out')]
        if not WIN and not MAC and not os.environ.get('DISPLAY'):
            cmd = ['xvfb-run', '-a', *cmd]
        r, s = run(cmd, cwd=where, env=env, timeout=600)
        print(f'[{version}] window and maps: {" | ".join(r.stdout.strip().splitlines()[-2:])} ({s} s)')
        if r.returncode:
            raise SystemExit(r.stdout[-2000:] + r.stderr[-5000:])


def check(version):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        where = Path(t).resolve() / f'GeoMapLab {version}'            # with a space on purpose
        py = install(version, where)
        tests(version, where, py)
        (browser_version if (where / 'iniciar.pyw').exists() else tk_version)(version, where, py)
        r, _ = run([str(py), str(where / 'shortcuts.py'), '--remove', '--yes'])
        print(f'[{version}] icons removed: {r.stdout.strip().splitlines()[:2]}')
        assert r.returncode == 0, r.stderr


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    for v in sys.argv[1:] or sorted(p.name for p in (ROOT / 'dist').iterdir() if p.is_dir()):
        check(v)
    print('Everything works on this computer.')
