"""Rutas, configuración, red y trabajos en segundo plano."""
from __future__ import annotations
import json
import math
import os
import re
import threading
import time
import traceback
import unicodedata
from pathlib import Path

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
CFG_BASE = {'resultados': '', 'idioma': 'en', 'despierta': 'si', 'avisar': 'si'}

from . import sistema  # noqa: E402
from .sistema import navegador  # noqa: E402,F401


def escribir_json(ruta: Path, valor) -> None:
    """Escribe a un temporal y renombra: un corte de luz no deja el archivo a medias."""
    tmp = ruta.with_suffix(ruta.suffix + '.tmp')
    tmp.write_text(json.dumps(valor, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, ruta)


def _sin_nan(v):
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: _sin_nan(x) for k, x in v.items()}
    return [_sin_nan(x) for x in v] if isinstance(v, (list, tuple)) else v


def a_json(v) -> bytes:
    """JSON que el navegador siempre puede leer: Python escribe NaN y ahí la página se queda sin nada."""
    try:
        return json.dumps(v, ensure_ascii=False, allow_nan=False).encode()
    except ValueError:
        return json.dumps(_sin_nan(v), ensure_ascii=False).encode()


def area_sana(a: dict) -> bool:
    """Una versión anterior podía guardar un área sin medidas (NaN), y con ella la app ya no mostraba ninguna."""
    m = a.get('medidas') or {}
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in [m.get('area_m2'), *(m.get('caja') or [None]), *(m.get('centro') or [None])])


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
        p = Path(nuevo['resultados'])
        if not p.is_absolute():
            raise ValueError(i18n('Escribe la ruta completa de la carpeta, por ejemplo {0}.', 'D:\\Maps' if os.name == 'nt' else Path.home() / 'Maps'))
        try:
            p.mkdir(parents=True, exist_ok=True)
            prueba = p / f'.gml_{os.getpid()}'
            prueba.touch()
            prueba.unlink()
        except OSError:
            raise ValueError(i18n('No puedo guardar en «{0}». Revisa que el disco esté conectado y que tengas permiso de escribir ahí.', p)) from None
    with _cfg_lock:
        escribir_json(_CFG, nuevo)
    return nuevo


def carpeta_resultados() -> Path:
    c = config()['resultados']
    p = Path(c) if c else Path.home() / 'GeoMapLab'
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise RuntimeError(i18n('La carpeta de resultados «{0}» no está disponible. Conecta ese disco o elige otra en Ajustes.', p)) from None
    return p.resolve()


def nombre_carpeta(nombre: str) -> str:
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', ' ', unicodedata.normalize('NFC', nombre))
    n = re.sub(r'\s+', ' ', n).strip(' .')[:80] or i18n('Área')
    return n + '_' if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?', n) else n


def dentro_de(base: Path, rel: str) -> Path:
    p = (base / rel.lstrip('/')).resolve()
    if p != base.resolve() and base.resolve() not in p.parents:
        raise PermissionError(i18n('Ruta no permitida.'))
    return p


def indice_resultados() -> list[dict]:
    r = []
    try:
        carpetas = sorted(carpeta_resultados().iterdir())
    except (OSError, RuntimeError):
        return r
    for d in carpetas:
        i = d / '3_data' / 'index.json'
        if i.exists():
            try:
                ps = [p for p in json.loads(i.read_text(encoding='utf-8')) if not p.get('archivos') or (d / p['archivos'][0]).exists()]
                mini = {x.stem for x in (d / '3_data' / 'previews' / 'mini').glob('*.webp')}
                r.append({'carpeta': d.name, 'productos': [{**p, 'mini': f"3_data/previews/mini/{p['nombre']}.webp" if p['nombre'] in mini else None} for p in ps]})
            except ValueError:
                continue
    return r


def reemplazar(tmp: Path, ruta: Path) -> None:
    """Cambia el temporal por el definitivo. Si otro hilo ya guardó lo mismo (o lo está leyendo), se queda el suyo."""
    try:
        os.replace(tmp, ruta)
    except PermissionError:
        tmp.unlink(missing_ok=True)


_local = threading.local()


def sesion():
    """Sesión de red de este hilo. La librería se carga aquí para que el portero no la tenga en memoria."""
    if not hasattr(_local, 's'):
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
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
        self.listos: dict[int, dict] = {}                             # mapas del lote que ya se pueden abrir
        self.reloj, self.t_etapa = None, time.time()
        self.pausa = ''                                               # '', 'pedida' (termina el mapa en marcha) o 'si'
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

    def pausar(self, si: bool):
        self.pausa = (self.pausa or 'pedida') if si else ''

    def turno(self):
        """Entre un mapa y otro: si se pidió pausa, espera aquí sin gastar procesador."""
        while self.pausa:
            self.pausa = 'si'
            self.revisar()
            time.sleep(.4)
        self.revisar()

    def etapa(self, texto: str, total: int = 0):
        self.revisar()
        with self._lock:
            self.texto, self.hechos, self.total, self.t_etapa = texto, 0, total, time.time()
            if self.reloj:
                self.reloj.etapas += 1

    def avanza(self, n=1, nbytes=0):
        with self._lock:
            self.hechos += n
            self.bytes += nbytes
        self.revisar()

    def json(self) -> dict:
        return {k: getattr(self, k) for k in ('id', 'tipo', 'titulo', 'centro', 'caja', 'texto', 'hechos', 'total', 'bytes', 'mision',
                                              'satelite', 'lote', 'listos', 'pausa', 'estado', 'error', 'resultado')} | {'restan': self.reloj.restan(self.hechos, self.total, self.t_etapa) if self.reloj and self.estado == 'activo' else None, 'segundos': round((self.fin or time.time()) - self.inicio, 1)}


def anotar_error(titulo: str) -> None:
    """Guarda completo el error que se está atendiendo."""
    from .claves import ocultar
    with open(DATOS / 'errores.log', 'a', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + titulo + '\n' + ocultar(traceback.format_exc()) + '\n')


def correr_con_temporal(t: Trabajo, fn):
    """Todo lo que el trabajo descarga queda en una carpeta temporal que se borra al terminar, también si falla o se cancela."""
    from .temporal import corrida
    with corrida():
        return fn(t)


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
                with sistema.cede_el_paso(), sistema.despierta(config()['despierta'] != 'no'):
                    t.resultado = correr_con_temporal(t, fn)
                t.estado = 'listo'
            except Cancelado:
                t.estado = 'cancelado'
            except MemoryError:
                t.estado, t.error = 'error', i18n('No alcanzó la memoria. Usa un píxel más grande o una zona menor.')
            except Exception as e:                                  # se muestra al usuario y se guarda completo
                t.estado, t.error = 'error', _limpio(e)
                anotar_error(t.titulo)
            finally:
                t.fin = time.time()
        threading.Thread(target=correr, daemon=True).start()
        return t


COLA = Cola()
