# GeoMapLab 0.6

The last version with classic windows and tabs. It works from a list of coordinates. Developed by and for Integrity Research Program. GPL-3.0.

**Install it** with the one-file installer for [Windows](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.6/GeoMapLab-0.6-Windows.cmd), [macOS](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.6/GeoMapLab-0.6-macOS.zip) or [Linux](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.6/GeoMapLab-0.6-Linux.sh).

## The tabs

1. **Location**: one place per line: name, latitude, longitude.
2. **DEM**: your OpenTopography key, the elevation dataset and the size of the region.
3. **Maps to generate**: 28 terrain maps and 3D exports (STL, OBJ, PLY), with presets.
4. **HD orthophoto**: mosaic from Esri, NAIP (USA), INEGI (Mexico), PNOA (Spain), SWISSIMAGE (Switzerland), PDOK (Netherlands), OpenAerialMap and Sentinel-2.
5. **Presentation**: what is drawn on each figure.
6. **Geosciences**: geology, soils, surface temperature, land cover, spectral indices, deposits, volcanoes and earthquakes. No key needed.
7. **Next passes**: when Sentinel-1, Sentinel-2 and Landsat return.
8. **Field**: import CSV, GPX, KML/KMZ, GeoJSON or photos with GPS and compare their elevation with Copernicus GLO-30. Relief, profile, basin, lineaments and volume tools.
9. **Report**: PDF report, export to QGIS (`.gpkg`) and Google Earth (`.kmz`), and validation of the calculations.

Only the terrain maps of tab 3 need an OpenTopography key. Each output folder has a `traceability.json` with the source, license, date, resolution and SHA-256 of each file.

## The PDF report

It uses LaTeX. Install [Tectonic](https://tectonic-typesetting.github.io), then run once, with a connection, in the program folder: `python preparar_latex.py`. After that, reports are made offline. The template is `plantilla/informe.tex`.

## Fixed in this version

- Profile and plan curvature used the wrong slope factor (up to 17 times off in the test case).
- The drainage network counted some cells more than once.
- The UTM reprojection filled the corners with 0 m.
- The orthophoto resolution is given in meters on the ground (it was inflated by 1/cos(latitude)).
- The orthophoto keeps the capture date separate from the generation date.

## Limits

- Next passes are predicted from the orbital cycle; a mission may skip one. Commercial satellites publish no schedule.
- Iron oxide, clay and ferrous indices are spectral anomalies, **not** mineral concentrations.
- Soils (SoilGrids, 250 m) are a statistical model and the geology (Macrostrat) is regional. MRDS has not been updated since 2011.
- The free Open-Meteo service is for non-commercial use only, and Esri has its own terms.

## Public edition

English, the API key in the system vault instead of a text file, macOS and Linux. A key saved by an earlier version is moved to the vault and removed from its file.

To run it from the source: `pip install -r requirements.txt` and `python launcher.py`. Tests: `python -m unittest discover -s tests`
