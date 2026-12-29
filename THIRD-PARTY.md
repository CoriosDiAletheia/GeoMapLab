# Third-party components

These files travel inside the versions and keep their own licenses. All are compatible with GPL-3.0.

| Component | Where | License |
|---|---|---|
| [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js) | `versions/1.*/web/lib/maplibre-gl.*` | BSD-3-Clause, © MapLibre contributors and Mapbox |
| [geotiff.js](https://github.com/geotiffjs/geotiff.js) | `versions/1.*/web/lib/geotiff.js` | MIT, © EOX IT Services GmbH |
| [Inter](https://github.com/rsms/inter) | `fonts`, `fuentes` | [SIL OFL 1.1](docs/OFL-1.1.txt), © The Inter Project Authors |
| [Big Shoulders](https://github.com/xotypeco/big_shoulders) | `fonts`, `fuentes` | [SIL OFL 1.1](docs/OFL-1.1.txt), © The Big Shoulders Project Authors |
| [IBM Plex Mono](https://github.com/IBM/plex) | `fonts`, `fuentes` | [SIL OFL 1.1](docs/OFL-1.1.txt), © IBM Corp., with Reserved Font Name "Plex" |
| Night lights | `versions/1.*/web/luces.jpg` | NASA Black Marble, public domain |
| Earth surface, clouds and night lights of 1.3 | `versions/1.3.*/web/tierra/` | NASA Blue Marble Next Generation, VIIRS NOAA-20 corrected reflectance (2024-09-21) and Black Marble 2016, from NASA GIBS (EOSDIS); free to use, with credit |
| Orbits of active satellites in 1.3 | `versions/1.3.*/web/tierra/orbitas.bin` | General perturbations data from [CelesTrak](https://celestrak.org), 2026-12-29; free to use, with credit |
| Satellite models of 1.3 | `versions/1.3.*/web/satelites/` | Made for this project in Blender (`tools/satellites`), GPL-3.0. Public photographs and drawings were used only as reference |

## Inside the phone apps

Their source is not in this repository: `mobile/build.py` downloads it from the Pyodide distribution and checks its fingerprint.

| Component | License |
|---|---|
| [Pyodide](https://github.com/pyodide/pyodide) 314.0.8 | MPL-2.0 |
| [Python](https://www.python.org) 3.14 | PSF License |
| [NumPy](https://numpy.org), [SciPy](https://scipy.org), [Shapely](https://github.com/shapely/shapely), [Rasterio](https://github.com/rasterio/rasterio), [Affine](https://github.com/rasterio/affine), [cligj](https://github.com/mapbox/cligj), [Click](https://github.com/pallets/click), [ContourPy](https://github.com/contourpy/contourpy) | BSD-3-Clause |
| [pyproj](https://github.com/pyproj4/pyproj), [PROJ](https://proj.org), [GDAL](https://gdal.org), [attrs](https://github.com/python-attrs/attrs), [six](https://github.com/benjaminp/six) | MIT |
| [GEOS](https://libgeos.org) | LGPL-2.1 |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU |
| [certifi](https://github.com/certifi/python-certifi) | MPL-2.0 |
| [XZ for Java](https://tukaani.org/xz/java.html) 1.10 (Android) | 0BSD |
| `infra.bin`: infrastructure of Mexico (full Android app and iPhone app) | © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Adapted: a selection with simplified lines, made by `mobile/tools/infra.py`, under the same license |

## Installers

Downloaded by the installers, not included here: Python (PSF License), [uv](https://github.com/astral-sh/uv) on macOS and Linux (MIT or Apache-2.0), and the libraries listed in the `requirements.txt` of each version.
