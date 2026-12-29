"""Comprueba el relieve contra superficies con solución conocida."""
import sys, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motor import relieve as R
from motor.rejilla import metros_por_grado, Rejilla


def plano(h, w, dx, dy, gx, gy):
    f, c = np.indices((h, w))
    return 1000 + gx * c * dx - gy * f * dy                       # sube gx por metro al este y gy al norte


class Relieve(unittest.TestCase):
    def test_grado_elipsoide(self):
        mx, my = metros_por_grado(0.0)
        self.assertAlmostEqual(mx, 111319.49, 1); self.assertAlmostEqual(my, 110574.3, 0)
        mx, my = metros_por_grado(45.0)
        self.assertAlmostEqual(mx, 78846.8, 0); self.assertAlmostEqual(my, 111131.7, 0)

    def test_plano(self):
        for gx, gy, ori in ((.2, 0, 270), (-.2, 0, 90), (0, .2, 180), (0, -.2, 0), (-.1, -.1, 45)):
            p, o = R.pendiente_orientacion(plano(12, 12, 30, 28, gx, gy), [30.] * 10, [28.] * 10)
            self.assertTrue(np.allclose(p, np.degrees(np.arctan(np.hypot(gx, gy))), atol=1e-3))
            self.assertTrue(np.allclose((o - ori + 180) % 360 - 180, 0, atol=1e-2), (gx, gy, o[0, 0]))

    def test_sombra_plana(self):
        s = R.sombreado(np.full((9, 9), 5.), [10.] * 7, [10.] * 7)
        self.assertTrue(np.allclose(s, np.sin(np.radians(45)), atol=1e-5))

    def test_valle_conserva_area(self):
        h, w = 60, 41
        f, c = np.indices((h, w))
        z = 500 + abs(c - 20) * 5. - f * 1.                        # valle recto que baja al sur
        r, o, a = R.flujo(z, np.full(h, 10.), np.full(h, 10.))
        self.assertAlmostEqual(a.ravel()[r == -1].sum(), h * w * 100 / 1e6, 9)   # todo sale una sola vez
        self.assertEqual(int(np.argmax(a[-2])), 20)
        m, sal, toca = R.cuenca(r, o, a, 40, 19)
        self.assertEqual(sal[1], 20); self.assertTrue(m[10, 20]); self.assertFalse(m[58, 20])

    def test_pozo_se_vacia(self):
        z = np.full((15, 15), 100.); z[7, 7] = 50
        r, o, a = R.flujo(z, np.full(15, 1.), np.full(15, 1.))
        self.assertAlmostEqual(a.ravel()[r == -1].sum(), 225 / 1e6, 12)

    def test_terreno_irregular_no_pierde_area(self):
        for semilla in range(6):
            g = np.random.default_rng(semilla)
            z = np.round(g.random((70, 90)) * 6)                   # muchas hondonadas y empates
            r, o, a = R.flujo(z, np.full(70, 10.), np.full(70, 10.))
            pos = np.empty(len(o), int); pos[o] = np.arange(len(o))
            i = np.flatnonzero(r >= 0)
            self.assertTrue((pos[r[i]] < pos[i]).all(), 'una celda va antes que su receptor')
            self.assertAlmostEqual(a.ravel()[r == -1].sum(), 70 * 90 * 100 / 1e6, 8)

    def test_strahler_y(self):
        rec = np.array([2, 2, 4, 4, -1]); orden = np.array([4, 2, 3, 0, 1])
        s = R._strahler(rec, orden, np.ones(5, bool))
        self.assertEqual(list(s), [1, 1, 2, 1, 2])

    def test_lineamiento(self):
        h = w = 200
        f, c = np.indices((h, w))
        z = np.where(c > f, 100., 0.) + np.random.default_rng(1).normal(0, .01, (h, w))   # escarpe de noroeste a sureste
        ls = R.lineamientos(z, np.full(h, 30.), np.full(h, 30.))
        self.assertTrue(ls); self.assertAlmostEqual(ls[0]['azimut'], 135, delta=3)

    def test_volumen_prisma(self):
        z = np.zeros((50, 50)); z[20:30, 20:30] = 10
        d = np.zeros((50, 50), bool); d[10:40, 10:40] = True
        v = R.volumen(z, d, np.full(50, 2.), np.full(50, 2.))
        self.assertAlmostEqual(v['sobre_m3'], 100 * 10 * 4, 3); self.assertAlmostEqual(v['area_m2'], 3600, 3)

    def test_stl_cerrado(self):
        z = np.random.default_rng(2).random((6, 7)) * 50
        b = R.stl(z, [10.] * 6, [10.] * 6)
        n = int(np.frombuffer(b[80:84], '<u4')[0]); self.assertEqual(len(b), 84 + 50 * n)
        v = np.frombuffer(b[84:], dtype=[('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])['v'].astype('f8')
        aristas = {}
        for t in np.round(v, 4):
            for i in range(3):
                k = (tuple(t[i]), tuple(t[(i + 1) % 3])); aristas[k] = aristas.get(k, 0) + 1
        self.assertTrue(all(aristas.get((b_, a_), 0) == q for (a_, b_), q in aristas.items()), 'malla abierta')
        vol = np.einsum('ij,ij->i', v[:, 0], np.cross(v[:, 1], v[:, 2])).sum() / 6
        self.assertGreater(vol, 0)                                 # normales hacia afuera

    def test_union_de_archivos_sin_costura(self):
        from motor import rejilla
        self.addCleanup(rejilla.cerrar_archivos)
        import tempfile, rasterio
        from affine import Affine
        from rasterio.enums import Resampling
        from motor import fuentes as F, rejilla as RJ
        f = lambda la, lo: 1000 + 300 * (la - 21) + 200 * (lo + 101)    # plano inclinado que cruza cuatro archivos de un grado
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            def url(la, lo): return f'{t}/{la}_{lo}.tif'
            n = 600
            for la in (20, 21):
                for lo in (-102, -101):
                    y = la + 1 - (np.arange(n) + .5) / n; x = lo + (np.arange(n) + .5) / n
                    with rasterio.open(url(la, lo), 'w', driver='GTiff', width=n, height=n, count=1, dtype='float32', crs='EPSG:4326', transform=Affine(1 / n, 0, lo, 0, -1 / n, la + 1)) as d:
                        d.write(f(y[:, None], x[None]).astype('f4'), 1)
            for p in (60, 185, 400):
                g = Rejilla(-101.1, 20.9, -100.9, 21.1, p)
                for r in (Resampling.cubic, Resampling.bilinear):
                    z = np.full((g.h, g.w), np.nan, 'f4')
                    for v in g.bloques(128):
                        z[v.row_off:v.row_off + v.height, v.col_off:v.col_off + v.width] = F._mosaico_grados(g, v, 1, url, remuestreo=r)
                    y = g.norte - (np.arange(g.h) + .5) * g.py; x = g.oeste + (np.arange(g.w) + .5) * g.px
                    self.assertLess(float(np.abs(z - f(y[:, None], x[None])).max()), .05 * p * (300 + 200) / 110600, (p, r))   # menos del 5 % de lo que cambia en un píxel
            z = F._mosaico_grados(g, next(g.bloques()), 1, lambda la, lo: url(la, lo) if la == 20 else f'{t}/no_hay_{la}_{lo}.tif', remuestreo=Resampling.bilinear)
            self.assertTrue(np.isnan(z[0]).all()); self.assertTrue(np.isfinite(z[-1]).all())    # lo que falta queda sin dato, nunca en cero
            RJ.cerrar_archivos()

    def test_rejilla_metros(self):
        g = Rejilla(-104, 19, -103.9, 19.1, 10)
        self.assertAlmostEqual(g.res, 10, delta=.02); self.assertAlmostEqual(float(g.dy.mean()), 10, delta=.02)
        self.assertEqual(sum(int(v.width * v.height) for v in g.bloques()), g.pixeles)


if __name__ == '__main__':
    unittest.main()
