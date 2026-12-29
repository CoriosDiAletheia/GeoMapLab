"""Satélites activos en órbita baja, para la red de puntos de la animación. Solo biblioteca estándar: lo usa el portero.

Los elementos orbitales son los públicos de CelesTrak (https://celestrak.org). Con el programa va una copia; una más nueva se baja
en segundo plano, como mucho una vez al día, y nunca se espera por ella."""
from __future__ import annotations
import csv
import io
import os
import re
import struct
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .nucleo import CACHE, WEB

URL = 'https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=csv'
INCLUIDA, NUEVA = WEB / 'tierra' / 'orbitas.bin', CACHE / 'orbitas.bin'
MARCA, FILA = b'GMO1', struct.Struct('<d6fB3x')                        # época (s Unix), vueltas por día, excentricidad, inclinación, nodo, perigeo, anomalía; tipo
_intento = 0.0
_cerrojo = threading.Lock()


def _tipo(nombre: str) -> int:
    return 1 if nombre.startswith('STARLINK') else 2 if re.match(r'ONEWEB|KUIPER|LEO-|AMAZON|QIANFAN|HULIANWANG|IRIDIUM|GLOBALSTAR|ORBCOMM', nombre) else 0


def empaquetar(texto: str) -> bytes:
    """De la tabla de CelesTrak a registros fijos. Órbita baja: periodo de hasta 128 minutos y excentricidad menor que 0.25."""
    f = []
    for r in csv.DictReader(io.StringIO(texto)):
        try:
            n, e = float(r['MEAN_MOTION']), float(r['ECCENTRICITY'])
            if n < 11.25 or n > 17 or not 0 <= e < .25:
                continue
            t = datetime.fromisoformat(r['EPOCH']).replace(tzinfo=timezone.utc).timestamp()
            f.append(FILA.pack(t, n, e, *(float(r[k]) for k in ('INCLINATION', 'RA_OF_ASC_NODE', 'ARG_OF_PERICENTER', 'MEAN_ANOMALY')), _tipo(r['OBJECT_NAME'].upper())))
        except (KeyError, TypeError, ValueError):
            continue
    if len(f) < 1000:                                                 # un aviso del servicio, no la tabla
        raise ValueError('CelesTrak')
    return MARCA + struct.pack('<I', len(f)) + b''.join(f)


def _bajar():
    from urllib import request
    from . import VERSION
    try:
        with request.urlopen(request.Request(URL, headers={'User-Agent': f'GeoMapLab/{VERSION}'}), timeout=60) as r:
            b = empaquetar(r.read(20_000_000).decode('utf-8', 'replace'))
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = NUEVA.with_suffix('.tmp')
        tmp.write_bytes(b)
        os.replace(tmp, NUEVA)
    except (OSError, ValueError):                                     # sin red se queda la que había
        pass


def ruta() -> Path:
    """El archivo que hay ahora mismo. Si ya tiene un día, se pide otro para la próxima vez."""
    global _intento
    hay = NUEVA.is_file()
    with _cerrojo:
        if (not hay or time.time() - NUEVA.stat().st_mtime > 86400) and time.time() - _intento > 7200:
            _intento = time.time()
            threading.Thread(target=_bajar, daemon=True).start()
    return NUEVA if hay else INCLUIDA
