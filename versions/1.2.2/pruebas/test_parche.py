"""Versión 1.2.1: descargas en disco, PNG por franjas, importación de áreas y mensajes claros. Todo sin internet."""
import http.server, json, os, subprocess, sys, tempfile, threading, unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import numpy as np
import rasterio
from PIL import Image
from motor import areas as A, catalogo as C, fuentes as F, nucleo as N, png, productos as P, rejilla as RJ, temporal as T


class Origen(http.server.BaseHTTPRequestHandler):
    """Hace de servidor remoto y cuenta lo que se le pide."""
    protocol_version, dato, pedidos, falla = 'HTTP/1.1', b'', [], 0

    def log_message(self, *a): pass

    def do_GET(self):
        c = type(self)
        if self.path.startswith('/nada'):
            self.send_response(404); self.send_header('Content-Length', '0'); self.end_headers(); return
        a, b = map(int, self.headers['Range'].removeprefix('bytes=').split('-')); b = min(b, len(c.dato) - 1)
        c.pedidos.append((a, b))
        self.send_response(206); self.send_header('Content-Range', f'bytes {a}-{b}/{len(c.dato)}'); self.send_header('Content-Length', str(b - a + 1)); self.end_headers()
        self.wfile.write(c.dato[a:b + 1])


_APARTE = """
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass
    def do_GET(self):
        x = open(sys.argv[1], 'rb').read(); a, b = map(int, self.headers['Range'][6:].split('-')); b = min(b, len(x) - 1)
        self.send_response(206); self.send_header('Content-Range', f'bytes {a}-{b}/{len(x)}'); self.send_header('Content-Length', str(b - a + 1)); self.end_headers(); self.wfile.write(x[a:b + 1])
s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); print(s.server_port, flush=True); s.serve_forever()
"""


@contextmanager
def aparte(ruta):
    """Servidor remoto en otro proceso, como en la vida real: GDAL puede leer con el candado de Python tomado."""
    p = subprocess.Popen([sys.executable, '-c', _APARTE, str(ruta)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try: yield f'http://127.0.0.1:{int(p.stdout.readline())}/'
    finally: p.kill(); p.wait(); p.stdout.close()


class EnDisco(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Origen); cls.s.handle_error = lambda *_: None; threading.Thread(target=cls.s.serve_forever, daemon=True).start()
        cls.u = f'http://127.0.0.1:{cls.s.server_port}/'

    @classmethod
    def tearDownClass(cls): cls.s.shutdown(); cls.s.server_close()

    def setUp(self): Origen.pedidos = []; Origen.dato = np.random.default_rng(3).integers(0, 256, 700_001, 'u1').tobytes()

    def test_rangos_exactos_y_una_sola_descarga(self):
        with self.almacen() as al:
            k = 'x'; al.alta(k, self.u + 'x.tif')
            for a, b in ((0, 10), (65530, 65541), (5, 5), (300_000, 480_000), (699_990, 900_000), (0, None)):
                self.assertEqual(al.rango(k, a, b)[1], Origen.dato[a:None if b is None else b + 1])
            n = len(Origen.pedidos); al.rango(k, 0, None); self.assertEqual(len(Origen.pedidos), n)
            self.assertEqual(sum(b - a + 1 for a, b in Origen.pedidos), len(Origen.dato), 'cada byte se baja una vez')
            self.assertEqual(al.ruta.stat().st_size, len(Origen.dato))

    def test_muchos_hilos(self):
        with self.almacen() as al:
            k = 'x'; al.alta(k, self.u + 'x.tif'); mal = []
            def lee(i):
                r = np.random.default_rng(i)
                for _ in range(40):
                    a = int(r.integers(0, 690_000)); b = a + int(r.integers(0, 150_000))
                    if al.rango(k, a, b)[1] != Origen.dato[a:b + 1]: mal.append((a, b))
            h = [threading.Thread(target=lee, args=(i,)) for i in range(12)]; [x.start() for x in h]; [x.join() for x in h]
            self.assertEqual(mal, []); self.assertEqual(sum(b - a + 1 for a, b in Origen.pedidos), len(Origen.dato))

    @contextmanager
    def almacen(self):
        with tempfile.TemporaryDirectory() as d:
            al = T.Almacen(Path(d))
            try: yield al
            finally: al.cerrar()

    def test_no_existe(self):
        with self.almacen() as al:
            al.alta('n', self.u + 'nada.tif'); al.alta('f', self.u + 'nada.tif?sig=vieja')
            for k in 'nf':
                with self.assertRaises(FileNotFoundError): al.rango(k, 0, 10)

    def test_misma_direccion_aunque_cambie_la_firma(self):
        with T.corrida() as al:
            self.assertEqual(al.direccion('https://x.blob.core.windows.net/a.tif?sig=1'), al.direccion('https://x.blob.core.windows.net/a.tif?sig=2'))

    def test_gdal_lee_igual_por_el_almacen(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d) / 'a.tif'; a = np.random.default_rng(5).integers(0, 4000, (900, 1100), 'u2')
            with rasterio.open(r, 'w', driver='GTiff', width=1100, height=900, count=1, dtype='uint16', tiled=True, blockxsize=256, blockysize=256, compress='deflate') as q: q.write(a, 1)
            with aparte(r) as u, T.corrida() as al:
                with rasterio.open(al.direccion(u + 'a.tif')) as q: np.testing.assert_array_equal(q.read(1), a)
                self.assertGreater(sum(p.stat().st_size for p in al.dir.iterdir()), 1000); c = al.dir
            self.assertFalse(c.exists(), 'el descargador soltó sus archivos'); self.assertIsNone(T.actual)

    def test_gdal_con_el_candado_tomado(self):
        """Las reducciones guardadas al final del archivo se leen sin soltar el candado de Python: con el servidor en el mismo proceso se quedaba trabado."""
        import time
        from rasterio.enums import Resampling
        with tempfile.TemporaryDirectory() as d:
            r = Path(d) / 'b.tif'; a = np.random.default_rng(7).integers(0, 60000, (1500, 1500), 'u2')
            with rasterio.open(r, 'w', driver='GTiff', width=1500, height=1500, count=1, dtype='uint16', tiled=True, blockxsize=256, blockysize=256) as q: q.write(a, 1)
            with rasterio.open(r, 'r+') as q: q.build_overviews([2, 4, 8], Resampling.nearest)
            t = time.time()
            with aparte(r) as u, T.corrida() as al, rasterio.open(al.direccion(u + 'b.tif')) as q: self.assertEqual(q.overviews(1), [2, 4, 8])
            self.assertLess(time.time() - t, 15)
        self.assertEqual(os.environ['VSI_CACHE'], 'FALSE')

    def test_se_borra_aunque_falle_o_se_cancele(self):
        for e in (ValueError, N.Cancelado, MemoryError):
            v = []
            def fn(t): v.append(T.actual.dir); T.actual.anexar(b'123'); raise e()
            with self.assertRaises(e): N.correr_con_temporal(None, fn)
            self.assertFalse(v[0].exists())

    def test_limpia_lo_que_dejo_un_proceso_muerto(self):
        T.BASE.mkdir(parents=True, exist_ok=True)
        muerta, viva = T.BASE / 'corrida_999999999_ab', T.BASE / f'corrida_{os.getpid()}_cd'
        for d in (muerta, viva): d.mkdir(exist_ok=True); (d / 'descargas.bin').write_bytes(b'x')
        with tempfile.TemporaryDirectory() as c, tempfile.TemporaryDirectory() as r, mock.patch.object(T, 'CACHE', Path(c)), mock.patch.object(T, 'carpeta_resultados', lambda: Path(r)):
            (Path(c) / 'esri' / '9').mkdir(parents=True); (Path(c) / 'inegi_capas.json').write_text('[]'); (Path(c) / 'suelo_x.tif').write_text('')
            t = Path(r) / 'Área' / '.gml_999999999_aa'; t.mkdir(parents=True); (Path(r) / 'Área' / '1_graphics').mkdir()
            T.limpiar()
            self.assertEqual([p.name for p in Path(c).iterdir()], ['inegi_capas.json']); self.assertEqual([p.name for p in (Path(r) / 'Área').iterdir()], ['1_graphics'])
        self.assertFalse(muerta.exists()); self.assertTrue(viva.exists()); T.borrar(viva)


class Png(unittest.TestCase):
    def test_identico_y_reducido(self):
        with tempfile.TemporaryDirectory() as d:
            for nb, w, h, q in ((3, 1301, 1100, 3), (4, 530, 513, 1), (3, 5, 3, 1)):
                a = np.random.default_rng(nb).integers(0, 256, (h, w, nb), 'u1'); a[: h // 2] //= 40
                r, p = Path(d) / 'a.tif', Path(d) / 'a.png'
                with rasterio.open(r, 'w', driver='GTiff', width=w, height=h, count=nb, dtype='uint8') as t: t.write(a.transpose(2, 0, 1))
                with rasterio.open(r) as t: m = png.escribir(t, list(range(1, nb + 1)), p, reducir=q)
                with Image.open(p) as i: i.verify()
                with Image.open(p) as i: np.testing.assert_array_equal(np.asarray(i), a)
                if nb == 3:
                    H, W = h // q, w // q; e = a[:H * q, :W * q].reshape(H, q, W, q, nb).mean((1, 3)); self.assertLessEqual(np.abs(m - e).max(), .5001)

    def test_mapa_enorme_usa_el_escritor_por_franjas(self):
        self.assertNotIn('rasterio.shutil', (RAIZ / 'motor/productos.py').read_text(encoding='utf-8'))


class Importar(unittest.TestCase):
    P3 = [[19.4, -103.9], [19.4, -103.8], [19.5, -103.8]]

    def test_tablas(self):
        for t in ('19.40,-103.90\n19.40,-103.80\n19.50,-103.80', 'punto,lat,lon\nP1,19.40,-103.90\nP2,19.40,-103.80\nP3,19.50,-103.80\n', 'id;latitud;longitud\n1;19,40;-103,90\n2;19,40;-103,80\n3;19,50;-103,80',
                  'lon,lat\n-103.9,19.4\n-103.8,19.4\n-103.8,19.5', '-103.9,19.4\n-103.8,19.4\n-103.8,19.5', '1,19.4,-103.9\n2,19.4,-103.8\n3,19.5,-103.8', 'P1 19.4 -103.9\nP2 19.4 -103.8\nP3 19.5 -103.8',
                  '\ufeffNombre,X,Y,Nota\n"Pozo 7, norte",-103.9,19.4,a\nb,-103.8,19.4,\nc,-103.8,19.5,', 'A7,19.4,-103.9,1200\nA8,19.4,-103.8,1210\nA9,19.5,-103.8,1190'):
            self.assertEqual(A.puntos_csv(t), self.P3, t)
        self.assertEqual(A.puntos_csv('-87.5,20.5\n-87.4,20.5\n-87.4,20.6')[0], [20.5, -87.5], 'Quintana Roo: la longitud también cabe como latitud')
        self.assertEqual(A.puntos_csv('-33.4,-70.6\n-33.5,-70.6\n-33.5,-70.7')[0], [-33.4, -70.6])

    def test_tablas_malas(self):
        for t, m in (('', 'vacío'), ('hola\nadios', 'columnas'), ('x,y\n341000,2145000\n342000,2145000\n342000,2146000', 'UTM'), ('lat,lon\n19.4,-103.9\n19.5,\n', 'Renglón 3')):
            with self.assertRaisesRegex(ValueError, m): A.puntos_csv(t)

    def _gj(self, crs=None):
        d = {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'properties': {'name': 'z'}, 'geometry': {'type': 'Polygon', 'coordinates': [[[616000, 2145000, 5], [617000, 2145000, 5], [617000, 2146000, 5], [616000, 2145000, 5]]]}}]}
        return json.dumps({**d, **({'crs': {'type': 'name', 'properties': {'name': crs}}} if crs else {})})

    def test_utm(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(A, '_ARCH', Path(d) / 'areas.json'):
            with self.assertRaisesRegex(ValueError, 'UTM'): A.importar('a.geojson', self._gj())
            self.assertEqual(A.listar(), [], 'lo que no sirve no se guarda')
            a = A.importar('a.geojson', self._gj('urn:ogc:def:crs:EPSG::32613'))[0]
            self.assertAlmostEqual(a['medidas']['centro'][0], 19.4, 1); self.assertAlmostEqual(a['medidas']['centro'][1], -103.9, 1); self.assertAlmostEqual(a['medidas']['area_m2'], 5e5, delta=1500)

    def test_una_danada_no_esconde_las_demas(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(A, '_ARCH', Path(d) / 'areas.json'):
            A.guardar({'tipo': 'circulo', 'centro': [19, -103], 'radio_m': 500, 'nombre': 'buena'})
            t = json.loads((Path(d) / 'areas.json').read_text(encoding='utf-8')); t.append({**t[0], 'id': 'x', 'medidas': {**t[0]['medidas'], 'area_m2': float('nan')}})
            (Path(d) / 'areas.json').write_text(json.dumps(t)); self.assertEqual([x['nombre'] for x in A.listar()], ['buena'])
        self.assertEqual(json.loads(N.a_json({'a': [float('nan'), 1.5], 'b': float('inf')})), {'a': [None, 1.5], 'b': None})


class Mensajes(unittest.TestCase):
    a = {'medidas': {'caja': [-103.7, 19.4, -103.69, 19.41]}}

    def test_fechas_y_nubes(self):
        for o, m in (({'desde': '2026-06-01', 'hasta': '2026-01-01'}, 'posterior'), ({'desde': '2999-01-01'}, 'futuro'), ({'desde': '2026-13-01'}, 'no es válida'), ({'nubes': 150}, '0 a 100'), ({'nubes': -1}, '0 a 100')):
            with self.assertRaisesRegex(ValueError, m): C.plan(self.a, ['ndvi'], o)
        self.assertEqual((F._nubes({'nubes': 0}, 20), F._nubes({}, 20), F._nubes({'nubes': None}, 30), F._nubes({'nubes': '5'}, 20)), (0, 20, 30, 5))
        C.plan(self.a, ['ndvi'], {'desde': '2026-01-01', 'hasta': '2026-01-01', 'nubes': 0})

    def test_carpeta(self):
        imposible = next(f'{l}:\\nada\\x' for l in 'QWXYZ' if not Path(f'{l}:/').exists()) if os.name == 'nt' else '/dev/null/x'
        with self.assertRaisesRegex(ValueError, 'disco'): N.guardar_config({'resultados': imposible})
        with self.assertRaisesRegex(ValueError, 'ruta completa'): N.guardar_config({'resultados': 'mapas'})
        self.assertFalse((RAIZ / 'mapas').exists())


class Igualar(unittest.TestCase):
    """Dos fechas del mismo terreno; la nueva trae bruma y solo cubre la mitad."""
    def setUp(self):
        self.r = RJ.Rejilla(-103.1, 20.0, -103.0, 20.1, 40); self.leidas = []
        forma = lambda o, e: {'type': 'Polygon', 'coordinates': [[[o, 20], [e, 20], [e, 20.1], [o, 20.1], [o, 20]]]}
        self.items = [{'id': n, 'properties': {'datetime': f + 'T17:00:00Z'}, 'geometry': forma(-103.1, e)} for n, f, e in (('nueva', '2026-03-10', -103.05), ('vieja', '2026-03-05', -103.0), ('sobra', '2026-02-01', -103.0))]

    def suelo(self, r, v):
        x = r.oeste + (v.col_off + np.arange(int(v.width)) + .5) * r.px; y = r.norte - (v.row_off + np.arange(int(v.height)) + .5) * r.py
        return (.12 + .05 * np.sin(x[None] * 900) * np.cos(y[:, None] * 700)).astype('f4'), x

    def lee(self, it, r, v, bandas):
        self.leidas.append((it['id'], tuple(bandas))); z, x = self.suelo(r, v)
        a = {b: z * .8 + .06 if it['id'] == 'nueva' else z.copy() for b in bandas}
        for q in a.values(): q[:, x > it['geometry']['coordinates'][0][1][0]] = np.nan
        return a

    def test_quita_el_escalon_y_solo_lee_lo_necesario(self):
        from rasterio.windows import Window
        e = F.Escenas(self.items, lambda i: 'c', 8, 'reciente'); v = Window(0, 0, self.r.w, self.r.h); z, _ = self.suelo(self.r, v)
        lector = e.igualar(self.r, ['red', 'blue'], self.lee); self.assertNotIn('sobra', {k for k, _ in self.leidas})
        a = e.bloque(self.r, v, ['red', 'blue'], lector)['red']; b = F.Escenas(self.items, lambda i: 'c', 8, 'reciente').bloque(self.r, v, ['red'], self.lee)['red']
        m = self.r.w // 2; salto = lambda q: abs(np.nanmean((q - z)[:, :m - 3]) - np.nanmean((q - z)[:, m + 3:]))
        self.assertGreater(salto(b), .03); self.assertLess(salto(a), .004); self.assertTrue(np.isfinite(a).all())

    def test_una_sola_fecha_no_lee_de_mas(self):
        self.items[0]['geometry'] = self.items[1]['geometry']; e = F.Escenas(self.items, lambda i: 'c', 8, 'reciente')
        self.assertEqual(e.igualar(self.r, ['red', 'blue'], self.lee), self.lee)
        self.assertEqual(self.leidas, [('nueva', ('red',))])


class Renombrar(unittest.TestCase):
    """La carpeta de resultados sigue al nombre del área."""
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = Path(t.name) / 'Resultados'; self.d.mkdir()
        for p in (mock.patch.object(A, '_ARCH', Path(t.name) / 'areas.json'), mock.patch.object(A, 'carpeta_resultados', lambda: self.d)): p.start(); self.addCleanup(p.stop)
        self.a = A.guardar({'tipo': 'circulo', 'centro': [19, -103], 'radio_m': 500, 'nombre': 'San José'})
        (self.d / 'San José' / '3_data').mkdir(parents=True); (self.d / 'San José' / '3_data' / 'index.json').write_text('[]')

    def pone(self, n, **k): return A.guardar({'id': self.a['id'], 'nombre': n, **k})
    def hay(self): return sorted(p.name for p in self.d.iterdir())

    def test_se_mueve_con_todo(self):
        r = self.pone('Unión: norte/sur'); self.assertTrue(r['carpeta_renombrada']); self.assertEqual(self.hay(), ['Unión norte sur']); self.assertTrue((self.d / 'Unión norte sur/3_data/index.json').exists())
        self.assertNotIn('carpeta_renombrada', A.listar()[0]); self.pone('UNIÓN norte sur'); self.assertEqual(self.hay(), ['UNIÓN norte sur'])
        self.assertNotIn('carpeta_renombrada', self.pone('UNIÓN norte sur', color='#112233')); self.pone('Otra', tipo='circulo', centro=[19, -103], radio_m=900); self.assertEqual(self.hay(), ['Otra'])

    def test_sin_mapas_solo_cambia_el_nombre(self):
        b = A.guardar({'tipo': 'circulo', 'centro': [20, -103], 'radio_m': 500, 'nombre': 'Nueva'}); self.assertNotIn('carpeta_renombrada', A.guardar({'id': b['id'], 'nombre': 'Sin mapas'})); self.assertEqual(self.hay(), ['San José'])

    def test_no_mezcla_carpetas(self):
        (self.d / 'Vieja').mkdir()
        with self.assertRaisesRegex(ValueError, 'ya hay una carpeta'): self.pone('Vieja' if sys.platform == 'linux' else 'vieja')
        self.assertEqual((A.listar()[0]['nombre'], self.hay()), ('San José', ['San José', 'Vieja']))

    @unittest.skipUnless(os.name == 'nt', 'solo Windows bloquea archivos abiertos')
    def test_archivo_abierto(self):
        with open(self.d / 'San José/3_data/index.json'):
            with self.assertRaisesRegex(ValueError, 'abierto'): self.pone('Otra')
        self.assertEqual((A.listar()[0]['nombre'], self.hay()), ('San José', ['San José'])); self.pone('Otra'); self.assertEqual(self.hay(), ['Otra'])

    def test_si_no_se_guarda_la_lista_se_deshace(self):
        with mock.patch.object(A, 'escribir_json', side_effect=OSError('disco lleno')):
            with self.assertRaises(OSError): self.pone('Otra')
        self.assertEqual((A.listar()[0]['nombre'], self.hay()), ('San José', ['San José']))


class HojasINEGI(unittest.TestCase):
    def test_dice_que_hoja_falta(self):
        from motor import inegi as I
        c = (-101.26, 20.99, -101.23, 21.01)
        with mock.patch.object(I, 'hojas', lambda _: ['A1', 'B2']), mock.patch.object(I, 'bajar', lambda k: Path('a.tif') if k == 'A1' else None):
            self.assertEqual(I.preparar(c), ['a.tif'])
        self.assertIn('la hoja B2', I.aviso(c)); self.assertEqual(I.aviso((0, 0, 1, 1)), '')


class Generar(unittest.TestCase):
    """El generador completo con un relieve inventado."""
    def corre(self, claves, z, o=None, antes=lambda d: None):
        with tempfile.TemporaryDirectory() as d:
            g = A.construir({'tipo': 'rectangulo', 'centro': [20.24, -103.05], 'ancho_m': 3000, 'alto_m': 2400}); a = {'id': 'q', 'nombre': 'Lago', 'geometria': A.mapping(g), 'medidas': A.medir(g)}
            with mock.patch.object(P, 'carpeta_resultados', lambda: Path(d)), mock.patch.object(F, 'elevacion', lambda r, v: z(r, v)):
                antes(Path(d)); t = N.Trabajo('x', 'x'); r = N.correr_con_temporal(t, lambda t: P.Generador(t, a, claves, o or {}).correr())
            return r, sorted(p.relative_to(d).as_posix() for p in Path(d).rglob('*')), {x['clave']: x for x in r['hechos']}

    plano = staticmethod(lambda r, v: np.full((int(v.height), int(v.width)), 1523.4, 'f4'))

    def test_lago_plano(self):
        r, f, h = self.corre(['sombra', 'pendiente'], self.plano)
        self.assertEqual(r['fallos'], []); self.assertAlmostEqual(h['sombra']['stats']['media (m)'], 1523.4, 1); self.assertFalse([x for x in f if '.gml' in x])

    def test_un_fallo_raro_no_tira_a_los_demas(self):
        with mock.patch.object(P.Generador, 'p_pendiente', side_effect=AttributeError('raro')), mock.patch.object(P, 'anotar_error'):
            r, f, h = self.corre(['pendiente', 'sombra'], self.plano)
        self.assertEqual([x[1] for x in r['fallos']], ['raro']); self.assertIn('sombra', h)

    def test_estadisticas_abierto(self):
        real = open
        def abre(p, *a, **k):
            if str(p).endswith('statistics.csv'): raise PermissionError(13, 'en uso')
            return real(p, *a, **k)
        with mock.patch.object(P, 'open', abre, create=True): r, f, h = self.corre(['sombra', 'pendiente'], self.plano)
        self.assertEqual((len(r['hechos']), r['fallos'], len(r['avisos'])), (2, [], 1)); self.assertIn('statistics.csv', r['avisos'][0])

    def test_grande_con_lamina_reducida(self):
        with mock.patch.object(P, 'MAX_PIXELES', 4e4):
            r, f, h = self.corre(['sombra'], lambda r, v: (1500 + 90 * np.sin((v.row_off + np.arange(int(v.height)))[:, None] / 9) + (v.col_off + np.arange(int(v.width)))[None] * .4).astype('f4'), {'res': {'sombra': 5}})
        x = h['sombra']; self.assertEqual(x['px'], [600, 480]); self.assertEqual(len([q for q in f if q.endswith('.png')]), 3)
        o, s, e, n = x['caja']; q = x['esquinas']; self.assertLess(abs(q[0][0] - o) + abs(q[0][1] - n) + abs(q[2][0] - e) + abs(q[2][1] - s), .0006)


if __name__ == '__main__':
    unittest.main()
