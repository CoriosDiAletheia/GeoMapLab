"""Deja el compilador LaTeX dentro del programa (vendor/tectonic). Se ejecuta una sola vez.

Copia el ejecutable de Tectonic y compila un informe de prueba para llenar su cache de paquetes;
despues de eso los informes se compilan sin instalar nada y sin conexion.
"""
from __future__ import annotations
import shutil
import sys
import tempfile
from pathlib import Path

import informe_pdf


def buscar_tectonic() -> Path | None:
    hallado = shutil.which("tectonic")
    local = Path.home() / "AppData" / "Local" / "Programs" / "tectonic" / "tectonic.exe"
    return Path(hallado) if hallado else local if local.exists() else None


def main() -> None:
    if not informe_pdf.TECTONIC.exists():
        origen = buscar_tectonic()
        if origen is None:
            sys.exit('Tectonic was not found. Download it from https://tectonic-typesetting.github.io and run this again.')
        informe_pdf.TECTONIC.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(origen, informe_pdf.TECTONIC)
    print('Compiling a test report to fill the cache...')
    with tempfile.TemporaryDirectory() as temporal:
        sitio = {"nombre": 'Test', "lat": 19.5126, "lon": -103.6174}
        informe_pdf.generar(Path(temporal), sitio, observaciones='Installation test: ° ± ² ≥ ₂ ñ á.', en_linea=True)
    print(f"Done. Compiler included in {informe_pdf.TECTONIC.parent}")


if __name__ == "__main__":
    main()
