"""El catálogo ligero, los límites de resolución y la convivencia entre portero y taller."""
import http.client, json, math, subprocess, sys, time, unittest
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from motor import catalogo as C


def area(km, lat=19.4, lon=-103.7):
    mx, my = C.metros_grado(lat)
    a, b = km * 500 / mx, km * 500 / my
    return {'id': 'x', 'nombre': 'x', 'medidas': {'caja': [lon - a, lat - b, lon + a, lat + b]}}


class Limites(unittest.TestCase):
    todas = [c['clave'] for c in C.CATALOGO]

    def test_minimo_siempre_se_puede_usar(self):
        for km in (.05, 1.5, 12, 100, 400, 1500):
            for libre in (5e3, 3e5, None):
                p = {x['clave']: x for x in C.plan(area(km), self.todas, {'res_todas': 1e-6}, libre)}
                q = {x['clave']: x for x in C.plan(area(km), self.todas, {'res': {k: v['p_min'] for k, v in p.items()}}, libre)}
                for k, x in q.items():
                    self.assertEqual(x['p'], p[k]['p'], k); self.assertEqual(x['bloquea'], bool(C.falta(k, area(km), {})))      # solo se bloquea si falta un dato, nunca por la finura
                    self.assertFalse(any('Pediste' in a for a in x['avisos']), (k, x['avisos']))
                    self.assertTrue(any('Pediste' in a for a in p[k]['avisos']), (k, km))
                    n = x['w'] * x['h']
                    if min(x['w'], x['h']) > 16:
                        if k in C.PESADOS: self.assertLessEqual(n, C.MAX_STL if k == 'stl' else C.MAX_GLOBAL, (k, km))
                        if x['p'] < x['nativa'] * .999: self.assertLessEqual(n, C.MAX_AFINADO)

    def test_un_poco_mas_grueso_no_se_toca(self):
        for x in C.plan(area(30), self.todas, {'res_todas': 77}):
            if x['p_min'] <= 77: self.assertEqual(x['p'], 77, x['clave'])

    def test_todos_los_mapas_admiten_su_dato_en_zonas_chicas(self):
        for x in C.plan(area(3), self.todas, {}):
            self.assertLessEqual(x['p_min'], x['nativa'], x['clave']); self.assertEqual(x['p_dato'], x['nativa'])

    def test_coincide_con_la_rejilla_real(self):
        from motor.rejilla import Rejilla
        a = area(40)
        for x in C.plan(a, ['sombra', 'ndvi'], {'res_todas': 25}):
            r = Rejilla(*C.caja_zona(a, {}), x['p'])
            self.assertLessEqual(abs(r.w - x['w']), 1); self.assertLessEqual(abs(r.h - x['h']), 1)

    def test_entradas_malas(self):
        for o in ({'res_todas': 'abc'}, {'res_todas': -3}, {'res_todas': 2e5}, {'margen_m': -1}):
            with self.assertRaises(ValueError):
                C.plan(area(2), ['ndvi'], o)

    def test_listas_al_dia(self):
        from motor import aptitud, productos as P
        self.assertEqual(C.CULTIVOS, list(aptitud.CULTIVOS)); self.assertEqual(set(P.FORMULAS), set(C.INDICES))
        for k in self.todas:
            self.assertTrue(k in C.INDICES or k in C.COLOR_S2 or k in C.SUELO or hasattr(P.Generador, 'p_' + k), k)


class Portero(unittest.TestCase):
    def test_no_carga_lo_pesado(self):
        r = subprocess.run([sys.executable, '-c', 'import sys, motor.portero; print([m for m in ("numpy", "scipy", "rasterio", "shapely", "numba", "requests", "PIL", "pyproj") if m in sys.modules])'], cwd=RAIZ, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), '[]', r.stderr[-400:])

    def test_puente_de_la_ficha_del_sitio(self):
        """El mapa pide volcanes, elevación y cobertura por aquí. Estuvo roto en la 1.2.0 y la 1.2.1 sin que ninguna prueba lo notara."""
        import io, urllib.parse, urllib.error, email.message
        from unittest import mock
        from motor import portero as S
        vistos = []
        def abre(_, r, timeout=0):
            vistos.append((r.full_url, r.get_header('Range')))
            if 'falta' in r.full_url: raise urllib.error.HTTPError(r.full_url, 404, 'no', email.message.Message(), None)
            if 'sinred' in r.full_url: raise OSError('sin red')
            m = email.message.Message(); m['Content-Type'] = 'image/tiff'
            if r.get_header('Range'): m['Content-Range'] = 'bytes 0-3/99'
            x = io.BytesIO(b'hola'); x.headers, x.status = m, 206 if r.get_header('Range') else 200
            return x
        s = S.arrancar(0)
        try:
            def pide(u, r=None):
                h = http.client.HTTPConnection('127.0.0.1', s.server_port, timeout=20); q = urllib.parse.quote(u, safe='')
                h.request('GET', '/proxy?' + (f'r={urllib.parse.quote(r, safe="")}&' if r else '') + 'u=' + q); x = h.getresponse(); b = x.read(); h.close()
                return x.status, b, x.getheader('X-Content-Range')
            with mock.patch('urllib.request.OpenerDirector.open', abre):
                b = 'https://copernicus-dem-30m.s3.amazonaws.com/'
                self.assertEqual(pide(b + 'a.tif', 'bytes=0-3'), (200, b'hola', 'bytes 0-3/99')); self.assertEqual(vistos[-1], (b + 'a.tif', 'bytes=0-3'))
                self.assertEqual(pide(b + 'a.tif?x=1&y=2')[:2], (200, b'hola')); self.assertEqual(vistos[-1][0], b + 'a.tif?x=1&y=2')
                self.assertEqual(pide(b + 'falta.tif')[0], 404); self.assertEqual(pide(b + 'sinred.tif')[0], 502)
                n = len(vistos)
                for malo in ('https://ejemplo.com/a', 'http://copernicus-dem-30m.s3.amazonaws.com/a', 'https://copernicus-dem-30m.s3.amazonaws.com:8443/a'): self.assertEqual(pide(malo)[0], 403)
                self.assertEqual(len(vistos), n)
        finally:
            s.shutdown(); s.server_close()

    def test_abre_usa_y_cierra_el_taller(self):
        from motor import portero as S
        antes, S.REPOSO = S.REPOSO, 1
        s = S.arrancar(0)
        try:
            def pide(ruta, cuerpo=None, **cab):
                h = http.client.HTTPConnection('127.0.0.1', s.server_port, timeout=60)
                h.request('GET' if cuerpo is None else 'POST', ruta, None if cuerpo is None else json.dumps(cuerpo), {'X-GeoMapLab': '1', **cab})
                r = h.getresponse(); b = r.read(); h.close()
                return r.status, json.loads(b)
            self.assertEqual(pide('/api/latido'), (200, {'ok': True})); self.assertFalse(S.TALLER.vivo)
            c, v = pide('/api/areas/vista', {'tipo': 'circulo', 'centro': [19, -104], 'radio_m': 1000})
            self.assertEqual(c, 200); self.assertAlmostEqual(v['medidas']['area_m2'] / math.pi / 1e6, 1, 2); self.assertTrue(S.TALLER.vivo)
            self.assertEqual(pide('/api/areas/vista', {'tipo': 'circulo', 'centro': [19, -104], 'radio_m': 0})[0], 400)
            self.assertEqual(pide('/api/nada')[0], 404)
            self.assertEqual(pide('/api/latido', Host='malo.com')[0], 403); self.assertEqual(pide('/api/cancelar', {}, Origin='https://malo.com')[0], 403)
            h = http.client.HTTPConnection('127.0.0.1', S.TALLER.puerto); h.request('GET', '/trabajo'); self.assertEqual(h.getresponse().status, 403); h.close()   # sin la clave nadie más usa el taller
            t = time.time()
            while S.TALLER.vivo and time.time() - t < 20: time.sleep(.5)
            self.assertFalse(S.TALLER.vivo, 'el taller sigue abierto sin nada que hacer')
            self.assertEqual(pide('/api/areas/vista', {'tipo': 'circulo', 'centro': [19, -104], 'radio_m': 50})[0], 200)      # y vuelve a abrir solo
            S.TALLER.trabajo = {'id': 'x', 'estado': 'activo'}; S.TALLER.p.kill(); S.TALLER.p.wait()
            self.assertEqual(pide('/api/trabajo')[1]['estado'], 'error')                                                    # si se cae, se avisa
        finally:
            S.REPOSO = antes; S.TALLER.cerrar(); s.shutdown(); s.server_close()


if __name__ == '__main__':
    unittest.main()
