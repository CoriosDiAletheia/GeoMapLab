"""Estudios de riesgo y planeación contra casos con solución conocida."""
import math
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motor import relieve as R
from motor import terreno as T


class Sol(unittest.TestCase):
    def test_plano_recibe_lo_horizontal(self):
        z, g = np.full((20, 20), 100., 'f4'), [15.] * 12
        a = T.solar(z, np.zeros_like(z), np.zeros_like(z), [30.] * 20, [30.] * 20, 20, g)
        self.assertTrue(np.allclose(a, 15 / 3.6 * 365.25, rtol=.01), a[0, 0])

    def test_ladera_que_mira_al_ecuador_gana(self):
        z, g = np.full((9, 9), 0., 'f4'), [14.] * 12
        s, n = (T.solar(z, np.full_like(z, 30), np.full_like(z, o), [30.] * 9, [30.] * 9, 40, g)[4, 4] for o in (180, 0))
        self.assertGreater(s, 1.3 * n)
        s, n = (T.solar(z, np.full_like(z, 30), np.full_like(z, o), [30.] * 9, [30.] * 9, -40, g)[4, 4] for o in (180, 0))
        self.assertGreater(n, 1.3 * s)

    def test_sombra_de_un_muro(self):
        z = np.zeros((5, 40), 'f4')
        z[:, 30] = 100                                                # sol al este a 45°: el muro sombrea 10 celdas de 10 m hacia el oeste
        s = T.sombra(z, 0., 1., 10.)
        self.assertEqual(int((s[2] > .5).sum()), 9)
        self.assertTrue((s[2, 21:30] > .5).all() and not (s[2, 31:] > .5).any())

    def test_sombra_en_las_cuatro_direcciones(self):
        z = np.zeros((41, 41), 'f4')
        z[20, 20] = z[19, 20] = z[20, 19] = z[21, 20] = z[20, 21] = 100
        for fr, fc, celda in ((-1., 0., (25, 20)), (1., 0., (15, 20)), (0., -1., (20, 25)), (0., 1., (20, 15))):
            s = T.sombra(z, fr, fc, 10.)
            self.assertGreater(s[celda], 1)
            self.assertLess(s[40 - celda[0], 40 - celda[1]], 0)


class Vista(unittest.TestCase):
    def test_plano_se_ve_todo(self):
        self.assertEqual(T.visible(np.zeros((61, 81), 'f4'), 30, 40, 2., 30., 30.).min(), 1)

    def test_muro_tapa_lo_de_atras(self):
        z = np.zeros((41, 41), 'f4')
        z[:, 25] = 50
        v = T.visible(z, 20, 10, 2., 30., 30.)
        self.assertTrue(v[:, :26].all())
        self.assertFalse(v[20, 26:].any())

    def test_curvatura(self):
        z = np.zeros((3, 1001), 'f4')                                 # con los ojos a 2 m, el horizonte queda a unos 5.4 km
        v = T.visible(z, 1, 0, 2., 30., 30.)
        lejos = np.flatnonzero(v[1]).max() * 30
        self.assertAlmostEqual(lejos, math.sqrt(2 * 2 * 6371000 / .87), delta=120)


class Ruta(unittest.TestCase):
    def test_en_plano_va_derecha(self):
        r = T.ruta(np.zeros((30, 50)), np.ones((30, 50)), [10.] * 30, [10.] * 30, (15, 2), (15, 47))
        self.assertEqual(len(set(r[:, 0])), 1)

    def test_rodea_un_cerro(self):
        f, c = np.indices((61, 61))
        z = 200 * np.exp(-((f - 30) ** 2 + (c - 30) ** 2) / 80.)
        r = T.ruta(z, np.ones_like(z), [10.] * 61, [10.] * 61, (30, 2), (30, 58))
        self.assertLess(z[r[:, 0], r[:, 1]].max(), 60)

    def test_cruza_por_el_puente(self):
        p = np.ones((40, 40))
        p[:, 20] = 500
        p[5, 20] = 1
        r = T.ruta(np.zeros((40, 40)), p, [10.] * 40, [10.] * 40, (30, 5), (30, 35))
        self.assertIn(5, r[(r[:, 1] >= 19) & (r[:, 1] <= 21), 0])

    def test_sin_paso(self):
        z = np.zeros((20, 20))
        z[:, 9:12] = np.nan
        self.assertIsNone(T.ruta(z, np.ones_like(z), [10.] * 20, [10.] * 20, (5, 2), (5, 18)))


class Presa(unittest.TestCase):
    def test_volumen_en_un_valle_en_v(self):
        f, c = np.indices((200, 81))
        z = 500 + abs(c - 40) * 10. - f * .5                          # valle recto: taludes 1:1 y pendiente de 5 %, celdas de 10 m
        d = np.full(200, 10.)
        rec, orden, ac = R.flujo(z, d, d)
        s = T.presas(z, rec, ac, d, d, 20, .03, 10, largo_max=300, cuantas=1)
        self.assertTrue(s)
        # vaso piramidal: área de la sección (H²) por largo inundado (H / 0.05) entre 3
        self.assertAlmostEqual(s[0]['volumen_m3'] / (20 ** 2 * 400 / 3), 1, delta=.16)       # el valle mide 4 celdas de ancho: el redondeo pesa
        self.assertAlmostEqual(s[0]['largo_m'], 40, delta=11)

    def test_llanura_sin_sitios(self):
        f, c = np.indices((60, 60))
        z = 100 - f * .01 + abs(c - 30) * .001
        rec, orden, ac = R.flujo(z, [30.] * 60, [30.] * 60)
        self.assertEqual(T.presas(z, rec, ac, [30.] * 60, [30.] * 60, 8, .01, 100), [])


class Suelo(unittest.TestCase):
    def test_ls_de_la_parcela_tipo(self):
        ls = T.largo_pendiente(np.full((1, 1), 22.13 * 10 / 1e6), np.full((1, 1), math.degrees(math.asin(.0896))), [10.], [10.])
        self.assertAlmostEqual(float(ls[0, 0]), 1, 3)                 # la parcela de Wischmeier vale 1 por definición

    def test_erosividad_continua(self):
        a, b = T.erosividad(849.9), T.erosividad(850.1)
        self.assertLess(abs(a - b) / a, .06)

    def test_erodabilidad_en_rango(self):
        for a, c, co in ((90, 5, 3), (20, 20, 15), (15, 60, 20), (40, 20, 10)):
            self.assertTrue(.005 < T.erodabilidad(a, c, co) < .075)

    def test_plano_no_se_desliza(self):
        self.assertEqual(float(T.deslizamiento(np.float32(2), 12, 45, 3000, 1.)), 0)
        self.assertGreater(float(T.deslizamiento(np.float32(38), 12, 45, 3000, 1.)), 95)



class Pilas(unittest.TestCase):
    def test_igual_que_numpy(self):
        from motor import pilas
        r = np.random.default_rng(4)
        a = r.normal(-12, 3, (31, 40, 50)).astype('f4')
        a[r.random(a.shape) < .3] = np.nan
        a[:, 0, 0] = np.nan
        a[3:, 1, 1] = np.nan
        with np.errstate(all='ignore'):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                self.assertTrue(np.allclose(pilas.percentiles(a, [5, 95]), np.nanpercentile(a, [5, 95], axis=0), equal_nan=True, atol=2e-5))
                self.assertTrue(np.allclose(pilas.mediana(a), np.nanmedian(a, 0), equal_nan=True, atol=2e-5))


if __name__ == '__main__':
    unittest.main()
