"""Puerta del motor en el teléfono: recibe lo que pide la página y contesta en JSON. Hace el trabajo del portero y del taller de escritorio."""
from __future__ import annotations
import json
import traceback

from . import movil                                                   # noqa: F401  primero: adapta el entorno
import gml_js
from . import catalogo as C, claves, idioma, nucleo, portero as P, sistema
from .idioma import i18n

movil.pendientes.clear()                                              # portero.py arranca un vigilante que aquí no hace falta
_infra = _calc = False


def con_infra():
    global _infra
    if not _infra:
        from . import infra_movil                                     # noqa: F401
        _infra = True


def con_calculo():
    global _calc
    if not _calc:
        con_infra()
        C.traducir()
        from . import calculo                                         # noqa: F401
        _calc = True


def _infra_catalogo():
    try:
        con_infra()
        from . import infra
        return infra.catalogo()
    except Exception as e:                                            # sin ese paquete, lo demás de la app funciona igual
        print('infraestructura:', e)
        return {'lista': False, 'categorias': []}


P.infra_catalogo = _infra_catalogo


def estado():
    d = P.obtener('estado', {})
    d.update(movil=movil.INFO, resultados='GeoMapLab', tope_px=movil.TOPE_PX)
    return d


def _obtener(ruta, q):
    if ruta == 'estado':
        return estado()
    if ruta in ('latido', 'calentar', 'trabajo'):
        return {'ok': True}
    v = P.obtener(ruta, q)
    if v is not None:
        return v
    if ruta.startswith('infra') or ruta == 'lugares':
        con_infra()
    from . import api
    return api.obtener(ruta, q)


def _hacer(ruta, d):
    if ruta in ('estimar', 'claves/guardar', 'claves/borrar', 'config'):
        if ruta == 'config':
            idioma.fijar(nucleo.guardar_config(d)['idioma'])
            return estado()
        return P.hacer(ruta, d)
    if ruta in ('generar', 'reporte', 'miniaturas', 'claves/probar'):
        con_calculo()
    elif ruta.startswith(('infra', 'ductos')):
        con_infra()
    from . import api
    return api.hacer(ruta, d)


def atender(metodo, ruta, cuerpo):
    try:
        d = json.loads(cuerpo or '{}')
        v = _obtener(ruta, d) if metodo == 'GET' else _hacer(ruta, d)
        return json.dumps([200, None]) [:-5] + nucleo.a_json(v).decode() + ']'
    except Exception as e:
        cod, m = _error(e, ruta)
        return json.dumps([cod, {'error': m}], ensure_ascii=False)


def _error(e, ruta):
    from .taller import respuesta_de_error
    if not isinstance(e, (ValueError, RuntimeError, KeyError)):
        traceback.print_exc()
    return respuesta_de_error(e, ruta)


def correr():
    """El trabajo que dejó en espera «generar» o «reporte»."""
    movil.correr_pendientes()
    t = nucleo.COLA.actual
    return nucleo.a_json(t.json() if t else None).decode()


def precargar():
    con_calculo()
    return '{}'
