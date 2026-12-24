"""Rutas, configuración, red y trabajos en segundo plano."""
from __future__ import annotations
import json
import os
import threading
import time
import traceback
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .idioma import IDIOMAS, i18n
from . import VERSION

RAIZ = Path(__file__).resolve().parent.parent
WEB = RAIZ / 'web'
DATOS = RAIZ / 'datos'
CACHE = DATOS / 'cache'
for _d in (DATOS, CACHE):
    _d.mkdir(parents=True, exist_ok=True)

_CFG = DATOS / 'config.json'
_cfg_lock = threading.Lock()
CFG_BASE = {'resultados': '', 'idioma': 'en'}

from .sistema import navegador  # noqa: E402,F401


def escribir_json(ruta: Path, valor) -> None:
    """Escribe a un temporal y renombra: un corte de luz no deja el archivo a medias."""
    tmp = ruta.with_suffix(ruta.suffix + '.tmp')
    tmp.write_text(json.dumps(valor, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, ruta)


def config() -> dict:
    with _cfg_lock:
        try:
            return {**CFG_BASE, **json.loads(_CFG.read_text(encoding='utf-8'))}
        except (OSError, ValueError):
            return dict(CFG_BASE)


def guardar_config(cambios: dict) -> dict:
    nuevo = {**config(), **{k: str(v).strip() for k, v in cambios.items() if k in CFG_BASE}}
    if nuevo['idioma'] not in IDIOMAS:
        nuevo['idioma'] = 'en'
    if nuevo['resultados']:
        Path(nuevo['resultados']).mkdir(parents=True, exist_ok=True)
    with _cfg_lock:
        escribir_json(_CFG, nuevo)
    return nuevo


def carpeta_resultados() -> Path:
    c = config()['resultados']
    p = Path(c) if c else Path.home() / 'GeoMapLab'
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()


def reemplazar(tmp: Path, ruta: Path) -> None:
    """Cambia el temporal por el definitivo. Si otro hilo ya guardó lo mismo (o lo está leyendo), se queda el suyo."""
    try:
        os.replace(tmp, ruta)
    except PermissionError:
        tmp.unlink(missing_ok=True)


_local = threading.local()


def sesion() -> requests.Session:
    if not hasattr(_local, 's'):
        s = requests.Session()
        s.headers['User-Agent'] = f'GeoMapLab/{VERSION}'
        r = Retry(total=4, connect=3, read=2, backoff_factor=.8, status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=frozenset(('GET', 'POST')), raise_on_status=False)
        s.mount('https://', HTTPAdapter(max_retries=r, pool_maxsize=16))
        _local.s = s
    return _local.s


def pedir_json(url: str, *, params=None, cuerpo=None, segundos=60) -> dict:
    r = sesion().post(url, json=cuerpo, timeout=segundos) if cuerpo is not None else sesion().get(url, params=params, timeout=segundos)
    if r.status_code != 200:
        raise RuntimeError(i18n('{0} respondió {1}', url.split("/")[2], r.status_code))
    return r.json()


class Cancelado(Exception):
    pass


class Trabajo:
    """Estado de un trabajo largo. La interfaz lo consulta para la animación y la barra."""

    def __init__(self, tipo: str, titulo: str, centro=None, caja=None):
        self.id = f'{int(time.time() * 1000):x}'
        self.tipo, self.titulo, self.centro, self.caja = tipo, titulo, centro, caja
        self.texto = i18n('Preparando')
        self.hechos = self.total = self.bytes = 0
        self.mision, self.satelite = '', ''
        self.lote: list[list[str]] = []
        self.estado, self.error, self.resultado = 'activo', '', None
        self.inicio = time.time()
        self.fin = None
        self._cancelar = threading.Event()
        self._lock = threading.Lock()

    def revisar(self):
        if self._cancelar.is_set():
            raise Cancelado()

    def cancelar(self):
        self._cancelar.set()

    def etapa(self, texto: str, total: int = 0):
        self.revisar()
        with self._lock:
            self.texto, self.hechos, self.total = texto, 0, total

    def avanza(self, n=1, nbytes=0):
        with self._lock:
            self.hechos += n
            self.bytes += nbytes
        self.revisar()

    def json(self) -> dict:
        return {k: getattr(self, k) for k in ('id', 'tipo', 'titulo', 'centro', 'caja', 'texto', 'hechos', 'total', 'bytes', 'mision',
                                              'satelite', 'lote', 'estado', 'error', 'resultado')} | {'segundos': round((self.fin or time.time()) - self.inicio, 1)}


def _limpio(e) -> str:
    from .claves import ocultar
    return ocultar(str(e)) or type(e).__name__


class Cola:
    """Un trabajo a la vez: los cálculos grandes no compiten por la memoria."""

    def __init__(self):
        self.actual: Trabajo | None = None
        self._lock = threading.Lock()

    def lanzar(self, t: Trabajo, fn) -> Trabajo:
        with self._lock:
            if self.actual and self.actual.estado == 'activo':
                raise RuntimeError(i18n('Ya hay un trabajo en marcha. Espera a que termine o cancélalo.'))
            self.actual = t

        def correr():
            try:
                t.resultado = fn(t)
                t.estado = 'listo'
            except Cancelado:
                t.estado = 'cancelado'
            except MemoryError:
                t.estado, t.error = 'error', i18n('No alcanzó la memoria. Usa un píxel más grande o una zona menor.')
            except Exception as e:                                  # se muestra al usuario y se guarda completo
                t.estado, t.error = 'error', _limpio(e)
                from .claves import ocultar
                with open(DATOS / 'errores.log', 'a', encoding='utf-8') as f:
                    f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + t.titulo + '\n' + ocultar(traceback.format_exc()) + '\n')
            finally:
                t.fin = time.time()
        threading.Thread(target=correr, daemon=True).start()
        return t


COLA = Cola()
