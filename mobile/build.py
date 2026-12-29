"""Arma la app móvil: la página y el motor de versions/<versión> con la capa móvil encima.

    python mobile/build.py              deja todo en mobile/build/www
    python mobile/build.py --ligera     además prepara la APK de menos de 30 MB
    python mobile/build.py --rapido     solo rehace la página y el motor, no las librerías

Android lo copia a sus recursos (android/) y iOS también (ios/). Las librerías se bajan de Pyodide y se comprueba su huella.
"""
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

M = Path(__file__).resolve().parent
RAIZ = M.parent
VERSION = json.loads((M / 'version.json').read_text(encoding='utf-8'))
V = RAIZ / 'versions' / VERSION['motor']
B, W, PZ = M / 'build', M / 'build' / 'www', M / 'build' / 'piezas'
P = json.loads((M / 'tools' / 'piezas.json').read_text(encoding='utf-8'))


def cambia(texto, *pares):
    """Cada cambio tiene que encontrar su texto exactamente una vez: si la versión de escritorio cambia, aquí se nota."""
    for a, b in pares:
        if texto.count(a) != 1:
            raise SystemExit(f'build.py: «{a[:70]}» aparece {texto.count(a)} veces')
        texto = texto.replace(a, b)
    return texto


def bajar():
    PZ.mkdir(parents=True, exist_ok=True)
    huellas = json.loads((M / 'tools' / 'huellas.json').read_text())
    lock = PZ / 'pyodide-lock.json'
    if not lock.exists():
        urllib.request.urlretrieve(P['origen'] + lock.name, lock)
    pk = json.loads(lock.read_text(encoding='utf-8'))['packages']
    for f in [*P['nucleo'], *(pk[n]['file_name'] for n in P['base'] + P['calculo'])]:
        d = PZ / f
        if not d.exists():
            print('bajando', f)
            urllib.request.urlretrieve(P['origen'] + f, d)
        if hashlib.sha256(d.read_bytes()).hexdigest() != huellas[f]:
            raise SystemExit(f'{f}: la huella no coincide')


def idiomas():
    es = json.loads((M / 'textos.json').read_text(encoding='utf-8'))
    en = json.loads((V / 'locales' / 'en.json').read_text(encoding='utf-8')) | es
    return {'en': en, 'es': {}}


def motor(dics):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted((V / 'motor').glob('*.py')):
            z.writestr(f'gml/motor/{f.name}', f.read_bytes())
        for f in sorted((M / 'engine').glob('*.py')):
            z.writestr(f'gml/motor/{f.name}', f.read_bytes())
        z.writestr('gml/locales/en.json', json.dumps(dics['en'], ensure_ascii=False))
        for f in (V / 'web' / 'fonts').glob('*.ttf'):
            z.writestr(f'gml/web/fonts/{f.name}', f.read_bytes())
        z.writestr('gml/datos/cache/.nada', b'')
    (B / 'motor.zip').write_bytes(b.getvalue())


def pagina(dics):
    shutil.copytree(V / 'web', W, dirs_exist_ok=True, ignore=shutil.ignore_patterns('*.ico', 'idioma.js'))
    shutil.copytree(M / 'web', W, dirs_exist_ok=True)
    base = (V / 'web' / 'js' / 'idioma.js').read_text(encoding='utf-8')
    for k, d in dics.items():
        t = json.dumps({'idioma': k, 'dic': d, 'version': VERSION['version']}, ensure_ascii=False).replace('<', '\\u003c')
        (W / f'idioma.{k}.js').write_text(f'const I18N = {t};\n{base}', encoding='utf-8')
    from importlib import util
    s = util.spec_from_file_location('cambios', M / 'tools' / 'cambios.py')
    c = util.module_from_spec(s)
    s.loader.exec_module(c)
    for ruta, pares in c.CAMBIOS.items():
        f = W / ruta
        f.write_text(cambia(f.read_text(encoding='utf-8'), *pares), encoding='utf-8', newline='\n')


def ligera():
    """Copia para la APK de menos de 30 MB: sin infraestructura y con las librerías en XZ."""
    import lzma
    from concurrent.futures import ThreadPoolExecutor
    d = B / 'www-ligera'
    shutil.copytree(W, d, dirs_exist_ok=True, ignore=shutil.ignore_patterns('infra.bin', 'base.zip', 'calculo.zip', 'motor.zip'))
    with ThreadPoolExecutor(3) as ex:                                 # lzma suelta el candado de Python: van a la vez
        list(ex.map(lambda n: (d / 'py' / f'{n}.zip.xz').write_bytes(lzma.compress((W / 'py' / f'{n}.zip').read_bytes(), preset=6)), ('base', 'calculo', 'motor')))
    print('ligera:', sum(f.stat().st_size for f in d.rglob('*') if f.is_file()) / 1e6, 'MB')


def main():
    B.mkdir(exist_ok=True)
    dics = idiomas()
    motor(dics)
    pagina(dics)
    if (B / 'infra.bin').exists() and (not (W / 'infra.bin').exists() or (W / 'infra.bin').stat().st_mtime != (B / 'infra.bin').stat().st_mtime):
        shutil.copy2(B / 'infra.bin', W / 'infra.bin')
    rapido = '--rapido' in sys.argv and (W / 'py' / 'calculo.zip').exists()
    if not rapido:
        bajar()
        (W / 'py').mkdir(exist_ok=True)
        for f in P['nucleo']:
            shutil.copy2(PZ / f, W / 'py' / f)
    subprocess.run(['node', str(M / 'tools' / 'compilar.mjs'), str(PZ), str(W / 'py'), str(B / 'motor.zip'), *(['--rapido'] if rapido else [])], check=True)
    subprocess.run(['node', str(M / 'tools' / 'estado.mjs'), str(PZ), str(B / 'motor.zip'), str(W)], check=True)
    if '--ligera' in sys.argv:
        ligera()
    print('listo:', sum(f.stat().st_size for f in W.rglob('*') if f.is_file()) // 1000000, 'MB en', W.relative_to(RAIZ))


if __name__ == '__main__':
    main()
