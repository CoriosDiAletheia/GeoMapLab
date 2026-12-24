"""Pruebas sin red:  python -m unittest discover -s tests"""
import datetime as dt
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from captura import SIN_FECHA, resumen_fechas, zoom_esri
from orthophoto import calcular_pixeles_objetivo, orden_fuentes_automatico
from proximas_tomas import UTC, proyectar
from utils import region_from_center


class Resolucion(unittest.TestCase):
    def test_es_metros_sobre_el_terreno_en_cualquier_latitud(self):
        for latitud in (0, 19.41, 46.9, 60):
            region = region_from_center(latitud, -103.65, 3, 3)
            _w, _h, m_por_px = calcular_pixeles_objetivo(region, "pixeles_lado", 3000)
            self.assertAlmostEqual(m_por_px, 1.0, places=3, msg=f"latitud {latitud}")


class Fechas(unittest.TestCase):
    def test_resumen(self):
        self.assertEqual(resumen_fechas([]), SIN_FECHA)
        self.assertEqual(resumen_fechas(["2026-03-02", "2026-03-02"]), "2026-03-02")
        self.assertEqual(resumen_fechas(["2026-03-15", "2024-01-03"]), "2024-01-03 to 2026-03-15")

    def test_zoom(self):
        self.assertEqual(zoom_esri(0.5637, 19.41), 18)
        self.assertEqual(zoom_esri(156543.03392 * math.cos(math.radians(19.41)) / 2 ** 12, 19.41), 12)


class Orbitas(unittest.TestCase):
    def test_proyecta_el_ciclo(self):
        ahora = dt.datetime(2026, 1, 25, tzinfo=UTC)
        tomas = [dt.datetime(2026, 1, d, 17, 38, tzinfo=UTC) for d in (21, 11, 1)]
        futuras, confianza = proyectar(tomas, 10, ahora, ahora + dt.timedelta(days=20))
        self.assertEqual([f.day for f in futuras], [31, 10])
        self.assertEqual(confianza, "high")

    def test_descarta_orbitas_abandonadas(self):
        ahora = dt.datetime(2026, 6, 1, tzinfo=UTC)
        self.assertEqual(proyectar([dt.datetime(2026, 1, 1, tzinfo=UTC)], 10, ahora, ahora + dt.timedelta(days=20))[0], [])


class Fuentes(unittest.TestCase):
    def test_orden_automatico(self):
        self.assertEqual(orden_fuentes_automatico(region_from_center(19.4, -103.6, 1)),
                         ["Esri World Imagery (global)", 'INEGI orthophoto (Mexico)'])
        self.assertEqual(orden_fuentes_automatico(region_from_center(46.9, 7.4, 1))[0], 'SWISSIMAGE (Switzerland)')
        self.assertEqual(orden_fuentes_automatico(region_from_center(-23.5, -69, 1)), ["Esri World Imagery (global)"])


if __name__ == "__main__":
    unittest.main()
