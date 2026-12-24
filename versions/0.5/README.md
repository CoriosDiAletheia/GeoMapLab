# GeoMapLab 0.5

The oldest version that was kept: terrain maps, HD orthophotos and 3D meshes from a list of coordinates. Developed by and for Integrity Research Program. GPL-3.0.

**Install it** with the one-file installer for [Windows](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.5/GeoMapLab-0.5-Windows.cmd), [macOS](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.5/GeoMapLab-0.5-macOS.zip) or [Linux](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.5/GeoMapLab-0.5-Linux.sh).

> Exporting STL, OBJ or PLY can freeze this version with large areas. [0.5.1](../0.5.1) fixes it.

## The tabs

1. **Location**: one place per line: name, latitude, longitude.
2. **DEM**: your OpenTopography key, the elevation dataset and the size of the region.
3. **Maps to generate**: 28 terrain maps and 3D exports, with presets.
4. **HD orthophoto**: mosaic from Esri, NAIP (USA), INEGI (Mexico) and Sentinel-2, with blending and tone matching. No key needed.
5. **Presentation**: markers, scale, north arrow, grid, attribution and title, or only the image.

## Public edition

English, the API key in the system vault instead of a text file, macOS and Linux.

To run it from the source: `pip install -r requirements.txt` and `python launcher.py`.
