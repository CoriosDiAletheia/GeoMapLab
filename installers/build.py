"""Builds the one-file installers of every version. Standard library only.

    python installers/build.py                 every version, into dist/
    python installers/build.py 1.2.2 0.6       only those

Each version gets: a .cmd for Windows, a .zip with a .command for macOS, a .sh for Linux and a .zip with the source code.
The same input always gives the same files: dates and permissions inside are fixed.
"""
import base64
import gzip
import hashlib
import io
import json
import re
import sys
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = 'CoriosDiAletheia/GeoMapLab'
PINS = json.loads((HERE / 'pins.json').read_text(encoding='utf-8'))
SKIP = {'datos', 'Resultados', '__pycache__', '.venv', 'vendor', '.pytest_cache'}
DATE = (2026, 12, 24, 12, 0, 0)
STAMP = 1798113600


def files(version):
    """{path inside the program: bytes}. The shared pieces travel with every version."""
    base = ROOT / 'versions' / version
    r = {p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob('*')) if p.is_file() and not SKIP & set(p.relative_to(base).parts) and p.suffix != '.pyc'}
    r['shortcuts.py'] = (HERE / 'shortcuts.py').read_bytes()
    r['LICENSE'] = (ROOT / 'LICENSE').read_bytes()
    for k, v in r.items():                                            # text files always with Unix line endings, whatever git did
        if Path(k).suffix in ('.py', '.pyw', '.js', '.css', '.html', '.json', '.txt', '.md', '.tex', '.svg') or k == 'LICENSE':
            r[k] = v.replace(b'\r\n', b'\n')
    return dict(sorted(r.items()))


def as_zip(content, prefix='', executable=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n, d in content.items():
            i = zipfile.ZipInfo(prefix + n, DATE)
            i.create_system, i.compress_type = 3, zipfile.ZIP_DEFLATED
            i.external_attr = (0o100755 if n in executable else 0o100644) << 16
            z.writestr(i, d)
    return b.getvalue()


def as_tgz(content):
    t = io.BytesIO()
    with tarfile.open(fileobj=t, mode='w', format=tarfile.USTAR_FORMAT) as f:
        for n, d in content.items():
            i = tarfile.TarInfo(n)
            i.size, i.mtime, i.mode = len(d), STAMP, 0o644
            f.addfile(i, io.BytesIO(d))
    b = io.BytesIO()
    with gzip.GzipFile(fileobj=b, mode='wb', compresslevel=9, mtime=STAMP) as g:
        g.write(t.getvalue())
    return b.getvalue()


def lines(data, width=100, prefix=''):
    t = base64.b64encode(data).decode()
    return '\n'.join(prefix + t[i:i + width] for i in range(0, len(t), width))


def fill(template, values):
    t = (HERE / template).read_text(encoding='utf-8').replace('\r\n', '\n')
    for k, v in values.items():
        t = t.replace(f'@{k}@', v)
    left = re.findall(r'@[A-Z_][\w-]*@', t)
    if left:
        raise SystemExit(f'{template}: nothing to put in {left}')
    return t


def windows(version, content):
    z = as_zip(content)
    ps = fill('windows.ps1.in', {'VERSION': version, 'REPO': REPO, 'PY_VERSION': PINS['python'], 'SHA_ZIP': hashlib.sha256(z).hexdigest()})
    ps.encode('ascii')                                                # the console may use any code page
    head = f'''@echo off
rem GeoMapLab {version} - Integrity Research Program - GPL-3.0 - https://github.com/{REPO}
rem Double-click this file. It installs GeoMapLab for your user, adds an icon and opens it.
setlocal
title GeoMapLab {version}
set "GML_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:GML_SELF);$a=$t.IndexOf('::'+'SCRIPT'+'::')+10;$b=$t.LastIndexOf('::'+'PROGRAM'+'::');& ([ScriptBlock]::Create(($t.Substring($a,$b-$a) -replace '(?m)^::','')))"
exit /b %errorlevel%
::SCRIPT::
'''
    t = head + '\n'.join('::' + x for x in ps.rstrip('\n').split('\n')) + '\n::PROGRAM::\n' + lines(z, prefix='::') + '\n'
    return t.replace('\n', '\r\n').encode('ascii')


def unix(version, content):
    z = as_tgz(content)
    uv = PINS['uv']
    t = fill('unix.sh.in', {'VERSION': version, 'REPO': REPO, 'UV_VERSION': uv['version'], 'SHA_TGZ': hashlib.sha256(z).hexdigest(), 'APPLE_CHIP': 'yes' if 'numba' in (ROOT / 'versions' / version / 'requirements.txt').read_text(encoding='utf-8') else 'no', **{f'SHA_{k}': v for k, v in uv['sha256'].items()}})
    return (t.rstrip('\n') + '\n' + lines(z) + '\n').encode('ascii')


def build(version, out):
    c = files(version)
    out.mkdir(parents=True, exist_ok=True)
    sh = unix(version, c)
    name = f'GeoMapLab-{version}'
    made = {f'{name}-Windows.cmd': windows(version, c), f'{name}-macOS.zip': as_zip({f'{name}.command': sh}, executable=(f'{name}.command',)), f'{name}-Linux.sh': sh, f'{name}-source.zip': as_zip(c, prefix=f'{name}/')}
    for n, d in made.items():
        (out / n).write_bytes(d)
    (out / f'{name}-SHA256.txt').write_text(''.join(f'{hashlib.sha256(d).hexdigest()}  {n}\n' for n, d in made.items()), encoding='ascii', newline='\n')
    print(version, len(c), 'files:', ', '.join(f'{n} {len(d) / 1e6:.1f} MB' for n, d in made.items()))


if __name__ == '__main__':
    every = sorted(p.parent.name for p in (ROOT / 'versions').glob('*/geomaplab.json'))
    for v in sys.argv[1:] or every:
        if v not in every:
            raise SystemExit(f'{v} is not one of {every}')
        build(v, ROOT / 'dist' / v)
