"""Clima diario de NASA POWER (MERRA-2 y CERES): uso libre, también comercial, con crédito. Y evapotranspiración de referencia FAO-56."""
from __future__ import annotations
import hashlib
import json
import math
import time

import numpy as np

from . import temporal
from .nucleo import escribir_json, pedir_json

VARIABLES = ('PRECTOTCORR', 'T2M', 'T2M_MAX', 'T2M_MIN', 'RH2M', 'WS2M', 'ALLSKY_SFC_SW_DWN', 'GWETTOP', 'GWETROOT')


def diario(lat, lon, ini, fin, variables=VARIABLES) -> dict:
    """{'fecha': [...], variable: arreglo con NaN donde falta}. ini y fin en AAAA-MM-DD."""
    clave = hashlib.sha1(repr((round(lat, 3), round(lon, 3), ini, fin, tuple(variables))).encode()).hexdigest()[:16]
    ruta = temporal.carpeta() / f'power_{clave}.json'
    if ruta.exists():
        d = json.loads(ruta.read_text(encoding='utf-8'))
    else:
        d = pedir_json('https://power.larc.nasa.gov/api/temporal/daily/point', params={
            'parameters': ','.join(variables), 'community': 'AG', 'latitude': round(lat, 4), 'longitude': round(lon, 4),
            'start': ini.replace('-', ''), 'end': fin.replace('-', ''), 'format': 'JSON'}, segundos=120)['properties']['parameter']
        if fin < time.strftime('%Y-%m-%d', time.gmtime(time.time() - 60 * 86400)):      # lo reciente todavía cambia: no se guarda
            escribir_json(ruta, d)
    dias = sorted(d[variables[0]])
    r = {'fecha': [f'{x[:4]}-{x[4:6]}-{x[6:]}' for x in dias]}
    for v in variables:
        a = np.array([d[v].get(x, -999) for x in dias], 'f8')
        a[a <= -900] = np.nan
        r[v] = a
    return r


def _es(t):
    return .6108 * np.exp(17.27 * t / (t + 237.3))


def et0(tmax, tmin, viento, rs, lat, dia, altura=0.0, hr=None, ea=None):
    """Penman-Monteith FAO-56, mm/día. rs en MJ/m²/día; viento a 2 m en m/s; dia = día del año."""
    tmax, tmin, rs, dia = (np.asarray(x, 'f8') for x in (tmax, tmin, rs, dia))
    t = (tmax + tmin) / 2
    delta = 4098 * _es(t) / (t + 237.3) ** 2
    g = .000665 * 101.3 * ((293 - .0065 * altura) / 293) ** 5.26
    es = (_es(tmax) + _es(tmin)) / 2
    ea = es * np.asarray(hr) / 100 if ea is None else ea
    fi = math.radians(lat)
    dr, dec = 1 + .033 * np.cos(2 * np.pi * dia / 365), .409 * np.sin(2 * np.pi * dia / 365 - 1.39)
    ws = np.arccos(np.clip(-math.tan(fi) * np.tan(dec), -1, 1))
    ra = 24 * 60 / np.pi * .082 * dr * (ws * math.sin(fi) * np.sin(dec) + math.cos(fi) * np.cos(dec) * np.sin(ws))
    rso = np.maximum((.75 + 2e-5 * altura) * ra, .1)
    rnl = 4.903e-9 * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 * (.34 - .14 * np.sqrt(np.maximum(ea, 0))) * (1.35 * np.clip(rs / rso, .25, 1) - .35)
    rn = .77 * rs - rnl
    return np.maximum((.408 * delta * rn + g * 900 / (t + 273) * viento * np.maximum(es - ea, 0)) / (delta + g * (1 + .34 * viento)), 0)
