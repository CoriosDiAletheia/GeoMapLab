"""Crea el acceso directo de GeoMapLab en el escritorio."""
import os
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ORDEN = r'''
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'GeoMapLab.lnk'))
$s.TargetPath = Join-Path $env:GML '.venv\Scripts\pythonw.exe'
$s.Arguments = '"' + (Join-Path $env:GML 'iniciar.pyw') + '"'
$s.WorkingDirectory = $env:GML
$s.IconLocation = Join-Path $env:GML 'web\icono.ico'
$s.Description = 'GeoMapLab - Integrity Research Program'
$s.Save()
$s.FullName
'''
r = subprocess.run(['powershell', '-NoProfile', '-Command', ORDEN], env={**os.environ, 'GML': str(RAIZ)}, capture_output=True, text=True)
if r.returncode:
    raise SystemExit(r.stderr)
print('Acceso directo:', r.stdout.strip())
