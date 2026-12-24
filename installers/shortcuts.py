"""Desktop icon and menu entry for an installed GeoMapLab, on Windows, macOS and Linux.

    python shortcuts.py             create them
    python shortcuts.py --remove    remove them (the program folder and your maps are never deleted)

Everything belongs to the current user: no administrator rights are needed.
"""
import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = json.loads((ROOT / 'geomaplab.json').read_text(encoding='utf-8'))
NAME, VERSION = f"GeoMapLab {APP['version']}", APP['version']
ENTRY, ICON = ROOT / APP['entry'], ROOT / APP['icon']
PUBLISHER = 'Integrity Research Program'

# ------------------------------------------------------------------ Windows
COMMON = r'''
$ErrorActionPreference = 'Stop'
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\' + $env:GML_NAME
$links = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) | ForEach-Object { Join-Path $_ ($env:GML_NAME + '.lnk') }
$sh = New-Object -ComObject WScript.Shell
$py = Join-Path $env:GML_ROOT '.venv\Scripts\pythonw.exe'
'''
CREATE = COMMON + r'''
foreach ($l in $links) {
  $s = $sh.CreateShortcut($l)
  $s.TargetPath = $py
  $s.Arguments = '"' + $env:GML_ENTRY + '"'
  $s.WorkingDirectory = $env:GML_ROOT
  $s.IconLocation = $env:GML_ICON
  $s.Description = $env:GML_NAME + ' - Integrity Research Program'
  $s.Save()
  $l
}
New-Item $key -Force | Out-Null
$v = @{ DisplayName = $env:GML_NAME; DisplayVersion = $env:GML_VERSION; Publisher = 'Integrity Research Program'; DisplayIcon = $env:GML_ICON; InstallLocation = $env:GML_ROOT
        UninstallString = '"' + $py + '" "' + (Join-Path $env:GML_ROOT 'shortcuts.py') + '" --remove' }
foreach ($k in $v.Keys) { Set-ItemProperty $key $k $v[$k] }
foreach ($k in 'NoModify', 'NoRepair') { Set-ItemProperty $key $k 1 -Type DWord }
'''
REMOVE = COMMON + r'''
foreach ($l in $links) { if ((Test-Path $l) -and $sh.CreateShortcut($l).TargetPath -eq $py) { Remove-Item $l; $l } }
if ((Test-Path $key) -and (Get-ItemProperty $key).InstallLocation -eq $env:GML_ROOT) { Remove-Item $key -Recurse }
'''


def powershell(script):
    env = {**os.environ, 'GML_ROOT': str(ROOT), 'GML_ENTRY': str(ENTRY), 'GML_ICON': str(ICON.with_suffix('.ico')), 'GML_NAME': NAME, 'GML_VERSION': VERSION}
    r = subprocess.run(['powershell', '-NoProfile', '-Command', '[Console]::OutputEncoding = [Text.Encoding]::UTF8\n' + script], env=env, capture_output=True, text=True, encoding='utf-8',
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        raise SystemExit(r.stderr)
    return r.stdout.split('\n')


# ------------------------------------------------------------------ macOS
def mac_paths():
    return Path.home() / 'Applications' / f'{NAME}.app', Path.home() / 'Desktop' / f'{NAME}.app'


def mac_create():
    app, link = mac_paths()
    shutil.rmtree(app, ignore_errors=True)
    (app / 'Contents' / 'MacOS').mkdir(parents=True)
    (app / 'Contents' / 'Resources').mkdir()
    run = app / 'Contents' / 'MacOS' / 'GeoMapLab'
    quote = lambda p: "'" + str(p).replace("'", "'\\''") + "'"
    run.write_text(f'#!/bin/sh\ncd {quote(ROOT)}\nexec {quote(ROOT / ".venv/bin/python")} -W ignore {quote(ENTRY)}\n', encoding='utf-8')
    run.chmod(0o755)
    try:
        from PIL import Image
        Image.open(ICON.with_suffix('.png')).convert('RGBA').resize((512, 512)).save(app / 'Contents' / 'Resources' / 'icon.icns')
    except Exception as e:                                            # an icon is not worth failing an installation
        print('icon:', e)
    with open(app / 'Contents' / 'Info.plist', 'wb') as f:
        plistlib.dump({'CFBundleName': NAME, 'CFBundleDisplayName': NAME, 'CFBundleIdentifier': f"org.integrityresearch.geomaplab.v{VERSION.replace('.', '-')}", 'CFBundleVersion': VERSION, 'CFBundleShortVersionString': VERSION,
                       'CFBundlePackageType': 'APPL', 'CFBundleExecutable': 'GeoMapLab', 'CFBundleIconFile': 'icon', 'NSHighResolutionCapable': True, 'LSUIElement': APP['window'] == 'browser'}, f)
    if link.is_symlink() or link.exists():
        link.unlink() if link.is_symlink() else None
    if link.parent.is_dir() and not link.exists():
        link.symlink_to(app)
    return [str(app), str(link)]


def mac_remove():
    app, link = mac_paths()
    if link.is_symlink():
        link.unlink()
    shutil.rmtree(app, ignore_errors=True)
    return [str(app)]


# ------------------------------------------------------------------ Linux
def linux_paths():
    menu = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'applications'
    try:
        desktop = Path(subprocess.run(['xdg-user-dir', 'DESKTOP'], capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        desktop = Path.home() / 'Desktop'
    f = f'geomaplab-{VERSION}.desktop'
    return menu / f, desktop / f if desktop != Path.home() else None


def linux_create():
    menu, desktop = linux_paths()
    quote = lambda p: '"' + str(p).replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('`', '\\`') + '"'
    text = '\n'.join(['[Desktop Entry]', 'Type=Application', f'Name={NAME}', 'Comment=Maps, terrain and geoscience reports by Integrity Research Program', f'Exec={quote(ROOT / ".venv/bin/python")} -W ignore {quote(ENTRY)}'.replace('%', '%%'),
                      f'Path={ROOT}', f"Icon={ICON.with_suffix('.png')}", 'Terminal=false', 'Categories=Science;Geoscience;Education;', ''])
    done = []
    for p in (menu, desktop):
        if p and (p == menu or p.parent.is_dir()):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding='utf-8')
            p.chmod(0o755)
            done.append(str(p))
    if desktop and desktop.exists() and shutil.which('gio'):          # GNOME asks before running a new icon otherwise
        subprocess.run(['gio', 'set', str(desktop), 'metadata::trusted', 'true'], capture_output=True)
    return done


def linux_remove():
    done = [str(p) for p in linux_paths() if p and p.exists()]
    for p in done:
        Path(p).unlink()
    return done


def confirm(text):
    """Only Windows opens this from its list of apps, without a terminal."""
    if os.name != 'nt' or '--yes' in sys.argv:
        return True
    import ctypes
    return ctypes.windll.user32.MessageBoxW(0, text, NAME, 0x24) == 6


if __name__ == '__main__':
    kind = 'win' if os.name == 'nt' else 'mac' if sys.platform == 'darwin' else 'linux'
    if '--remove' in sys.argv:
        if confirm(f'Remove the icons of {NAME}?\n\nYour maps and the program folder are not deleted:\n{ROOT}'):
            print(*(powershell(REMOVE) if kind == 'win' else mac_remove() if kind == 'mac' else linux_remove()), sep='\n')
            print(f'The program folder is still here. Delete it if you no longer want it:\n{ROOT}')
    else:
        print(*(powershell(CREATE) if kind == 'win' else mac_create() if kind == 'mac' else linux_create()), sep='\n')
