/* Prepara las librerías de Python para el teléfono: quita lo que no se usa, compila a .pyc (en el teléfono compilar tardaría cada vez)
   y las junta en paquetes: base.zip (interfaz), calculo.zip (mapas) y motor.zip (el código de GeoMapLab).   node tools/compilar.mjs CARPETA_PYODIDE SALIDA MOTOR.zip */
import fs from 'fs';
import path from 'path';
import { pathToFileURL } from 'url';
const [piezas, salida, motor] = process.argv.slice(2, 5).map(p => path.resolve(p));
const P = JSON.parse(fs.readFileSync(new URL('./piezas.json', import.meta.url))), LOCK = JSON.parse(fs.readFileSync(path.join(piezas, 'pyodide-lock.json'))).packages;
const { loadPyodide } = await import(pathToFileURL(path.join(piezas, 'pyodide.mjs')).href);
const py = await loadPyodide({ indexURL: piezas + path.sep });
const lee = p => new Uint8Array(fs.readFileSync(p));
const grupos = ['base', 'calculo'].some(g => !fs.existsSync(path.join(salida, g + '.zip'))) || !process.argv.includes('--rapido') ? ['base', 'calculo', 'motor'] : ['motor'];
for (const grupo of grupos.filter(g => P[g])) {
  for (const n of P[grupo]) py.unpackArchive(lee(path.join(piezas, LOCK[n].file_name)), 'wheel', { extractDir: `/${grupo}/lib/python3.14/site-packages` });
}
py.unpackArchive(lee(motor), 'zip', { extractDir: '/motor' });
py.globals.set('GRUPOS', py.toPy(grupos));
const r = py.runPython(`
import compileall, os, re, shutil, zipfile, pathlib
FUERA = re.compile(r'(^|/)(tests?|testing/tests|_pyinstaller|include|docs?|benchmarks|__pycache__)(/|$)|/scipy/(stats|signal|io|datasets|cluster|odr|integrate|differentiate|fftpack|misc)/|/numpy/(distutils|random/(lib|_examples)|typing/tests)/|/PIL/(ImageTk|ImageQt|ImageShow|_tkinter_finder|_imagingtk).*|\\.(pyi|pyx|pxd|c|h|cpp|hpp|a|lib|f90|md|rst)$|/cacert\\.pem$|/gdal_data/(ecw_cs|nitf_|esri_State|default\\.rsc)|dist-info/(?!METADATA$)')
# rasterio trae copias idénticas de lo que ya traen pyproj y shapely: se quedan esas y js/obrero.js pone enlaces
IGUALES = [('rasterio/proj_data/proj.db', 'pyproj/proj_dir/share/proj/proj.db'), ('rasterio.libs/libproj.so', 'pyproj.libs/libproj.so'), ('rasterio.libs/libgeos.so', 'shapely.libs/libgeos.so'), ('rasterio.libs/libgeos_c.so', 'shapely.libs/libgeos_c.so')]
if 'calculo' in GRUPOS:
    for a, b in IGUALES:
        a, b = pathlib.Path('/calculo/lib/python3.14/site-packages/' + a), pathlib.Path('/base/lib/python3.14/site-packages/' + b)
        assert a.read_bytes() == b.read_bytes(), f'{a} ya no es igual a {b}'
        a.unlink()
sale = []
for g in GRUPOS:
    raiz = pathlib.Path('/' + g)
    for f in sorted(raiz.rglob('*'), reverse=True):
        s = f.as_posix()
        if f.is_file() and FUERA.search(s) and not s.endswith(('numpy/_core/tests/_natype.py',)):
            f.unlink()
        elif f.is_dir() and not any(f.iterdir()):
            f.rmdir()
    malos = compileall.compile_dir(str(raiz), quiet=1, legacy=True, force=True, optimize=0 if g == 'motor' else 2, stripdir=str(raiz), maxlevels=30, invalidation_mode=__import__('py_compile').PycInvalidationMode.UNCHECKED_HASH)
    for f in raiz.rglob('*.py'):
        if f.with_suffix('.pyc').exists():
            f.unlink()
    n = 0
    with zipfile.ZipFile(f'/{g}.zip', 'w') as z:                      # sin comprimir: la APK ya comprime, y así el teléfono los abre más rápido
        for f in sorted(raiz.rglob('*')):
            if f.is_file():
                i = zipfile.ZipInfo(f.relative_to(raiz).as_posix(), (2026, 1, 1, 0, 0, 0))
                z.writestr(i, f.read_bytes())
                n += 1
    sale.append(f'{g}: {n} archivos, {os.path.getsize(f"/{g}.zip") / 1e6:.1f} MB, compilado {bool(malos)}')
'\\n'.join(sale)
`);
console.log(r);
fs.mkdirSync(salida, { recursive: true });
for (const g of grupos) fs.writeFileSync(path.join(salida, g + '.zip'), py.FS.readFile(`/${g}.zip`));
