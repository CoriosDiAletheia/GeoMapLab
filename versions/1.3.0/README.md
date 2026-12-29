# GeoMapLab 1.3.0

The recommended version. Outline an area on the map, name it, choose from 59 maps and get clean images, technical sheets, GeoTIFF files and PDF reports. Developed by and for Integrity Research Program. GPL-3.0.

**Install it** with the one-file installer for [Windows](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v1.3.0/GeoMapLab-1.3.0-Windows.cmd), [macOS](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v1.3.0/GeoMapLab-1.3.0-macOS.zip) or [Linux](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v1.3.0/GeoMapLab-1.3.0-Linux.sh). The [main page](https://github.com/CoriosDiAletheia/GeoMapLab#download) explains the warnings of each system.

## Use it

1. **Areas**: draw a polygon, rectangle, circle or strip, type coordinates, or import GeoJSON, KML, GPX or CSV.
2. **Maps**: choose the maps and the resolution. *Automatic*, *Real detail* and *Finest* work for any area; each map shows its size, its download and its limit.
3. **Results**: see, filter and open what you made. Each area has its own folder, by default in `GeoMapLab` inside your user folder:

| Folder | Contents |
|---|---|
| `1_graphics` | the clean images |
| `2_sheets` | the same images as technical sheets, with scale, legend, source and dates |
| `3_data` | GeoTIFF with values and with color, GeoJSON, CSV and `statistics.csv` |
| `4_reports` | area reports in PDF and HTML, with tables and the outline |

**Site details** gathers the elevation, geology, soil, climate, volcanoes, earthquakes and mines around any point, and its past and future satellite photos. **Settings** has the results folder, the language, the API keys and the infrastructure database.

## The 59 maps

- **Imagery**: satellite mosaic, natural color, color infrared, shortwave infrared, geological composite.
- **Terrain**: shaded relief, slope, aspect, contour lines, ruggedness, lineaments, topographic profile, volume, 3D model (STL).
- **Water**: channels and basins, topographic wetness, vegetation moisture, surface water, historical water, flood frequency and wetness from radar, daily water balance (subsurface, runoff, waterlogging).
- **Climate**: rainfall and temperature normals, rainfall and soil moisture of a period, surface temperature.
- **Land and soil**: land cover, NDVI, built-up, bare soil, seven soil properties at six depths.
- **Surface minerals**: iron oxides, ferric iron, ferrous minerals, clays, gossan. Indicators, not concentrations.
- **Infrastructure (Mexico)**: infrastructure and pipelines with their margin of error.
- **Suitability and risk**: 12 crops, livestock, foundations, exposure to contamination.
- **Change and risk**: change between two dates (vegetation, water, built-up), burned areas (dNBR), landslide susceptibility, soil loss (RUSLE).
- **Planning**: solar potential with terrain shadows, viewshed, least-effort route, dam sites.

The last two groups are screening tools with published methods and their limits written on each sheet. They do not replace a professional study.

## Long jobs

- Time left for the current map and for the whole batch. It learns from this computer.
- Pause between maps, open each map as soon as it is ready, and see processor, memory and disk while it works.
- If the app or the computer closes halfway, GeoMapLab offers to continue with the missing maps. Failed maps show their reason and can be repeated on their own.
- Maps that cannot work with the chosen area or options say so before starting.
- The computer does not sleep while it calculates, and a notification tells you when it ends. Both can be turned off in *Settings*, where the animation can also be set to automatic, high, light or off.

## Terrain sources

Copernicus 30 m works anywhere without a key. INEGI 5 m covers Mexico without a key. NASADEM, SRTM GL1, ALOS World 3D, GEDTM30, ANADEM (South America), EU-DTM (Europe) and USGS 3DEP 10 m (United States) use your own free [OpenTopography](https://portal.opentopography.org/requestService?service=api) key. Choose them in *Maps → Dates, clouds and calculation options*.

## Infrastructure database (Mexico)

*Infrastructure → Create database* downloads about 650 MB from OpenStreetMap once and takes several minutes. Then 1.6 million features can be browsed offline. It needs the `osmium` library, which Smart App Control blocks on some Windows computers; everything else works there.

## What was new

- **1.3.0**: the window no longer freezes during very heavy jobs; new Earth with NASA imagery, real clouds with shadows and atmosphere; five satellites modeled in Blender; sharp camera view from edge to edge; eight new maps; time left, pause, resume, retry, notification and resource monitor; the satellite search shows every active satellite in low Earth orbit as a live network of points (orbits from [CelesTrak](https://celestrak.org), refreshed at most once a day); the engine opens quickly and keeps its share of the processor even when the computer is busy.
- **1.2.2**: renaming an area renames its results folder; site details fixed.
- **1.2.1**: very large maps no longer fail and use half the memory or less; downloads go to a temporary folder that is deleted after each run; version shown next to the name.
- **1.2**: the calculation engine is a separate process that closes when idle; minimum resolution of each map with its reason; refinement that preserves the mean of each original pixel; orbital animation with the real sun, night infrared and satellite handover.
- **Public edition**: English and Spanish, API keys in the system vault, seven more terrain sources, macOS and Linux.

## Code

| Path | What it does |
|---|---|
| `iniciar.pyw` | opens the engine and the window |
| `motor/portero.py` | light local server, only for this computer |
| `motor/taller.py`, `api.py` | the calculation process |
| `motor/productos.py`, `extra.py`, `estudios.py`, `catalogo.py` | the maps |
| `motor/terreno.py` | sun, visibility, routes, dams, soil and slopes; checked against known solutions |
| `motor/lote.py` | unfinished batches and time estimates |
| `motor/fuentes.py`, `inegi.py`, `opentopo.py`, `clima.py` | the data sources |
| `motor/claves.py`, `idioma.py`, `sistema.py` | API keys, language, differences between systems |
| `web/` | the window: MapLibre, no framework |
| `locales/en.json` | the translation |
| `web/js/orbita-motor.js`, `web/tierra/`, `web/satelites/` | the waiting animation: engine, Earth textures and satellites |
| `pruebas/` | the tests: `python -m unittest discover -s pruebas -t .`; `pruebas/fps/banco.py` measures the animation |

To run it from the source: `pip install -r requirements.txt` and `python iniciar.pyw`.
