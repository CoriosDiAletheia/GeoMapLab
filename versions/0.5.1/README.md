# GeoMapLab 0.5.1

Version [0.5](../0.5) with its official patch, which fixes two freezes in the 3D exports. Developed by and for Integrity Research Program. GPL-3.0.

**Install it** with the one-file installer for [Windows](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.5.1/GeoMapLab-0.5.1-Windows.cmd), [macOS](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.5.1/GeoMapLab-0.5.1-macOS.zip) or [Linux](https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v0.5.1/GeoMapLab-0.5.1-Linux.sh).

## What the patch fixes

- **Exporting STL, OBJ or PLY froze the app.** The mesh was built one triangle at a time: an 800 × 800 pixel terrain has about 1.28 million triangles and took minutes or hours. `exporters.py` now builds it in blocks with NumPy, in the same format and at the same resolution.
- **"Interactive 3D (PyVista)" hung the app.** Its window was opened from a background thread, which graphic toolkits do not allow. It is now opened from the main thread (`generation.py` and `ui.py`).

The patch was kept as three pieces: a new `exporters.py` and written instructions for the other two files. This folder has them applied. Everything else is the same as in 0.5.

## Public edition

English, the API key in the system vault instead of a text file, macOS and Linux.

To run it from the source: `pip install -r requirements.txt` and `python launcher.py`.
