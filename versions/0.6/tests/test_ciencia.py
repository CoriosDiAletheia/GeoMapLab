"""Pruebas sin red de la version cientifica. Ejecutar: python -m unittest discover -s tests"""
import sqlite3
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")

import numpy as np

import campo
import formatos
import informe_pdf
import relieve
import trazabilidad
import validacion
from utils import region_from_center


class TestCalculos(unittest.TestCase):
    def test_validacion_completa(self):
        fallan = [c["prueba"] for c in validacion.ejecutar() if not c["pasa"]]
        self.assertEqual(fallan, [])

    def test_volumen_de_una_loma(self):
        region = region_from_center(19.0, -104.0, 1.0, 1.0)
        z = np.zeros((100, 100))
        z[40:60, 40:60] = 10  # bloque de 200 x 200 x 10 m
        d = region["north"] - region["south"], region["east"] - region["west"]
        esquinas = [(region["north"] - d[0] * f, region["west"] + d[1] * c) for f, c in ((.2, .2), (.2, .8), (.8, .8), (.8, .2))]
        datos = relieve.volumen(z, region, esquinas)
        self.assertAlmostEqual(datos["volumen_sobre_base_m3"], 400_000, delta=1)


class TestCampoYFormatos(unittest.TestCase):
    def test_importar_csv_y_exportar_gpkg(self):
        with tempfile.TemporaryDirectory() as temporal:
            carpeta = Path(temporal)
            csv = carpeta / "p.csv"
            csv.write_text("Nombre;Latitud;Longitud;Altitud;tipo\nM1;19.5;-103.6;2400;basalto\n", encoding="utf-8")
            puntos = campo.importar(csv)
            self.assertEqual((puntos[0]["elevacion"], puntos[0]["atributos"]), (2400.0, {"tipo": "basalto"}))
            campo.guardar(puntos, carpeta / "field")
            rutas, _ = formatos.exportar_proyecto(carpeta)
            gpkg = next(r for r in rutas if r.endswith(".gpkg"))
            con = sqlite3.connect(gpkg)
            try:
                self.assertEqual(con.execute("SELECT nombre, tipo FROM field_points").fetchone(), ("M1", "basalto"))
            finally:
                con.close()

    def test_coordenada_imposible(self):
        with tempfile.TemporaryDirectory() as temporal:
            csv = Path(temporal) / "p.csv"
            csv.write_text("lat,lon\n95,0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                campo.importar(csv)


class TestInforme(unittest.TestCase):
    def test_escape_latex(self):
        self.assertEqual(informe_pdf.tex("50% & M_1 >=4"), r"50\% \& M\_1 $\geq$4")

    def test_trazabilidad_reemplaza(self):
        with tempfile.TemporaryDirectory() as temporal:
            archivo = Path(temporal) / "a.png"
            archivo.write_bytes(b"x")
            for _ in range(2):
                trazabilidad.registrar([archivo], "mapa", ["cop30"])
            self.assertEqual(len(trazabilidad.leer(temporal)), 1)


if __name__ == "__main__":
    unittest.main()
