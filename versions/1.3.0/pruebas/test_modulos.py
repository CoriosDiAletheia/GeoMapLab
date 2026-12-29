"""Módulos de la versión 1.1: fórmulas con solución conocida, cierre del balance y lectura de ductos."""
import json, sys, tempfile, unittest
from pathlib import Path
import numpy as np
from shapely.geometry import box
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motor import agua as W, aptitud as T, clima as K, ductos as D, inegi, radar as S1


def clases(**c):
    b = dict(cn2=[70., 70.], kc=[1., 1.], taw=[100., 100.], smax=[200., 200.], gmax=[200., 200.], ksat=[200., 200.], kb=[.0005, .06]) | c
    return [np.array(b[k]) for k in ('cn2', 'kc', 'taw', 'smax', 'gmax', 'ksat', 'kb')]


class Clima(unittest.TestCase):
    def test_et0_fao(self):                                          # FAO-56, ejemplo 18: Bruselas, 6 de julio, 3.9 mm/día
        self.assertAlmostEqual(float(K.et0(21.5, 12.3, 2.078, 22.07, 50.8, 187, 100, ea=1.409)), 3.88, 1)


class Agua(unittest.TestCase):
    def setUp(self):
        g = np.random.default_rng(1)
        self.ll = np.where(g.random(1500) < .35, g.exponential(18, 1500), 0)
        self.e = np.full(1500, 4.)

    def test_cierra(self):
        p = clases()
        r = W.simular(self.ll, self.e, *p)
        self.assertLess(np.abs(W.resumen(r, p[2], p[3])['cierre']).max(), .5)
        for k in ('escurre', 'evapora', 'subterranea', 'suelo', 'fondo'):
            self.assertGreaterEqual(r[k].min(), -1e-4, k)

    def test_llano_se_encharca_mas(self):
        p = clases()
        q = W.resumen(W.simular(self.ll, self.e, *p), p[2], p[3])
        self.assertGreater(q['encharcado'][0], q['encharcado'][1])
        self.assertLess(q['subterranea'][0], q['subterranea'][1])

    def test_sin_lluvia(self):
        p = clases()
        q = W.resumen(W.simular(np.zeros(1500), self.e, *p), p[2], p[3])
        self.assertEqual(q['escurre'].max(), 0)
        self.assertEqual(q['encharcado'].max(), 0)


class Radar(unittest.TestCase):
    def test_agua(self):
        vv, vh = np.full((10, 2, 2), -8., 'f4'), np.full((10, 2, 2), -14., 'f4')
        vv[:4, 0, 0], vh[:4, 0, 0] = -20, -27
        vv[:7, 1, 1] = np.nan
        f = S1.frecuencia_agua(vv, vh)
        self.assertAlmostEqual(float(f[0, 0]), 40)
        self.assertEqual(float(f[0, 1]), 0)
        self.assertTrue(np.isnan(f[1, 1]))

    def test_humedad(self):
        x = np.linspace(-14, -8, 21, dtype='f4')[:, None, None]
        self.assertAlmostEqual(float(S1.humedad_relativa(x)[0, 0]), 100)
        self.assertAlmostEqual(float(S1.humedad_relativa(x[::-1])[0, 0]), 0)
        self.assertTrue(np.isnan(S1.humedad_relativa(np.full((9, 1, 1), -10., 'f4'))[0, 0]))


class Aptitud(unittest.TestCase):
    x = dict(ph=6.4, lluvia=1100., temp=25., pend=2., encharcado=0., carbono=25., arcilla=25., arena=40.)

    def p(self, req, **c):
        return float(T.puntaje({k: np.atleast_1d(v) for k, v in T.factores(req, **{**self.x, **c}).items()})[0])

    def test_orden(self):
        m = T.CULTIVOS['Maíz']
        self.assertGreater(self.p(m), 90)
        self.assertLess(self.p(m, encharcado=300.), self.p(m))
        self.assertEqual(round(self.p(m, pend=60.)), 0)
        self.assertGreater(self.p(T.CULTIVOS['Arroz'], encharcado=250., lluvia=2000.), self.p(m, encharcado=250., lluvia=2000.))

    def test_cimentar(self):
        malo = T.cimentacion(*(np.array([v]) for v in (55., 80., .7, 300., 0., .5)))[0][0]
        bueno = T.cimentacion(*(np.array([v]) for v in (15., 4., 1.5, 0., 3., 40.)))[0][0]
        self.assertGreater(malo, 85); self.assertLess(bueno, 10)

    def test_exposicion(self):
        a = T.exposicion({'ductos': np.array([0., 150., 3000.])}, np.array([80.] * 3))
        self.assertAlmostEqual(a[0], 80, 3); self.assertAlmostEqual(a[1], 80 / np.e, 3); self.assertLess(a[2], .01)


class Ductos(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.antes, D.PROPIOS = D.PROPIOS, Path(self.t.name) / 'd.geojson'
        self.of, D.oficiales = D.oficiales, lambda caja: []

    def tearDown(self):
        D.PROPIOS, D.oficiales = self.antes, self.of
        self.t.cleanup()

    def test_importa_y_mide(self):
        n = D.importar('plano.csv', 'ducto,lat,lon,sustancia,error_m\nA 48,20.005,-150.02,crudo,12\nA 48,20.005,-149.98,crudo,12\n', 'Plano')
        self.assertEqual(n[0]['properties']['sustancia'], 'Petróleo crudo')
        f, _ = D.reunir(box(-150.01, 20, -150, 20.01), 1000)         # en mar abierto: OpenStreetMap no tiene nada
        self.assertEqual(len(f), 1)
        self.assertAlmostEqual(f[0]['largo_dentro_m'], 1046, delta=3)
        self.assertAlmostEqual(f[0]['banda_dentro_m2'], 1046 * 24, delta=120)
        D.borrar(n[0]['properties']['id'])
        self.assertEqual(D.listar(), [])

    def test_rechaza(self):
        for nom, t in (('a.csv', 'x,y\n1,2'), ('a.txt', ''), ('a.geojson', json.dumps({'type': 'Feature', 'properties': {}, 'geometry': {'type': 'LineString', 'coordinates': [[341000, 1998000], [342000, 1998000]]}}))):
            with self.assertRaises(ValueError):
                D.importar(nom, t)

    def test_sustancias(self):
        for t, e in (('AMONIADUCTO', 'Amoniaco'), ('GASODUCTO DULCE HUMEDO', 'Gas natural'), ('SALODUCTO', 'Salmuera'), ('OLEODUCTO ISTMO', 'Petróleo crudo'), ('Poliducto', 'Combustibles'), ('', 'Sin dato')):
            self.assertEqual(D.sustancia(t), e, t)


class Inegi(unittest.TestCase):
    def test_pesos(self):                                            # la orilla no cuenta, el centro sí
        w = inegi.pesos(np.ones((200, 200), bool))
        self.assertEqual(float(w[:10].max()), 0); self.assertEqual(float(w[100, 100]), 1)
        self.assertTrue((np.diff(w[:100, 100]) >= 0).all())

    def test_elige_la_mas_nueva_con_bil(self):
        u = 'https://www.inegi.org.mx/x'
        o = [{'edicion': 2011, 'archivo': '|_b.zip,2 MB', 'url_descarga': u}, {'edicion': 2018, 'archivo': '|_b.zip,2 MB', 'url_descarga': u}, {'edicion': 2020, 'archivo': '|_gr.zip,2 MB', 'url_descarga': u}, {'edicion': 2025, 'archivo': '|_b.zip,2 MB', 'url_descarga': 'https://otro.sitio/x'}]
        self.assertEqual(inegi.elegir(o)['edicion'], 2018)
        self.assertIsNone(inegi.elegir([]))


if __name__ == '__main__':
    unittest.main()
