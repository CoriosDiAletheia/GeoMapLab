"""El afinado contra superficies conocidas: tiene que acercarse más a la verdad que las opciones simples y respetar lo medido."""
import sys, unittest
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter, zoom
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motor import finura as Q


def verdad(n, sigma, semilla=0):
    a = gaussian_filter(np.random.default_rng(semilla).normal(size=(n, n)), sigma)
    return ((a - a.mean()) / a.std()).astype('f4')


def media(a, k):
    return a.reshape(a.shape[0] // k, k, a.shape[1] // k, k).mean((1, 3))


def pos(n, k):
    return (np.arange(n * k) + .5) / k - .5


class Finura(unittest.TestCase):
    k = 20                                                           # de 20 m a 1 m

    def test_mejor_que_bilineal_y_pixeles(self):
        v = verdad(1200, 30)
        g = media(v, self.k)
        p = pos(g.shape[0], self.k)
        s = Q.continuo(g, p, p)
        n = slice(100, -100)
        e = lambda x: float(np.sqrt(((x - v)[n, n] ** 2).mean()))
        from scipy.ndimage import map_coordinates
        bil = map_coordinates(g, np.meshgrid(p, p, indexing='ij'), order=1, mode='nearest')
        pix = g.repeat(self.k, 0).repeat(self.k, 1)
        self.assertLess(e(s), .4 * e(bil)); self.assertLess(e(s), .12 * e(pix))

    def test_conserva_el_promedio(self):
        g = media(verdad(1200, 26, 3), self.k)
        p = pos(g.shape[0], self.k)
        d = np.abs(media(Q.continuo(g, p, p), self.k) - g)[3:-3, 3:-3]
        self.assertLess(float(d.max()), .01 * float(np.ptp(g)))

    def test_sin_escalones(self):                                    # el salto entre píxeles vecinos no se concentra en la orilla de la celda original
        g = media(verdad(1200, 30, 1), self.k)
        p = pos(g.shape[0], self.k)
        d = np.abs(np.diff(Q.continuo(g, p, p), axis=1))[:, 100:-100]
        x = np.arange(100, 100 + d.shape[1])
        orilla = d[:, (x + 1) % self.k == 0].mean()
        self.assertLess(abs(float(orilla / d.mean()) - 1), .1)

    def test_vectores_y_matrices_dan_lo_mismo(self):
        g = verdad(40, 2)
        f, c = np.linspace(-.4, 39.4, 90), np.linspace(3, 30, 77)
        F, C = np.meshgrid(f, c, indexing='ij')
        np.testing.assert_allclose(Q.continuo(g, f, c)[4:-4], Q.continuo(g, F, C)[4:-4], atol=2e-3)

    def test_bloques_sin_costura(self):
        g = verdad(80, 2.5, 5)
        p = pos(80, 10)
        todo = Q.continuo(g, p, p)
        m = Q.MARGEN
        a = Q.continuo(g[30 - m:50 + m], p[300:500] - (30 - m), p)
        self.assertLess(float(np.abs(todo[300:500] - a).max()), 1e-3)

    def test_huecos_y_orilla(self):
        g = verdad(30, 2)
        g[10:15, 10:15] = np.nan
        p = pos(30, 8)
        s = Q.continuo(g, p, p)
        self.assertTrue(np.isnan(s[95:105, 95:105]).all()); self.assertTrue(np.isfinite(s[:70, :70]).all())
        self.assertTrue(np.isnan(Q.continuo(g, np.array([-3., 0.]), np.array([0., 1.]))[0]).all())
        self.assertTrue(np.isnan(Q.continuo(np.full((5, 5), np.nan), p[:9], p[:9])).all())

    def test_no_rebota(self):
        g = np.zeros((30, 30), 'f4'); g[:, 15:] = 1
        p = pos(30, 10)
        s = Q.continuo(g, p, p)
        self.assertGreaterEqual(float(s.min()), -.16); self.assertLessEqual(float(s.max()), 1.16)

    def test_clases_curvas_y_misma_superficie(self):
        y, x = np.mgrid[:1200, :1200]
        v = np.where((x - 600) ** 2 + (y - 600) ** 2 < 330 ** 2, 80, 10).astype('u1')      # laguna redonda entre árboles
        k = 20
        g = np.where(media((v == 80).astype('f4'), k) > .5, 80, 10).astype('u1')
        p = pos(60, k)
        s = Q.clases(g, p, p)
        pix = g.repeat(k, 0).repeat(k, 1)
        self.assertEqual(set(np.unique(s)), {10, 80})
        self.assertAlmostEqual(float((s == 80).sum() / (pix == 80).sum()), 1, delta=.01)
        self.assertLess(int((s != v).sum()), .75 * int((pix != v).sum()))

    def test_clases_no_borra_arroyos(self):
        g = np.full((40, 40), 10, 'u1'); g[:, 17] = 80
        for i in range(40):
            g[i, min(39, 5 + i // 2)] = 80                           # uno recto y uno inclinado, de un píxel de ancho
        p = pos(40, 12)
        s = Q.clases(g, p, p)
        self.assertAlmostEqual(float((s == 80).mean() / (g == 80).mean()), 1, delta=.12)
        self.assertTrue((s[:, 17 * 12 + 6] == 80).all())

    def test_afinar_20_a_10(self):
        n, k = 400, 2
        r = np.random.default_rng(2)
        bordes = (gaussian_filter(r.normal(size=(n, n)), 3) > 0).astype('f4')          # parcelas con borde nítido
        g = np.stack([.05 + .1 * bordes, .3 - .15 * bordes]) + r.normal(0, .002, (2, n, n))
        v = .1 + .8 * g[0] + .3 * g[1] + .003 * verdad(n, 40)
        y = media(v, k)
        co, r2 = Q.ajustar(y, Q.a_la_mitad(g))
        self.assertGreater(r2, .8)
        x = Q.afinar(y, g, co)
        p = pos(n // 2, 2)
        e = lambda q: float(np.sqrt(((q - v)[8:-8, 8:-8] ** 2).mean()))
        self.assertLess(e(x), .35 * e(Q.continuo(y, p, p)))
        np.testing.assert_allclose(Q.a_la_mitad(x), y, atol=.04 * float(np.ptp(y)))

    def test_afinar_no_copia_ruido(self):                            # campo parejo: la banda fina solo trae grano
        n = 400
        r = np.random.default_rng(4)
        base = .02 * verdad(n, 40)
        g = np.stack([.05 + r.normal(0, .01, (n, n)), .3 + r.normal(0, .02, (n, n))]).astype('f4')
        v = (.2 + base).astype('f4')
        y = media(v, 2)
        x = Q.afinar(y, g, np.array([.8, .4, .04], 'f4'))
        p = pos(n // 2, 2)
        e = lambda q: float(np.sqrt(((q - v)[8:-8, 8:-8] ** 2).mean()))
        self.assertLess(e(x), max(1.6 * e(Q.continuo(y, p, p)), .0012))


if __name__ == '__main__':
    unittest.main()
