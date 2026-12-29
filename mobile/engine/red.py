"""Red del motor en el teléfono: la forma de «requests» sobre el puente nativo, que sí puede hablar con cualquier servidor."""
from __future__ import annotations
import base64
import json
import struct
import time
import urllib.parse

import gml_js


class RequestException(OSError):
    pass


class ConnectionError(RequestException):
    pass


class Timeout(RequestException):
    pass


class Cabeceras(dict):
    def get(self, k, d=None):
        return super().get(k.lower(), d)

    def __getitem__(self, k):
        return super().__getitem__(k.lower())


class Respuesta:
    def __init__(self, url, codigo, cuerpo=b'', cabeceras=None):
        self.url, self.status_code, self.content, self.headers = url, codigo, cuerpo, Cabeceras(cabeceras or {})

    ok = property(lambda s: s.status_code < 400)
    text = property(lambda s: s.content.decode('utf-8', 'replace'))

    def json(self):
        return json.loads(self.content)

    def iter_content(self, n=1 << 20):
        m = memoryview(self.content)
        for i in range(0, len(m), n):
            yield m[i:i + n]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RequestException(f'{self.status_code}')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


_listas: dict[str, Respuesta] = {}                                    # pedidas por adelantado, se usan una vez
REINTENTA = (429, 500, 502, 503, 504)


def direccion(url, params=None):
    if not params:
        return url
    p = [(k, x) for k, v in (params.items() if isinstance(params, dict) else params) for x in (v if isinstance(v, (list, tuple)) else [v]) if x is not None]
    return url + ('&' if '?' in url else '?') + urllib.parse.urlencode(p)


def _una(metodo, url, cabeceras, cuerpo, segundos):
    d = {'m': metodo, 'u': url, 'c': cabeceras, 's': segundos}
    if cuerpo is not None:
        d['b'] = base64.b64encode(cuerpo).decode()
    r = gml_js.pedir(json.dumps(d))
    b = r.cuerpo.to_bytes() if r.cuerpo else b''
    x = Respuesta(url, r.estado, b, {'content-type': r.tipo or '', 'content-range': r.rango or '', 'content-length': str(len(b))})
    return x


def pedir(metodo, url, *, params=None, headers=None, json=None, data=None, timeout=60, reintentos=4, **_):
    u = direccion(url, params)
    if metodo == 'GET' and not headers and u in _listas:
        return _listas.pop(u)
    c = {k: str(v) for k, v in (headers or {}).items() if k.lower() != 'user-agent'}
    cuerpo = None
    if json is not None:
        cuerpo, c['Content-Type'] = _json(json), 'application/json'
    elif data is not None:
        cuerpo, c['Content-Type'] = data if isinstance(data, bytes) else urllib.parse.urlencode(data).encode(), 'application/x-www-form-urlencoded'
    s = max(timeout) if isinstance(timeout, tuple) else timeout
    for i in range(reintentos):
        r = _una(metodo, u, c, cuerpo, s)
        if r.status_code and r.status_code not in REINTENTA or i == reintentos - 1:
            break
        if gml_js.cancelado():
            break
        time.sleep(.8 * 2 ** i)
    if not r.status_code:
        raise ConnectionError(f"{u.split('/')[2]}: sin respuesta")
    return r


def _json(v):
    return json.dumps(v).encode()


def obtener(url, **k):
    return pedir('GET', url, reintentos=1, **k)


class Sesion:
    def __init__(self):
        self.headers = {}

    def get(self, url, **k):
        return pedir('GET', url, **k)

    def post(self, url, **k):
        return pedir('POST', url, **k)

    def head(self, url, allow_redirects=True, **k):
        return pedir('HEAD', url, **k)


SESION = Sesion()


# ---------------------------------------------------------------- varias a la vez
def lote(piezas, segundos=40):
    """piezas: [(url, desde, hasta incluido)] o (url, None, None). Las baja la parte nativa en paralelo. Devuelve [(código, bytes, total)]."""
    r = []
    for i in range(0, len(piezas), 96):
        us, filas = {}, []
        for u, a, b in piezas[i:i + 96]:
            filas.append([us.setdefault(u, len(us)), -1 if a is None else a, -1 if b is None else b])
        d = gml_js.lote(json.dumps({'u': list(us), 'p': filas, 's': segundos})).to_bytes()
        o = 0
        for _ in filas:
            cod, n, total = struct.unpack_from('>iiq', d, o)
            o += 16
            r.append((cod, d[o:o + n], total))
            o += n
    return r


def adelantar(pedidos):
    """GET completos que se van a necesitar enseguida: [(url, params)]."""
    us = [u for u in dict.fromkeys(direccion(u, p) for u, p in pedidos) if u not in _listas]
    if len(us) < 2:
        return
    if len(_listas) > 400:
        _listas.clear()
    for u, (cod, b, _) in zip(us, lote([(u, None, None) for u in us], 90)):
        if cod == 200:                                                # lo que falló se vuelve a pedir solo, con sus reintentos
            _listas[u] = Respuesta(u, cod, b)
