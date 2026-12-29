"""Lo que se recuerda de un lote: qué falta por si la app se cierra a medias, y cuánto tarda cada mapa para estimar lo que queda.
Solo biblioteca estándar: también lo usa el portero."""
from __future__ import annotations
import json
import threading
import time

from .nucleo import DATOS, escribir_json

RUTA, TIEMPOS = DATOS / 'lote.json', DATOS / 'tiempos.json'
_cerrojo = threading.Lock()
# segundos por millón de píxeles según la fuente; solo se usan la primera vez, después manda lo medido en esta computadora
_POR_MPX = {'s2': 9, 'dem': 2.5, 'esri': 4, 'landsat': 4, 'wc': 2}
_FIJO = {'s2': 45, 'dem': 12, 'esri': 10, 'landsat': 25, 'wc': 8}


def _leer(ruta, si_no):
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return si_no


# ---------------------------------------------------------------- lote a medias
def empezar(area: dict, planes: list[dict], opciones: dict) -> None:
    with _cerrojo:
        escribir_json(RUTA, {'area': area['id'], 'nombre': area['nombre'], 'cuando': time.strftime('%Y-%m-%d %H:%M'), 'opciones': opciones,
                             'mapas': [[p['clave'], p['p'], 'espera'] for p in planes]})


def marcar(clave: str, estado: str) -> None:
    with _cerrojo:
        d = _leer(RUTA, None)
        if d:
            for m in d['mapas']:
                if m[0] == clave:
                    m[2] = estado
            escribir_json(RUTA, d)


def olvidar() -> None:
    with _cerrojo:
        RUTA.unlink(missing_ok=True)


def pendiente() -> dict | None:
    """El lote que se quedó a medias, listo para volver a pedirlo. El mapa que estaba en marcha va al final, por si fue el que tiró la app."""
    d = _leer(RUTA, None)
    try:
        faltan = [m for m in d['mapas'] if m[2] == 'espera'] + [m for m in d['mapas'] if m[2] == 'activa']
        if not faltan:
            return None
        return {'area': d['area'], 'nombre': d['nombre'], 'cuando': d['cuando'], 'total': len(d['mapas']), 'hechos': sum(m[2] == 'lista' for m in d['mapas']), 'claves': [m[0] for m in faltan],
                'opciones': {**d['opciones'], 'res': {m[0]: m[1] for m in faltan}, 'res_todas': None, 'modo': 'auto'}}
    except (TypeError, KeyError, IndexError):
        return None


# ---------------------------------------------------------------- tiempo restante
def prediccion(p: dict, medidos: dict) -> float:
    mpx = p['w'] * p['h'] / 1e6
    v = medidos.get(p['clave'])
    if v:                                                             # lo medido aquí, llevado al tamaño de este mapa
        return sum(s * ((mpx + 1) / (m + 1)) ** .9 for m, s in v) / len(v)
    return _FIJO.get(p['mision'], 15) + mpx * _POR_MPX.get(p['mision'], 4) + p.get('descarga_mb', 0) * .06


class Reloj:
    """Estima cuánto falta para el mapa en marcha y para el lote. Se corrige con cada mapa que termina."""

    def __init__(self, planes: list[dict]):
        self.medidos = _leer(TIEMPOS, {})
        self.planes = {p['clave']: p for p in planes}
        self.pred = {k: max(3.0, prediccion(p, self.medidos)) for k, p in self.planes.items()}
        self.real: dict[str, float] = {}
        self.fuera: set[str] = set()                                  # terminados de cualquier manera
        self.actual, self.t0, self.etapas = None, 0.0, 0

    def empieza(self, k):
        self.actual, self.t0, self.etapas = k, time.time(), 0

    def acaba(self, k, bien):
        s, p = time.time() - self.t0, self.planes[k]
        self.actual = None
        self.fuera.add(k)
        if not bien:
            return
        self.real[k] = s
        self.medidos[k] = [*self.medidos.get(k, [])[-3:], [round(p['w'] * p['h'] / 1e6, 3), round(s, 1)]]
        try:
            escribir_json(TIEMPOS, self.medidos)
        except OSError:
            pass

    @property
    def ajuste(self):
        """Qué tan lento va este lote contra lo previsto."""
        a, b = sum(self.real.values()), sum(self.pred[k] for k in self.real)
        return min(20.0, max(.05, (a + 30) / (b + 30))) if self.real else 1.0

    def restan(self, hechos, total, t_etapa) -> dict:
        f, ahora, mapa, seguro = self.ajuste, time.time(), 0.0, bool(self.real)
        if self.actual:
            pred, va = self.pred[self.actual] * f, ahora - self.t0
            avance = hechos / total if total else 0
            mapa = max(pred - va, pred * .08, 2)
            if avance > .015 and ahora - t_etapa > 4:                 # el ritmo real de los bloques dice más que cualquier previsión
                mapa = (ahora - t_etapa) * (1 - avance) / avance + (.12 * pred if self.etapas < 3 else 0)
                seguro = True
            seguro = seguro or self.actual in self.medidos
        faltan = [k for k in self.pred if k not in self.fuera and k != self.actual]
        return {'mapa': round(mapa), 'lote': round(mapa + sum(self.pred[k] for k in faltan) * f), 'seguro': seguro, 'faltan': len(faltan)}
