"""API keys. Each user sets their own in Settings.

A key is kept only in the operating system vault (Windows Credential Manager, macOS Keychain or the Linux Secret Service).
It is never written to the settings file, the logs, the results or the page: the interface only learns whether there is one.
Without a vault the key lasts until the app is closed. An environment variable takes precedence over both.
"""
from __future__ import annotations
import os
import re

from .idioma import i18n

SERVICIO = os.environ.get('GML_SERVICIO_CLAVES') or 'GeoMapLab'       # las pruebas usan otro nombre para no tocar la clave de nadie
PROVEEDORES = {
    'opentopography': {'nombre': 'OpenTopography', 'variable': 'OPENTOPOGRAPHY_API_KEY', 'pagina': 'https://portal.opentopography.org/requestService?service=api',
                       'para': 'Relieve NASADEM, SRTM, ALOS, GEDTM30, ANADEM, EU-DTM y USGS de 10 m. Copernicus e INEGI no piden clave.'},
}
_de_sesion: set[str] = set()                                          # puestas aquí sin bóveda: viven en el entorno de este proceso


def _boveda():
    """El llavero del sistema, o None si no hay uno que cifre."""
    try:
        import keyring
        from keyring.backends import fail, null
        k = keyring.get_keyring()
        nombre = type(k).__module__ + '.' + type(k).__name__
        if isinstance(k, (fail.Keyring, null.Keyring)) or 'plaintext' in nombre.lower() or getattr(k, 'priority', 0) <= 0:
            return None
        return keyring
    except Exception:                                                 # sin sesión gráfica, sin D-Bus o sin la librería
        return None


def _revisa(proveedor: str) -> dict:
    if proveedor not in PROVEEDORES:
        raise ValueError(i18n('Proveedor desconocido.'))
    return PROVEEDORES[proveedor]


def leer(proveedor: str) -> str:
    v = os.environ.get(_revisa(proveedor)['variable'], '').strip()
    if v:
        return v
    b = _boveda()
    try:
        return (b.get_password(SERVICIO, proveedor) or '') if b else ''
    except Exception:                                                 # llavero bloqueado o permiso negado
        return ''


def guardar(proveedor: str, clave: str) -> dict:
    p = _revisa(proveedor)
    clave = str(clave or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9._\-]{8,200}', clave):
        raise ValueError(i18n('Esa clave no tiene un formato válido. Cópiala completa, sin espacios.'))
    b = _boveda()
    if b:
        try:
            b.set_password(SERVICIO, proveedor, clave)
            if proveedor in _de_sesion:
                os.environ.pop(p['variable'], None)
                _de_sesion.discard(proveedor)
            return estado()
        except Exception:
            pass
    os.environ[p['variable']] = clave
    _de_sesion.add(proveedor)
    return estado()


def borrar(proveedor: str) -> dict:
    p = _revisa(proveedor)
    if proveedor in _de_sesion:
        os.environ.pop(p['variable'], None)
        _de_sesion.discard(proveedor)
    b = _boveda()
    try:
        if b and b.get_password(SERVICIO, proveedor):
            b.delete_password(SERVICIO, proveedor)
    except Exception:
        raise RuntimeError(i18n('El llavero del sistema no dejó borrar la clave. Desbloquéalo e inténtalo otra vez.')) from None
    return estado()


def estado() -> list[dict]:
    """Lo único que sale hacia la página: si hay clave y dónde está. Nunca la clave ni una parte de ella."""
    r = []
    b = _boveda()
    for k, p in PROVEEDORES.items():
        donde = ''
        if os.environ.get(p['variable'], '').strip():
            donde = i18n('Solo hasta cerrar la app: este sistema no tiene un llavero disponible.') if k in _de_sesion else i18n('En la variable de entorno {0}.', p['variable'])
        elif leer(k):
            donde = i18n('Guardada y cifrada en el llavero de tu sistema.')
        r.append({'clave': k, 'nombre': p['nombre'], 'para': i18n(p['para']), 'pagina': p['pagina'], 'puesta': bool(donde), 'donde': donde, 'boveda': b is not None, 'fija': bool(donde) and k not in _de_sesion and bool(os.environ.get(p['variable']))})
    return r


def ocultar(texto: str) -> str:
    """Quita de un mensaje cualquier clave que se haya colado, por ejemplo dentro de una dirección."""
    t = re.sub(r'(?i)(api_?key=)[^&\s\'"]+', r'\1***', str(texto))
    for k in PROVEEDORES:
        v = leer(k)
        if len(v) >= 6:
            t = t.replace(v, '***')
    return t
