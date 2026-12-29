"""Descargas de la corrida: van a un archivo temporal en disco, no a la RAM, y se borran al terminar.

Los satélites publican archivos de cientos de megas de los que solo se leen pedazos. GDAL guarda esos pedazos en memoria,
por hilo y por archivo; en una zona grande son gigas. Aquí GDAL le pide los pedazos al «descargador», que los baja una sola vez, los anexa
a un único archivo y los vuelve a dar desde ahí a cualquier bloque, hilo o mapa de la misma corrida.

El descargador es un proceso aparte (este mismo módulo con «python -m motor.temporal»). No puede vivir en el proceso que calcula: GDAL a veces
lee de la red sin soltar el candado de Python, y un servidor en ese mismo Python nunca llegaría a contestarle.
"""
from __future__ import annotations
import hashlib
import http.client
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import sistema
from .idioma import i18n
from .nucleo import CACHE, DATOS, RAIZ, VERSION, carpeta_resultados

BASE = DATOS / 'temporal'
TROZO = 16384                                                         # lo mismo que pide GDAL: más grande baja de más, y en zonas chicas se nota
actual: 'Corrida | None' = None                                       # la que está en marcha
_red = None
_red_lock = threading.Lock()


def _sesion():
    """Una sola sesión para todas las descargas por trozos: las conexiones se reutilizan entre archivos."""
    global _red
    with _red_lock:
        if _red is None:
            import requests
            from requests.adapters import HTTPAdapter
            from urllib3.util.retry import Retry
            _red = requests.Session()
            _red.headers['User-Agent'] = f'GeoMapLab/{VERSION}'
            r = Retry(total=5, connect=4, read=3, backoff_factor=.6, status_forcelist=(429, 500, 502, 503, 504), raise_on_status=False)
            _red.mount('https://', HTTPAdapter(max_retries=r, pool_connections=16, pool_maxsize=48))
        return _red


class Remoto:
    """Un archivo de internet del que se van guardando trozos."""

    def __init__(self, url):
        self.url, self.total, self.estado = url, None, 200
        self.trozos: dict[int, int] = {}                              # número de trozo → dónde quedó en el disco
        self.bajando: set[int] = set()
        self.cond = threading.Condition()


class Almacen:
    """Un solo archivo al que se anexa todo lo que baja. El índice, que es lo único en memoria, ocupa unos 100 MB por cada 15 GB."""

    def __init__(self, carpeta: Path, nombre='descargas.bin'):
        self.dir, self.ruta = carpeta, carpeta / nombre
        carpeta.mkdir(parents=True, exist_ok=True)
        self._f = open(self.ruta, 'ab', buffering=0)                  # abierto toda la corrida: así otra ventana sabe que está en uso
        self._lock = threading.Lock()
        self.fin = 0
        self.objetos: dict = {}
        self.remotos: dict[str, Remoto] = {}

    # ------------------------------------------------ objetos completos (teselas)
    def anexar(self, b: bytes) -> tuple[int, int]:
        with self._lock:
            o = self.fin
            self._f.write(b)
            self.fin += len(b)
        return o, len(b)

    def leer(self, lugar) -> bytes:
        o, n = lugar
        if not n:
            return b''
        with open(self.ruta, 'rb', buffering=0) as f:
            f.seek(o)
            b = f.read(n)
            while len(b) < n:
                m = f.read(n - len(b))
                if not m:
                    raise OSError(i18n('El archivo temporal está incompleto.'))
                b += m
        return b

    # ------------------------------------------------ archivos leídos por trozos
    def alta(self, k: str, url: str):
        with self._lock:
            r = self.remotos.get(k)
            if r is None:
                self.remotos[k] = Remoto(url)
            else:
                r.url = url                                           # misma imagen con una firma más nueva

    def _bajar(self, r: Remoto, a: int, b: int):
        """Baja los trozos a..b (contiguos) y los anexa."""
        fin = (b + 1) * TROZO - 1
        q = _sesion().get(r.url, headers={'Range': f'bytes={a * TROZO}-{fin if r.total is None else min(fin, r.total - 1)}', 'Accept-Encoding': 'identity'}, timeout=(10, 20))   # 20 s sin recibir nada: esa conexión se quedó colgada, se pide de nuevo
        if q.status_code not in (200, 206):
            if q.status_code in (403, 404, 410):
                if q.status_code != 403 or '?' not in r.url:          # con firma, 403 es que caducó: la siguiente lectura trae otra
                    r.estado = q.status_code
                raise FileNotFoundError(r.url)
            raise OSError(i18n('{0} respondió {1}', r.url.split("/")[2], q.status_code))
        x = q.content
        if q.status_code == 206:
            r.total = int(q.headers['Content-Range'].rsplit('/', 1)[1])
        else:                                                         # el servidor no entiende de rangos y mandó todo
            r.total, a = len(x), 0
        espera = min((b + 1) * TROZO, r.total) - a * TROZO
        if q.status_code == 206 and len(x) != espera:
            raise OSError(i18n('La descarga llegó incompleta.'))
        o, _ = self.anexar(x)
        for i in range(0, len(x), TROZO):
            r.trozos[a + i // TROZO] = o + i

    def rango(self, k: str, a: int, b: int | None) -> tuple[Remoto, bytes]:
        """Bytes a..b del archivo (b incluido). Lo que falte se baja; lo que otro hilo ya esté bajando se espera."""
        r = self.remotos[k]
        if r.total is None and r.estado == 200:
            self._asegurar(r, 0, 0)
        if r.estado != 200:
            raise FileNotFoundError(r.url)
        b = r.total - 1 if b is None else min(b, r.total - 1)
        if a > b:
            return r, b''
        self._asegurar(r, a // TROZO, b // TROZO)
        piezas, i = [], a // TROZO
        while i <= b // TROZO:                                        # lo que quedó seguido en el disco se lee de una vez
            o, n = r.trozos[i], min(TROZO, r.total - i * TROZO)
            i += 1
            while i <= b // TROZO and r.trozos[i] == o + n:
                n += min(TROZO, r.total - i * TROZO)
                i += 1
            piezas.append(self.leer((o, n)))
        x = b''.join(piezas)
        d = a % TROZO
        return r, x[d:d + b - a + 1]

    def _asegurar(self, r: Remoto, a: int, b: int):
        while True:
            with r.cond:
                faltan = [i for i in range(a, b + 1) if i not in r.trozos]
                if not faltan:
                    return
                mios = [i for i in faltan if i not in r.bajando]
                if not mios:
                    r.cond.wait(90)
                    continue
                i = j = mios[0]                                       # un tramo seguido por vuelta
                while j + 1 in mios and j - i < 1023:
                    j += 1
                r.bajando.update(range(i, j + 1))
            try:
                self._bajar(r, i, j)
            finally:
                with r.cond:
                    r.bajando.difference_update(range(i, j + 1))
                    r.cond.notify_all()

    def cerrar(self):
        self._f.close()


# ---------------------------------------------------------------- el proceso descargador
class _Manejador(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    disable_nagle_algorithm = True                                    # sin esto Windows retiene cada respuesta chica hasta 40 ms
    wbufsize = 1 << 16
    almacen: Almacen
    clave = ''

    def log_message(self, *a):
        pass

    def _da(self, cuerpo: bool):
        try:
            _, clave, k, _ = self.path.split('?')[0].split('/', 3)
            if clave != self.clave or k not in self.almacen.remotos:  # solo entrega archivos que el motor pidió
                return self._fin(410)
            q = (self.headers.get('Range') or '').removeprefix('bytes=')
            a, b = 0, None
            if q:
                x, y = q.split(',')[0].split('-')
                a, b = int(x), int(y) if y else None
            r, d = self.almacen.rango(k, a, b if cuerpo else a)
            self.send_response(206 if q else 200)
            self.send_header('Accept-Ranges', 'bytes')
            if q:
                self.send_header('Content-Range', f'bytes {a}-{a + len(d) - 1}/{r.total}')
            self.send_header('Content-Length', str(len(d) if cuerpo else r.total))
            self.end_headers()
            if cuerpo:
                self.wfile.write(d)
        except FileNotFoundError:
            self._fin(404)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:                                             # un tropiezo de red: GDAL reintenta con 502
            self._fin(502)

    def do_POST(self):
        x = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        if self.path != f'/{self.clave}/alta':
            return self._fin(403)
        self.almacen.alta(x['k'], x['url'])
        self._fin(204)

    def _fin(self, codigo):
        try:
            self.send_response(codigo)
            self.send_header('Content-Length', '0')
            self.end_headers()
        except OSError:
            self.close_connection = True

    def do_GET(self):
        self._da(True)

    def do_HEAD(self):
        self._da(False)


class _Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def main():
    from .taller import PADRE, esperar_al_padre
    _Manejador.clave, _Manejador.almacen = os.environ.pop('GML_CLAVE_D'), Almacen(Path(sys.argv[1]))
    v = _Servidor(('127.0.0.1', 0), _Manejador)
    threading.Thread(target=v.serve_forever, daemon=True).start()
    print(v.server_port, flush=True)
    # se queda con prioridad normal: casi no calcula, y mientras GDAL espera su respuesta el motor entero está detenido
    esperar_al_padre() if PADRE else threading.Event().wait()
    sistema.terminar()


class Corrida:
    """Lo que ve el motor: sus teselas en un archivo y, si hace falta leer imágenes remotas, el descargador."""

    def __init__(self, carpeta: Path):
        self.teselas = Almacen(carpeta, 'teselas.bin')
        self.dir, self.objetos, self.anexar, self.leer = carpeta, self.teselas.objetos, self.teselas.anexar, self.teselas.leer
        self._p, self._puerto, self._clave = None, 0, ''
        self._altas: dict[str, str] = {}
        self._lock = threading.Lock()

    def _abrir(self):
        self._clave = secrets.token_urlsafe(18)
        with open(self.dir / 'descargador.log', 'w', encoding='utf-8', errors='replace') as reg:
            p = sistema.lanzar('motor.temporal', RAIZ, {'GML_CLAVE_D': self._clave, 'GML_PADRE': str(os.getpid())}, str(self.dir), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=reg, text=True)
        n = p.stdout.readline().strip()
        if not n.isdigit():
            p.kill()
            print('descargador:', p.wait(), (self.dir / 'descargador.log').read_text(encoding='utf-8', errors='replace')[-2000:], file=sys.stderr, flush=True)     # va a taller.log
            p.stdout.close()
            raise RuntimeError(i18n('No pudo abrir el descargador. Vuelve a ejecutar «Instalar GeoMapLab.cmd».'))
        self._p, self._puerto = p, int(n)

    def direccion(self, url: str) -> str:
        """Dirección local de ese archivo. Los permisos de Planetary Computer caducan: el archivo es el mismo aunque cambie la firma."""
        limpia = url.split('?')[0]
        k = hashlib.sha1(limpia.encode()).hexdigest()[:20]
        with self._lock:
            if self._p is None:
                self._abrir()
            if self._altas.get(k) != url:
                h = http.client.HTTPConnection('127.0.0.1', self._puerto, timeout=30)
                h.request('POST', f'/{self._clave}/alta', json.dumps({'k': k, 'url': url}))
                h.getresponse().read()
                h.close()
                self._altas[k] = url
        return f'http://127.0.0.1:{self._puerto}/{self._clave}/{k}/{limpia.rsplit("/", 1)[-1]}'

    def cerrar(self):
        self.teselas.cerrar()
        if self._p:
            self._p.kill()
            self._p.wait()
            self._p.stdout.close()


# ---------------------------------------------------------------- uso desde el motor
def local(url: str) -> str:
    """Dirección por la que GDAL debe leer ese archivo."""
    return actual.direccion(url) if actual is not None and url.startswith('https://') else url


def carpeta() -> Path:
    """Dónde guardar una descarga suelta: la carpeta de la corrida, o la caché si no hay ninguna en marcha."""
    return actual.dir if actual is not None else CACHE


def nueva_de_trabajo(dir_: Path) -> Path:
    """Carpeta para los archivos a medio hacer, en el mismo disco que los resultados para que moverlos sea inmediato."""
    d = dir_ / f'.gml_{os.getpid()}_{secrets.token_hex(3)}'
    d.mkdir(parents=True)
    return d


@contextmanager
def corrida():
    global actual
    al = Corrida(BASE / f'corrida_{os.getpid()}_{secrets.token_hex(3)}')
    actual = al
    try:
        yield al
    finally:
        actual = None
        al.cerrar()
        borrar(al.dir)


def borrar(d: Path) -> bool:
    """Borra una carpeta temporal completa. Si otra ventana la está usando, Windows no deja renombrarla y se respeta."""
    for i in range(12):
        try:
            v = d if d.name.startswith('borrar_') else d.replace(d.with_name(f'borrar_{secrets.token_hex(4)}'))
            break
        except FileNotFoundError:
            return True
        except OSError:
            time.sleep(.05 * (i + 1))                                 # un lector que todavía no suelta el archivo
    else:
        return False
    shutil.rmtree(v, ignore_errors=True)
    return not v.exists()


def limpiar(esperas=(0,)):
    """Quita lo que dejó una corrida que no terminó bien, y las descargas que guardaban las versiones anteriores.
    Tras un cierre de golpe se intenta varias veces: el proceso tarda un momento en soltar sus archivos."""
    for s in esperas:
        time.sleep(s)
        _limpiar()


def _limpiar():
    if BASE.exists():
        for d in BASE.iterdir():
            if d.name.startswith('borrar_') or not _vive(d.name):
                borrar(d)
    for n in ('esri', 'inegi5'):
        if (CACHE / n).exists():
            shutil.rmtree(CACHE / n, ignore_errors=True)
    for m in ('suelo_*.tif', 'power_*.json', 'semarnat_ductos_*.json'):
        for p in CACHE.glob(m):
            p.unlink(missing_ok=True)
    try:
        for d in carpeta_resultados().glob('*/.gml_*'):
            if not _vive(d.name):
                borrar(d)
    except (OSError, RuntimeError):
        pass


def _vive(nombre: str) -> bool:
    """¿Sigue abierto el proceso que creó esa carpeta?"""
    try:
        pid = int(nombre.split('_')[1])
    except (IndexError, ValueError):
        return False
    return pid == os.getpid() or sistema.vive(pid)


memoria_libre_mb = sistema.memoria_libre_mb


if __name__ == '__main__':
    main()
