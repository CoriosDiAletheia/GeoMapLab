"""Hace en la computadora lo que en el teléfono hace la parte nativa: así la app móvil se prueba en un navegador.

    python mobile/tools/servidor.py [puerto]      sirve mobile/build/www en http://127.0.0.1:46200
"""
import base64
import http.server
import json
import mimetypes
import os
import shutil
import struct
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

M = Path(__file__).resolve().parent.parent
WWW, SITIO = M / 'build' / 'www', Path(os.environ.get('GML_SITIO') or M / 'build' / 'sitio')
RAICES = {'datos': SITIO / 'datos', 'resultados': SITIO / 'resultados'}
for d in RAICES.values():
    d.mkdir(parents=True, exist_ok=True)
S = requests.Session()
S.mount('https://', HTTPAdapter(pool_connections=16, pool_maxsize=32))
S.headers['User-Agent'] = 'GeoMapLab-mobile'
EX = ThreadPoolExecutor(12)
E = {'cancelado': False, 'hechos': {}, 'error': '', 'claves': {}, 'bajado': 0, 'peticiones': 0}
C = threading.Condition()
mimetypes.add_type('text/javascript', '.mjs')
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('application/wasm', '.wasm')


def dentro(raiz, ruta):
    b = RAICES[raiz].resolve()
    p = (b / ruta).resolve()
    if p != b and b not in p.parents:
        raise PermissionError
    return p


def pide(m, u, h, cuerpo, s):
    try:
        r = S.request(m, u, headers={'Accept-Encoding': 'identity', **h}, data=cuerpo, timeout=(10, s))
        E['bajado'] += len(r.content)
        E['peticiones'] += 1
        if os.environ.get('GML_LOG') and len(r.content) > 200000:
            print(round(len(r.content) / 1e6, 1), h.get('Range', ''), u.split('?')[0][-60:], flush=True)
        return r
    except requests.RequestException:
        return None


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def da(self, b, tipo='application/octet-stream', cod=200, **h):
        self.send_response(cod)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in h.items():
            self.send_header(k.replace('_', '-'), v)
        self.end_headers()
        self.wfile.write(b)

    def js(self, v):
        self.da(json.dumps(v).encode(), 'application/json')

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/_n/escribir':
            p = dentro(q['raiz'], q['ruta'])
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, 'wb' if q['inicio'] else 'ab') as f:
                f.write(base64.b64decode(q['b64']))
        elif self.path == '/_n/clave':
            E['claves'][q['k']] = q['v']
        elif self.path == '/_n/cancelar':
            E['cancelado'] = q['si']
        if 'n' in q:
            with C:
                E['hechos'][q['papel']] = q['n']
                C.notify_all()
        self.js({'ok': True})

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True))
        try:
            if u.path.startswith('/_n/'):
                return getattr(self, 'n_' + u.path[4:])(q)
            if u.path == '/proxy':
                s, r = u.query, None
                if s.startswith('r='):
                    r, s = s[2:].split('&', 1)
                x = pide('GET', urllib.parse.unquote(s[2:]), {'Range': urllib.parse.unquote(r)} if r else {}, None, 60)
                if x is None or x.status_code not in (200, 206):
                    return self.js_error(502 if x is None else x.status_code)
                return self.da(x.content, x.headers.get('Content-Type', ''), **({'X_Content_Range': x.headers['Content-Range']} if 'Content-Range' in x.headers else {}))
            p = dentro('resultados', urllib.parse.unquote(u.path[12:])) if u.path.startswith('/resultados/') else WWW / urllib.parse.unquote(u.path.lstrip('/') or 'index.html')
            self.da(p.read_bytes(), mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
        except (FileNotFoundError, IsADirectoryError):
            self.js_error(404)
        except PermissionError:
            self.js_error(403)
        except ConnectionError:
            pass

    def js_error(self, c):
        self.da(b'{"error":"x"}', 'application/json', c)

    def n_info(self, q):
        E['hechos'][q.get('papel', '')] = 0
        E['cancelado'] = False
        self.js({'plataforma': 'prueba', 'memoria_mb': float(os.environ.get('GML_MEMORIA', 6000)), 'disco': shutil.disk_usage(SITIO).total, 'version': 'dev', 'idioma': os.environ.get('GML_IDIOMA_MOVIL', 'es')})

    def n_espera(self, q):
        time.sleep(int(q['ms']) / 1000)
        self.da(b'')

    def n_libre(self, q):
        self.js(shutil.disk_usage(SITIO).free)

    def n_cancelado(self, q):
        self.js(E['cancelado'])

    def n_cuenta(self, q):
        self.js({k: E[k] for k in ('bajado', 'peticiones')})

    def n_clave(self, q):
        if q['que'] == 'borrar':
            E['claves'].pop(q['k'], None)
        self.js(E['claves'].get(q['k'], ''))

    def n_sincronizar(self, q):
        with C:
            ok = C.wait_for(lambda: E['hechos'].get(q['papel'], 0) >= int(q['n']), 30)
        self.js({'error': E['error'] or ('' if ok else 'tiempo')})

    def n_lista(self, q):
        b = RAICES[q['raiz']]
        self.js([[p.relative_to(b).as_posix(), -1 if p.is_dir() else p.stat().st_size, int(p.stat().st_mtime * 1000)] for p in b.rglob('*')])

    def n_leer(self, q):
        self.da(dentro(q['raiz'], q['ruta']).read_bytes())

    def n_orden(self, q):
        p = dentro(q['raiz'], q['ruta'])
        if q['que'] == 'carpeta':
            p.mkdir(parents=True, exist_ok=True)
        elif q['que'] == 'borrar' and p.exists():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        elif q['que'] == 'mover':
            os.replace(p, dentro(q['raiz'], q['a']))
        self.da(b'')

    def n_red(self, q):
        d = json.loads(q['q'])
        r = pide(d['m'], d['u'], d['c'], base64.b64decode(d['b']) if 'b' in d else None, d['s'])
        self.da(b'', X_Estado='0') if r is None else self.da(r.content, X_Estado=str(r.status_code), X_Tipo=r.headers.get('Content-Type', ''), X_Rango=r.headers.get('Content-Range', ''))

    def n_lote(self, q):
        d = json.loads(q['q'])

        def una(p):
            i, a, b = p
            r = pide('GET', d['u'][i], {'Range': f'bytes={a}-{b}'} if a >= 0 else {}, None, d['s'])
            if r is None:
                return struct.pack('>iiq', 0, 0, 0)
            t = r.headers.get('Content-Range', '').rsplit('/', 1)[-1]
            return struct.pack('>iiq', r.status_code, len(r.content), int(t) if t.isdigit() else len(r.content)) + r.content
        self.da(b''.join(EX.map(una, d['p'])))

    def n_paquete(self, q):
        with open(WWW / 'infra.bin', 'rb') as f:
            f.seek(int(q['a']))
            self.da(f.read(int(q['b']) - int(q['a']) + 1))


if __name__ == '__main__':
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 46200
    print(f'http://127.0.0.1:{p}', flush=True)
    http.server.ThreadingHTTPServer(('127.0.0.1', p), H).serve_forever()
