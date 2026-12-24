"""What changes between Windows, macOS and Linux: opening files, finding a browser, memory, message boxes and processes."""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
from pathlib import Path

WIN, MAC = os.name == 'nt', sys.platform == 'darwin'
# En macOS, duplicar un proceso que ya usó el llavero o la red del sistema mata al duplicado antes de empezar.
# Sin cerrar archivos ni cambiar de carpeta, Python usa posix_spawn, que no duplica nada. Los archivos de Python no se heredan de todos modos.
DIRECTO = {'close_fds': False} if MAC else {}


def abrir(ruta) -> None:
    """Abre una carpeta o un archivo con el programa de siempre."""
    if WIN:
        os.startfile(ruta)
    else:
        subprocess.Popen(['/usr/bin/open' if MAC else 'xdg-open', str(ruta)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **(DIRECTO or {'start_new_session': True}))


def navegador():
    """Un navegador basado en Chromium: abre la app en su propia ventana y hace los PDF. None si no hay."""
    if WIN:
        for v in ('ProgramFiles(x86)', 'ProgramFiles', 'LocalAppData'):
            for r in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe', 'BraveSoftware/Brave-Browser/Application/brave.exe'):
                p = Path(os.environ.get(v, 'C:/')) / r
                if p.exists():
                    return p
    elif MAC:
        for b in (Path('/Applications'), Path.home() / 'Applications'):
            for n in ('Google Chrome', 'Microsoft Edge', 'Brave Browser', 'Chromium'):
                p = b / f'{n}.app' / 'Contents' / 'MacOS' / n
                if p.exists():
                    return p
    else:
        for n in ('google-chrome', 'google-chrome-stable', 'microsoft-edge', 'microsoft-edge-stable', 'brave-browser', 'chromium', 'chromium-browser'):
            p = shutil.which(n)
            if p:
                return Path(p)
    return None


def perfil(navegador_, datos: Path) -> Path:
    """Carpeta del perfil de la ventana. El Chromium de Snap no puede escribir en carpetas ocultas."""
    if 'chromium' in str(navegador_) and Path('/snap/chromium').exists():
        return Path.home() / 'snap' / 'chromium' / 'common' / 'GeoMapLab'
    return datos / 'ventana'


def aviso(texto: str) -> None:
    """Mensaje cuando la app no pudo abrir y no hay ventana donde decirlo."""
    print(texto, file=sys.stderr)
    try:
        if WIN:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, texto, 'GeoMapLab', 0x10)
        elif MAC:
            subprocess.run(['/usr/bin/osascript', '-e', 'on run a', '-e', 'display alert "GeoMapLab" message (item 1 of a)', '-e', 'end run', texto], timeout=600, check=False, **DIRECTO)
        else:
            for c in (['zenity', '--error', '--no-markup', '--text', texto], ['kdialog', '--error', texto], ['notify-send', 'GeoMapLab', texto]):
                if shutil.which(c[0]):
                    subprocess.run(c, timeout=600, check=False)
                    break
    except (OSError, subprocess.SubprocessError):
        pass


def python() -> str:
    """El intérprete con salida de texto (en Windows, python.exe y no pythonw.exe)."""
    p = Path(sys.executable)
    q = p.with_name('python.exe')
    return str(q if WIN and q.exists() else p)


def lanzar(modulo: str, raiz: Path, entorno: dict, *args, **kw) -> subprocess.Popen:
    """Abre otro proceso del programa. En Windows, sin consola y con prioridad baja."""
    orden, e = [python(), '-W', 'ignore', '-m', modulo, *args], {**os.environ, 'PYTHONUTF8': '1', **entorno}
    if MAC:
        return subprocess.Popen(orden, env={**e, 'PYTHONPATH': str(raiz)}, **DIRECTO, **kw)
    return subprocess.Popen(orden, cwd=raiz, env=e, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0), **kw)


def bajar_prioridad() -> None:
    """Un cálculo largo no debe entorpecer lo demás. En Windows se pide al crear el proceso."""
    if not WIN:
        try:
            os.nice(5)
        except OSError:
            pass


def vive(pid: int) -> bool:
    if WIN:
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)
        if not h:
            return False
        r = k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102
        k.CloseHandle(ctypes.c_void_p(h))
        return r
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def memoria_libre_mb() -> float:
    try:
        if WIN:
            import ctypes

            class E(ctypes.Structure):
                _fields_ = [('n', ctypes.c_ulong), ('carga', ctypes.c_ulong), *[(x, ctypes.c_ulonglong) for x in ('total', 'libre', 'tp', 'lp', 'tv', 'lv', 'lx')]]
            e = E()
            e.n = ctypes.sizeof(e)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
            return e.libre / 1048576
        if MAC:
            t = subprocess.run(['/usr/bin/vm_stat'], capture_output=True, text=True, timeout=10, **DIRECTO).stdout
            pagina = int(t.split('page size of ')[1].split()[0])
            n = {l.split(':')[0]: int(l.split(':')[1].strip(' .')) for l in t.splitlines()[1:] if ':' in l and l.split(':')[1].strip(' .').isdigit()}
            return sum(n.get(f'Pages {k}', 0) for k in ('free', 'inactive', 'speculative', 'purgeable')) * pagina / 1048576
        for l in Path('/proc/meminfo').read_text().splitlines():
            if l.startswith('MemAvailable'):
                return int(l.split()[1]) / 1024
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return 4096.0
