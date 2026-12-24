"""Public edition: language, API keys and OpenTopography. No network and no real keychain: both are simulated."""
import http.server
import io
import json
import os
import re
import threading
import unittest
import urllib.parse
from pathlib import Path

import keyring
import numpy as np
from keyring.backend import KeyringBackend

from motor import claves, idioma

RAIZ = Path(__file__).resolve().parent.parent
CLAVE = 'abcdef0123456789abcdef0123456789'


class Memoria(KeyringBackend):
    priority = 9

    def __init__(self):
        super().__init__()
        self.d = {}

    def get_password(self, s, u):
        return self.d.get((s, u))

    def set_password(self, s, u, p):
        self.d[s, u] = p

    def delete_password(self, s, u):
        del self.d[s, u]


class ConLlavero(unittest.TestCase):
    def setUp(self):
        self.antes, self.k = keyring.get_keyring(), Memoria()
        keyring.set_keyring(self.k)
        self.entorno = os.environ.pop('OPENTOPOGRAPHY_API_KEY', None)

    def tearDown(self):
        keyring.set_keyring(self.antes)
        os.environ.pop('OPENTOPOGRAPHY_API_KEY', None)
        claves._de_sesion.clear()
        if self.entorno:
            os.environ['OPENTOPOGRAPHY_API_KEY'] = self.entorno


class Idioma(unittest.TestCase):
    def tearDown(self):
        idioma.fijar('es')

    def test_ingles_de_fabrica(self):
        antes = os.environ.pop('GML_IDIOMA', None)
        try:
            cfg = RAIZ / 'datos' / 'config.json'
            if not cfg.exists():
                self.assertEqual(idioma.elegido(), 'en')
            os.environ['GML_IDIOMA'] = 'xx'
            self.assertEqual(idioma.elegido(), 'en')
        finally:
            os.environ.pop('GML_IDIOMA', None)
            if antes:
                os.environ['GML_IDIOMA'] = antes

    def test_traduce_y_coloca(self):
        idioma.fijar('en')
        self.assertEqual(idioma.i18n('Área {0}', 3), 'Area 3')
        self.assertEqual(idioma.i18n(' {0} por píxel.', '5 m'), ' 5 m per pixel.')
        self.assertEqual(idioma.i18n('algo que no está'), 'algo que no está')
        self.assertEqual(idioma.tipo('naturaleza', 'Puerto'), 'Mountain pass')
        self.assertEqual(idioma.tipo('maritimo', 'Puerto'), 'Harbor')
        idioma.fijar('es')
        self.assertEqual(idioma.i18n('Área {0}', 3), 'Área 3')

    def test_todo_lo_visible_tiene_traduccion(self):
        """Cada i18n('…') del código está en el diccionario, y ninguna traducción pierde un valor."""
        d = json.loads((RAIZ / 'locales' / 'en.json').read_text(encoding='utf-8'))
        for k, v in d.items():
            self.assertEqual(sorted(re.findall(r'(?<!\{)\{\d+\}', k)), sorted(re.findall(r'(?<!\{)\{\d+\}', v)), k)
        import ast
        for p in [*(RAIZ / 'motor').glob('*.py'), RAIZ / 'iniciar.pyw']:
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'i18n' and n.args and isinstance(n.args[0], ast.Constant):
                    t = n.args[0].value.strip()
                    self.assertTrue(not t or t in d, f'{p.name}:{n.lineno} {t[:80]}')


class Claves(ConLlavero):
    def test_guarda_en_el_llavero_y_no_la_muestra(self):
        e = claves.guardar('opentopography', f'  {CLAVE} ')
        self.assertEqual(self.k.d, {(claves.SERVICIO, 'opentopography'): CLAVE})
        self.assertEqual(claves.leer('opentopography'), CLAVE)
        self.assertTrue(e[0]['puesta'])
        self.assertNotIn(CLAVE[-6:], json.dumps(e))
        for p in (RAIZ / 'datos').glob('*.json'):
            self.assertNotIn(CLAVE, p.read_text(encoding='utf-8', errors='replace'))
        self.assertFalse(claves.borrar('opentopography')[0]['puesta'])
        self.assertEqual(self.k.d, {})

    def test_por_la_interfaz(self):
        """El mismo camino que usa la página: guardar, consultar el estado y borrar."""
        try:
            from motor.portero import hacer, obtener
        except ImportError:                                           # la 1.1.0 tiene un solo servidor
            from motor.servidor import api_get as obtener, api_post as hacer
        self.assertTrue(hacer('claves/guardar', {'proveedor': 'opentopography', 'valor': CLAVE})[0]['puesta'])
        e = json.dumps(obtener('estado', {}), default=str)
        self.assertNotIn(CLAVE, e)
        self.assertNotIn('token', e)
        self.assertTrue(obtener('claves', {})[0]['puesta'])
        self.assertFalse(hacer('claves/borrar', {'proveedor': 'opentopography'})[0]['puesta'])
        with self.assertRaises(ValueError):
            hacer('claves/guardar', {'proveedor': 'opentopography', 'valor': 'mala clave'})

    def test_sin_llavero_solo_dura_la_sesion(self):
        from keyring.backends import fail
        keyring.set_keyring(fail.Keyring())
        e = claves.guardar('opentopography', CLAVE)
        self.assertTrue(e[0]['puesta'] and not e[0]['boveda'] and not e[0]['fija'])
        self.assertEqual(claves.leer('opentopography'), CLAVE)
        self.assertFalse(claves.borrar('opentopography')[0]['puesta'])
        self.assertNotIn('OPENTOPOGRAPHY_API_KEY', os.environ)

    def test_rechaza_lo_que_no_es_una_clave(self):
        for x in ('', 'corta', 'con espacios dentro 123', 'https://sitio/?API_Key=abc', None):
            with self.assertRaises(ValueError):
                claves.guardar('opentopography', x)
        with self.assertRaises(ValueError):
            claves.guardar('otro', CLAVE)

    def test_los_errores_no_la_enseñan(self):
        claves.guardar('opentopography', CLAVE)
        t = claves.ocultar(f'fallo en https://x/API?south=1&API_Key={CLAVE}&w=2 y otra vez {CLAVE}')
        self.assertNotIn(CLAVE, t)
        self.assertIn('south=1', t)


class Servicio(http.server.BaseHTTPRequestHandler):
    pedidos = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        self.pedidos.append((u.path, q))
        cod, b = 200, b''
        if q.get('API_Key') != CLAVE:
            cod, b = 401, b'<error>Not a valid API Key</error>'
        elif q.get('demtype') == 'EU_DTM':
            cod = 204
        elif u.path.endswith('globaldem'):
            import rasterio
            from rasterio.transform import from_bounds
            o, s, e, n = (float(q[k]) for k in ('west', 'south', 'east', 'north'))
            w, h = max(2, round((e - o) * 3600)), max(2, round((n - s) * 3600))
            z = (np.linspace(o, e, w)[None] + 104) * 1000 + np.linspace(n, s, h)[:, None] * 100
            m = io.BytesIO()
            with rasterio.open(m, 'w', driver='GTiff', width=w, height=h, count=1, dtype='float32', crs='EPSG:4326', nodata=-32768, transform=from_bounds(o, s, e, n, w, h)) as d:
                d.write(z.astype('f4'), 1)
            b = m.getvalue()
        else:
            b = b'{}'
        self.send_response(cod)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class OpenTopography(ConLlavero):
    def setUp(self):
        super().setUp()
        from motor import opentopo
        self.o = opentopo
        self.s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Servicio)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.base, opentopo.BASE = opentopo.BASE, f'http://127.0.0.1:{self.s.server_port}/API/'
        Servicio.pedidos.clear()
        self.archivos = []

    def tearDown(self):
        self.o.BASE = self.base
        self.s.shutdown()
        self.s.server_close()
        from motor import rejilla
        rejilla.cerrar_archivos()
        for a in self.archivos:
            Path(a).unlink(missing_ok=True)
        super().tearDown()

    def test_lee_el_relieve(self):
        from rasterio.windows import Window

        from motor.rejilla import Rejilla
        claves.guardar('opentopography', CLAVE)
        g = Rejilla(-103.64, 19.49, -103.60, 19.53, 30)
        a = self.o.preparar('NASADEM', g.caja)
        self.archivos.append(a)
        z = self.o.elevacion(g, Window(0, 0, g.w, g.h), a, 30)
        self.assertEqual(z.shape, (g.h, g.w))
        x = g.oeste + (np.arange(g.w) + .5) * g.px
        y = g.norte - (np.arange(g.h) + .5) * g.py
        self.assertLess(np.nanmax(np.abs(z - ((x[None] + 104) * 1000 + y[:, None] * 100))), .6)
        self.assertEqual(Servicio.pedidos[0][1]['demtype'], 'NASADEM')
        n = len(Servicio.pedidos)
        self.o.preparar('NASADEM', g.caja)
        self.assertEqual(len(Servicio.pedidos), n, 'la misma zona no se vuelve a descargar')

    def test_sin_clave_con_clave_mala_y_sin_cobertura(self):
        with self.assertRaisesRegex(RuntimeError, 'Ajustes'):
            self.o.preparar('NASADEM', (-103.64, 19.49, -103.60, 19.53))
        self.assertEqual(Servicio.pedidos, [], 'sin clave no se llama al servicio')
        claves.guardar('opentopography', 'x' * 32)
        with self.assertRaises(RuntimeError) as e:
            self.o.preparar('NASADEM', (-103.64, 19.49, -103.60, 19.53))
        self.assertNotIn('x' * 32, str(e.exception))
        claves.guardar('opentopography', CLAVE)
        with self.assertRaisesRegex(RuntimeError, 'no cubre'):
            self.o.preparar('EU_DTM', (-103.64, 19.49, -103.60, 19.53))

    def test_zona_demasiado_grande(self):
        claves.guardar('opentopography', CLAVE)
        with self.assertRaisesRegex(RuntimeError, '25,000'):
            self.o.preparar('USGS10m', (-110, 30, -105, 35))
        self.assertEqual(Servicio.pedidos, [])

    def test_sin_red_no_enseña_la_clave(self):
        claves.guardar('opentopography', CLAVE)
        self.o.BASE = 'http://127.0.0.1:9/API/'
        with self.assertRaises(RuntimeError) as e:
            self.o.preparar('NASADEM', (-103.64, 19.49, -103.60, 19.53))
        self.assertNotIn(CLAVE, str(e.exception))
        self.assertIsNone(e.exception.__cause__)



class ServidorCaido(unittest.TestCase):
    """Un servidor que acepta la conexión y nunca contesta no debe detener un reporte."""

    def test_se_nota_pronto(self):
        import socket
        import time
        from motor import fuentes as F
        with socket.create_server(('127.0.0.1', 0)) as mudo:
            t = time.time()
            self.assertFalse(F.contesta(f'http://127.0.0.1:{mudo.getsockname()[1]}/x', 1))
            self.assertLess(time.time() - t, 6)

    def test_chelsa_avisa_sin_esperar(self):
        from motor import fuentes as F
        antes = F.contesta
        F.contesta = lambda u, segundos=8: False
        try:
            with self.assertRaisesRegex(RuntimeError, 'CHELSA'):
                F.chelsa(None, None, 'bio12')
        finally:
            F.contesta = antes

    def _con_servidor(self, cuelga):
        """Lee «lluvia» de un servidor local que deja colgadas las peticiones que diga cuelga(número). Devuelve (valor o error, segundos)."""
        import http.server
        import tempfile
        import threading
        import time
        from pathlib import Path
        import rasterio
        from rasterio.transform import from_bounds
        from rasterio.windows import Window
        from motor import fuentes as F
        from motor import rejilla as RJ
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'a.tif'
            with rasterio.open(f, 'w', driver='GTiff', width=512, height=512, count=1, dtype='uint16', crs='EPSG:4326', tiled=True, blockxsize=128, blockysize=128, transform=from_bounds(-105, 18, -102, 21, 512, 512)) as o:
                o.write(np.full((512, 512), 11370, 'u2'), 1)
            datos = f.read_bytes()
        fin, n, llave = threading.Event(), [0], threading.Lock()

        class M(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def do_GET(self, cuerpo=True):
                with llave:
                    n[0] += 1
                    k = n[0]
                if cuelga(k):
                    fin.wait(30)
                    self.close_connection = True
                    return
                r = self.headers.get('Range')
                a, z = (int(x) if x else len(datos) - 1 for x in r[6:].split('-')) if r else (0, len(datos) - 1)
                z = min(z, len(datos) - 1)
                self.send_response(206 if r else 200)
                self.send_header('Content-Length', str(z - a + 1))
                self.send_header('Accept-Ranges', 'bytes')
                if r:
                    self.send_header('Content-Range', f'bytes {a}-{z}/{len(datos)}')
                self.end_headers()
                if cuerpo:
                    self.wfile.write(datos[a:z + 1])

            def do_HEAD(self):
                self.do_GET(False)
        s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), M)
        s.daemon_threads = True
        s.handle_error = lambda *a: None                              # los que cuelgan se cortan a propósito
        threading.Thread(target=s.serve_forever, daemon=True).start()
        antes, prisa, lugar = F.CHELSA, dict(RJ.PRISA), f'127.0.0.1:{s.server_port}'
        F.CHELSA = f'http://{lugar}/'
        RJ.IMPACIENTES.add(lugar)
        RJ.PRISA.update(GDAL_HTTP_CONNECTTIMEOUT='1', GDAL_HTTP_TIMEOUT='1', GDAL_HTTP_MAX_RETRY='3')
        t = time.time()
        try:
            r = RJ.Rejilla(-103.65, 19.48, -103.59, 19.54, 1000)
            try:
                x = float(np.nanmean(F.chelsa(r, Window(0, 0, r.w, r.h), 'bio12')))
            except RuntimeError as e:
                x = str(e)
            return x, time.time() - t
        finally:
            fin.set()
            F.CHELSA = antes
            RJ.PRISA.clear()
            RJ.PRISA.update(prisa)
            RJ.IMPACIENTES.discard(lugar)
            s.shutdown()
            s.server_close()

    def test_lee_aunque_cuelgue_una_de_cada_dos(self):
        x, s = self._con_servidor(lambda k: k > 6 and k % 2)
        self.assertAlmostEqual(x, 1137, places=3)
        self.assertLess(s, 30)

    def test_contesta_y_luego_se_cuelga(self):
        x, s = self._con_servidor(lambda k: k > 7)
        self.assertIn('CHELSA', str(x))
        self.assertLess(s, 30)


if __name__ == '__main__':
    unittest.main()
