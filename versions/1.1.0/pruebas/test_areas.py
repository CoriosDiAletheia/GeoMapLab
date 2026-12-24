"""Medidas de áreas contra valores conocidos y casos que suelen romper la geometría."""
import math, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motor import areas as A
from motor import infra as I


class Areas(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.v = A._ARCH; A._ARCH = Path(self.t.name) / 'areas.json'

    def tearDown(self):
        A._ARCH = self.v; self.t.cleanup()

    def test_circulo(self):
        for r in (100, 5000, 100000):
            m = A.medir(A.construir({'tipo': 'circulo', 'centro': [19.4, -103.9], 'radio_m': r}))
            self.assertAlmostEqual(m['area_m2'] / (math.pi * r * r), 1, delta=.002); self.assertAlmostEqual(m['ancho_m'] / (2 * r), 1, delta=.002)

    def test_rectangulo_girado(self):
        for giro in (0, 30, 90):
            m = A.medir(A.construir({'tipo': 'rectangulo', 'centro': [25, -100], 'ancho_m': 8000, 'alto_m': 3000, 'giro': giro}))
            self.assertAlmostEqual(m['area_m2'] / 24e6, 1, delta=.001); self.assertAlmostEqual(m['perimetro_m'], 22000, delta=20)
        self.assertLess(m['ancho_m'], m['alto_m'])                  # a 90° queda de pie

    def test_franja(self):
        m = A.medir(A.construir({'tipo': 'corredor', 'puntos': [[20, -100], [20, -99.9]], 'ancho_m': 200}))
        L = 10463.9                                                  # 0.1° de longitud a 20° N sobre WGS 84
        self.assertAlmostEqual(m['area_m2'], L * 200 + math.pi * 100 ** 2, delta=3000)

    def test_poligono_cruzado(self):
        g = A.construir({'tipo': 'poligono', 'puntos': [[19, -104], [19.1, -103.9], [19.1, -104], [19, -103.9]]})
        self.assertTrue(g.is_valid); self.assertGreater(A.medir(g)['area_m2'], 0)

    def test_perimetros(self):
        g = A.construir({'tipo': 'circulo', 'centro': [19.4, -103.9], 'radio_m': 1000})
        a = lambda **k: A.medir(A.perimetro(g, **k))['area_m2']
        self.assertAlmostEqual(a(distancia_m=1000) / (math.pi * 4e6), 1, delta=.005); self.assertAlmostEqual(a(distancia_m=1000, solo_anillo=True) / (math.pi * 3e6), 1, delta=.005)
        self.assertAlmostEqual(a(distancia_m=500, forma='rectangulo') / 9e6, 1, delta=.005); self.assertAlmostEqual(a(distancia_m=500, forma='circulo') / (math.pi * 1500 ** 2), 1, delta=.005)

    def test_errores_claros(self):
        for e in ({'tipo': 'poligono', 'puntos': [[19, -104], [19, -104], [19, -104]]}, {'tipo': 'circulo', 'centro': [19, -104], 'radio_m': 0}, {'tipo': 'circulo', 'centro': [99, -104], 'radio_m': 10}, {'tipo': 'poligono', 'puntos': [[1, 1], [2, 2], [3, 3]]}, {'tipo': 'x'}):
            with self.assertRaises(ValueError):
                A.construir(e)

    def test_nombres(self):
        c = {'tipo': 'circulo', 'centro': [19, -104], 'radio_m': 100}
        a, b = A.guardar({**c, 'nombre': 'Mina: "La/Paz"'}), A.guardar({**c, 'nombre': 'Mina  La Paz'})
        self.assertNotEqual(A.nombre_carpeta(a['nombre']).lower(), A.nombre_carpeta(b['nombre']).lower())
        self.assertEqual(A.nombre_carpeta('../../x'), 'x'); self.assertEqual(A.nombre_carpeta('CON'), 'CON_'); self.assertEqual(A.guardar({'id': a['id'], 'nombre': 'Otra'})['geometria'], a['geometria'])

    def test_importar(self):
        kml = '<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><name>Lote</name><Polygon><outerBoundaryIs><LinearRing><coordinates>-104,19,0 -103.9,19,0 -103.9,19.1,0 -104,19,0</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></kml>'
        self.assertEqual(A.importar('a.kml', kml)[0]['nombre'], 'Lote'); self.assertEqual(len(A.importar('p.csv', 'lat,lon\n19,-104\n19,-103.9\n19.1,-103.9')), 1)
        with self.assertRaises(ValueError):
            A.importar('a.geojson', '{"type":"FeatureCollection","features":[]}')


class Clasificacion(unittest.TestCase):
    def test_ductos(self):
        q = lambda **t: I.clasificar({'man_made': 'pipeline', **t})[:2]
        self.assertEqual(q(substance='ammonia'), ('ductos', 'Amoniacoducto')); self.assertEqual(q(substance='gas'), ('ductos', 'Gasoducto')); self.assertEqual(q(substance='lpg'), ('ductos', 'Ducto de gas LP'))
        self.assertEqual(q(substance='sewage'), ('drenaje', 'Tubería de drenaje')); self.assertEqual(q(), ('ductos', 'Ducto sin sustancia registrada')); self.assertEqual(q(substance='gasoline'), ('ductos', 'Poliducto'))
        self.assertEqual(q(substance='wastewater'), ('drenaje', 'Tubería de drenaje')); self.assertEqual(q(substance='hot_water'), ('ductos', 'Acueducto o tubería de agua'))

    def test_empresas(self):
        for n in ('PEMEX', 'Petróleos Mexicanos', 'Petroleos Mexicanos (PEMEX)', 'Pemex'):
            self.assertEqual(I.empresa(n), 'Pemex')
        self.assertEqual(I.empresa('Cemex'), 'Cemex'); self.assertEqual(I.empresa('Pemex Logística'), 'Pemex Logística'); self.assertEqual(I.empresa('Comisión Federal de Electricidad'), 'CFE')


if __name__ == '__main__':
    unittest.main()
