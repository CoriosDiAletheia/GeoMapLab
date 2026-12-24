"""Interface language. The source strings are Spanish; locales/<code>.json holds the translations. English is the default.

Every visible string goes through i18n('…{0}…', value). To add a language, copy locales/en.json, translate the values and list it in IDIOMAS.
"""
from __future__ import annotations
import json
import os
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
IDIOMAS = {'en': 'English', 'es': 'Español'}
_dic: dict[str, str] = {}
_actual = ''


def elegido() -> str:
    """El que pidió el portero, el guardado en Ajustes o inglés."""
    c = os.environ.get('GML_IDIOMA')
    if not c:
        try:
            c = json.loads((RAIZ / 'datos' / 'config.json').read_text(encoding='utf-8')).get('idioma')
        except (OSError, ValueError):
            c = ''
    return c if c in IDIOMAS else 'en'


def fijar(codigo: str) -> str:
    global _actual
    codigo = codigo if codigo in IDIOMAS else 'en'
    d = {} if codigo == 'es' else json.loads((RAIZ / 'locales' / f'{codigo}.json').read_text(encoding='utf-8'))
    _dic.clear()
    _dic.update(d)
    _actual = codigo
    return codigo


def actual() -> str:
    return _actual


def diccionario() -> dict:
    return dict(_dic)


def i18n(texto: str, *valores) -> str:
    """Traduce y luego coloca los valores. Lo que no está en el diccionario se queda como viene."""
    if texto and _dic:
        k = texto.strip()
        v = _dic.get(k)
        if v is not None:
            i = texto.index(k)
            texto = texto[:i] + v + texto[i + len(k):]
    return re.sub(r'\{(\d+)\}|\{\{|\}\}', lambda m: str(valores[int(m[1])]) if m[1] else m[0][0], texto) if valores else texto


def tipo(categoria: str, nombre: str) -> str:
    """Nombre visible de un tipo de infraestructura. En la base se guardan en español; «Puerto» es también un paso de montaña."""
    return _dic.get(f'{categoria}|{nombre}') or i18n(nombre)


fijar(elegido())
