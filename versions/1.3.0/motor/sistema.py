"""What changes between Windows, macOS and Linux: opening files, finding a browser, memory, message boxes and processes."""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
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
    """Abre otro proceso del programa. En Windows, sin consola. Abre con prioridad normal, aunque quien lo pide la tenga baja:
    con la computadora ocupada, cargar las librerías con prioridad baja tardaba minutos. Al calcular, cada uno la baja."""
    orden, e = [python(), '-W', 'ignore', '-m', modulo, *args], {**os.environ, 'PYTHONUTF8': '1', **entorno}
    if MAC:
        return subprocess.Popen(orden, env={**e, 'PYTHONPATH': str(raiz)}, **DIRECTO, **kw)
    return subprocess.Popen(orden, cwd=raiz, env=e, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'NORMAL_PRIORITY_CLASS', 0), **kw)


def bajar_prioridad() -> None:
    """Un cálculo largo no debe entorpecer lo demás. Se llama al empezar a calcular, no al abrir."""
    global _baja
    if WIN:
        _clase_prioridad(0x4000)
    elif not _baja:                                                   # nice se acumula: una sola vez
        try:
            os.nice(5)
        except OSError:
            pass
    _baja = True


def prioridad_normal() -> None:
    """Al terminar el cálculo. Fuera de Windows un proceso no puede volver a subirla, y se queda como estaba."""
    if WIN:
        _clase_prioridad(0x20)


@contextmanager
def cede_el_paso(cada: float = 10):
    """Prioridad baja mientras se calcula. Pero si otros programas acaparan el procesador, con prioridad baja no tocaría casi nada
    y un mapa de minutos duraría horas: entonces se reparte por igual. Se revisa solo mientras hay trabajo."""
    import threading
    import time
    alto, nucleos = threading.Event(), os.cpu_count() or 1

    def vigila():
        antes, t, pocas = time.process_time(), time.monotonic(), 0
        c = _Uso()
        while not alto.wait(cada):
            ya, u = time.process_time(), time.monotonic()
            mio, antes, t = (ya - antes) / (u - t) / nucleos, ya, u
            pocas = pocas + 1 if (c.uso() or 0) > 88 and mio < .3 else 0
            if pocas >= 2 and not alto.is_set():
                prioridad_normal()
                return
    bajar_prioridad()
    if WIN:
        threading.Thread(target=vigila, daemon=True).start()
    try:
        yield
    finally:
        alto.set()
        prioridad_normal()


_baja = False


def _clase_prioridad(clase: int) -> None:
    import ctypes
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), clase)


def terminar() -> None:
    """Cierra este proceso ya. En Windows, la salida normal avisa a cada librería, y si un hilo murió con un candado tomado
    se queda esperando para siempre: el motor quedaba colgado, con su memoria y sus archivos."""
    if WIN:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), 0)
    os._exit(0)


def version_de_windows() -> None:
    """Deja puesta la versión del sistema. Una librería la pregunta al cargarse y Python, para saberla, consulta WMI y abre una consola."""
    if not WIN:
        return
    import platform
    try:
        v = sys.getwindowsversion()
        m = os.environ.get('PROCESSOR_ARCHITEW6432') or os.environ.get('PROCESSOR_ARCHITECTURE') or 'AMD64'
        platform._uname_cache = platform.uname_result('Windows', os.environ.get('COMPUTERNAME', ''), '11' if v.build >= 22000 else '10', f'{v.major}.{v.minor}.{v.build}', m)
    except (AttributeError, TypeError):                               # otra versión de Python: se pregunta como siempre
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


# ---------------------------------------------------------------- recursos, energía y avisos
class _Uso:
    """Uso del procesador de toda la computadora desde la consulta anterior, en %."""

    def __init__(self):
        self.antes = 0, 0

    def uso(self) -> float | None:
        try:
            if WIN:
                import ctypes
                a = [ctypes.c_ulonglong() for _ in range(3)]
                ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, a))
                libre, todo = a[0].value, a[1].value + a[2].value     # el tiempo de «kernel» ya incluye el libre
                (l0, t0), self.antes = self.antes, (libre, todo)
                return None if not t0 or todo <= t0 else round(min(100, max(0, 100 * (1 - (libre - l0) / (todo - t0)))))
            return round(min(100, 100 * os.getloadavg()[0] / (os.cpu_count() or 1)))
        except (OSError, AttributeError):
            return None


_monitor = _Uso()


def memoria_total_mb() -> float:
    try:
        if WIN:
            import ctypes
            k = ctypes.c_ulonglong()
            ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(k))
            return k.value / 1024
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1048576
    except (OSError, ValueError, AttributeError):
        return 0.0


_recursos: dict = {}


def recursos(donde: Path) -> dict:
    """Procesador, memoria y disco para el monitor. Se mide como mucho una vez cada dos segundos."""
    import time
    if time.time() - _recursos.get('t', 0) > 2:
        _recursos.update(t=time.time(), cpu=_monitor.uso(), ram_libre=round(memoria_libre_mb()), ram=round(memoria_total_mb()), disco=round(shutil.disk_usage(donde).free / 1e9, 1))
    return {k: v for k, v in _recursos.items() if k != 't'}


@contextmanager
def despierta(si: bool = True):
    """Mientras dura, la computadora no se suspende sola. La pantalla sí puede apagarse. Al salir todo queda como estaba."""
    p = None
    try:
        if si and WIN:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)   # vale para este hilo, que es el del trabajo
        elif si and MAC:
            p = subprocess.Popen(['/usr/bin/caffeinate', '-i', '-w', str(os.getpid())], **DIRECTO)
        elif si and shutil.which('systemd-inhibit'):
            p = subprocess.Popen(['systemd-inhibit', '--what=idle:sleep', '--who=GeoMapLab', '--why=GeoMapLab', 'sleep', 'infinity'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        p = None
    try:
        yield
    finally:
        if si and WIN:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        if p:
            p.terminate()


_TOAST = """[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(1);$t=$x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode($env:GML_TITULO));[void]$t.Item(1).AppendChild($x.CreateTextNode($env:GML_TEXTO))
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show([Windows.UI.Notifications.ToastNotification]::new($x))"""


def notificar(titulo: str, texto: str) -> bool:
    """Aviso del sistema. El texto va por el entorno, nunca dentro de la orden."""
    try:
        if WIN:
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', _TOAST], env={**os.environ, 'GML_TITULO': titulo, 'GML_TEXTO': texto}, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=30, capture_output=True)
        elif MAC:
            r = subprocess.run(['/usr/bin/osascript', '-e', 'on run a', '-e', 'display notification (item 2 of a) with title (item 1 of a)', '-e', 'end run', titulo, texto], timeout=30, check=False, **DIRECTO)
        elif shutil.which('notify-send'):
            r = subprocess.run(['notify-send', titulo, texto], timeout=30, check=False)
        else:
            return False
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
