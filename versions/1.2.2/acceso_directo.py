"""Registra GeoMapLab como app de Windows: menú Inicio, escritorio y lista de aplicaciones instaladas.

Con --quitar deshace lo anterior. Nunca toca la carpeta del programa ni los mapas. Todo es de este usuario: no pide permisos de administrador.
"""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
from motor import VERSION  # noqa: E402

COMUN = r'''
$ErrorActionPreference = 'Stop'
$clave = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GeoMapLab'
$accesos = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) | ForEach-Object { Join-Path $_ 'GeoMapLab.lnk' }
$sh = New-Object -ComObject WScript.Shell
$py = Join-Path $env:GML '.venv\Scripts\pythonw.exe'
'''
PONER = COMUN + r'''
foreach ($a in $accesos) {
  $s = $sh.CreateShortcut($a)
  $s.TargetPath = $py
  $s.Arguments = '"' + (Join-Path $env:GML 'iniciar.pyw') + '"'
  $s.WorkingDirectory = $env:GML
  $s.IconLocation = Join-Path $env:GML 'web\icono.ico'
  $s.Description = "GeoMapLab $env:GML_V - Integrity Research Program"
  $s.Save()
  $a
}
New-Item $clave -Force | Out-Null
$v = @{ DisplayName = 'GeoMapLab'; DisplayVersion = $env:GML_V; Publisher = 'Integrity Research Program'; DisplayIcon = (Join-Path $env:GML 'web\icono.ico'); InstallLocation = $env:GML
        UninstallString = '"' + $py + '" "' + (Join-Path $env:GML 'acceso_directo.py') + '" --quitar' }
foreach ($k in $v.Keys) { Set-ItemProperty $clave $k $v[$k] }
foreach ($k in 'NoModify', 'NoRepair') { Set-ItemProperty $clave $k 1 -Type DWord }
"Aplicaciones instaladas: GeoMapLab $env:GML_V"
'''
QUITAR = COMUN + r'''
foreach ($a in $accesos) { if ((Test-Path $a) -and $sh.CreateShortcut($a).TargetPath -eq $py) { Remove-Item $a; $a } }
if ((Test-Path $clave) -and (Get-ItemProperty $clave).InstallLocation -eq $env:GML) { Remove-Item $clave -Recurse; 'Aplicaciones instaladas' }
'''


def corre(orden):
    r = subprocess.run(['powershell', '-NoProfile', '-Command', '[Console]::OutputEncoding = [Text.Encoding]::UTF8\n' + orden], env={**os.environ, 'GML': str(RAIZ), 'GML_V': VERSION},
                       capture_output=True, text=True, encoding='utf-8', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        raise SystemExit(r.stderr)
    return r.stdout.strip()


def pregunta(texto, tipo):
    return ctypes.windll.user32.MessageBoxW(0, texto, 'GeoMapLab', tipo)


if __name__ == '__main__':
    if '--quitar' in sys.argv:
        if pregunta('¿Quitar GeoMapLab del menú Inicio, del escritorio y de la lista de aplicaciones?\n\nTus mapas, tus áreas y la carpeta del programa no se borran.', 0x24) == 6:
            corre(QUITAR)
            pregunta(f'Listo. El programa y tus datos siguen en:\n{RAIZ}\n\nSi ya no los quieres, borra esa carpeta a mano.', 0x40)
    else:
        print(corre(PONER))
