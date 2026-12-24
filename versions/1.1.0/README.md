# GeoMapLab 1.1.0

The first version with a map window, named areas and area reports. [1.2.2](../1.2.2) does the same with less memory and handles larger maps: use it unless you need this one. Developed by and for Integrity Research Program. GPL-3.0.

**Install it** with the one-file installer for [Windows](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v1.1.0/GeoMapLab-1.1.0-Windows.cmd), [macOS](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v1.1.0/GeoMapLab-1.1.0-macOS.zip) or [Linux](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v1.1.0/GeoMapLab-1.1.0-Linux.sh).

## What it has

- Areas with a name: polygon, rectangle, circle, strip, coordinates, or imported from GeoJSON, KML, GPX and CSV.
- The same 51 maps as 1.2.2, clean and as technical sheets, with GeoTIFF, GeoJSON and CSV.
- Area reports in PDF: terrain, land cover, climate, soil, geology, earthquakes and infrastructure.
- Copernicus 30 m terrain anywhere and INEGI 5 m in Mexico without a key; more sources with your OpenTopography key.
- Sentinel-1 radar, daily water balance, crop and livestock suitability, foundations, contamination and pipelines.
- English and Spanish. This version changes language when you close it and open it again.

## Differences from 1.2.2

- It calculates in a single process, so very large maps may run out of memory.
- Asking for more detail than the data have only interpolates; 1.2.2 refines and says so on the sheet.
- Downloads stay in `datos/cache` and are not deleted after each run.

## Public edition

English by default, API keys in the system vault, macOS and Linux, and a fix: the app no longer fails to open when Windows blocks the `osmium` library, which is only needed to create the infrastructure database.

To run it from the source: `pip install -r requirements.txt` and `python iniciar.pyw`. Tests: `python -m unittest discover -s pruebas -t .`
