"""Ductos de tres orígenes, cada uno con su error: propios (planos, campo), oficiales (SEMARNAT) y OpenStreetMap."""
from __future__ import annotations
import csv
import hashlib
import json
import threading
import time
import xml.etree.ElementTree as ET

import numpy as np
import shapely
from shapely.geometry import LineString, mapping, shape

from .idioma import i18n
from .areas import perimetro, proyeccion_local, transform
from . import temporal
from .nucleo import DATOS, escribir_json, pedir_json

PROPIOS = DATOS / 'ductos_propios.geojson'
_lock = threading.Lock()
ERROR_OSM, ERROR_CNIH, ERROR_ESQUEMA = 25.0, 100.0, 2000.0            # supuestos: ninguna de esas fuentes publica su exactitud
COLORES = {'Petróleo crudo': '#7a3b2e', 'Gas natural': '#e0a030', 'Amoniaco': '#8e44ad', 'Combustibles': '#d1495b', 'Salmuera': '#2a9d8f', 'Agua': '#2f7fb8', 'Sin dato': '#5b6058'}
ALIAS = [('amon', 'Amoniaco'), ('ammon', 'Amoniaco'), ('salmuera', 'Salmuera'), ('brine', 'Salmuera'), ('sal', 'Salmuera'), ('gas natural', 'Gas natural'), ('dulce', 'Gas natural'), ('gasoducto', 'Gas natural'), ('combust', 'Combustibles'), ('poliducto', 'Combustibles'), ('gasolin', 'Combustibles'), ('diesel', 'Combustibles'),
         ('crudo', 'Petróleo crudo'), ('oleo', 'Petróleo crudo'), ('petr', 'Petróleo crudo'), ('istmo', 'Petróleo crudo'), ('maya', 'Petróleo crudo'), ('olmeca', 'Petróleo crudo'), ('aceite', 'Petróleo crudo'), ('acueducto', 'Agua'), ('agua', 'Agua'), ('gas', 'Gas natural')]
OFICIAL = 'https://geomaticasig1.semarnat.gob.mx/arcgis/rest/services/'


def sustancia(t):
    t = str(t or '').lower()
    return next((v for k, v in ALIAS if k in t), 'Sin dato')


def listar():
    with _lock:
        try:
            return json.loads(PROPIOS.read_text(encoding='utf-8'))['features']
        except (OSError, ValueError, KeyError):
            return []


def _guardar(fs):
    escribir_json(PROPIOS, {'type': 'FeatureCollection', 'features': fs})


def _numero(v, base, lo, hi, que):
    try:
        x = float(base if v in (None, '') else v)
    except (TypeError, ValueError):
        raise ValueError(i18n('{0}: escribe un número.', que)) from None
    if not lo <= x <= hi:
        raise ValueError(i18n('{0}: usa un valor de {1} a {2}.', que, f'{lo:g}', f'{hi:g}'))
    return x


def importar(nombre, texto, fuente='', error_m=None):
    """GeoJSON, KML o CSV (ducto, lat, lon en orden). Error por defecto: 10 m."""
    ext = nombre.lower().rsplit('.', 1)[-1]
    err = _numero(error_m, 10, .01, 5000, i18n('Error del trazo'))
    nuevos = []

    def agrega(g, p):
        for q in getattr(g, 'geoms', [g]):
            if q.geom_type != 'LineString' or q.length == 0:
                continue
            o, s, e, n = q.bounds
            if not (-180 <= o <= e <= 180 and -90 <= s <= n <= 90):
                raise ValueError(i18n('Las coordenadas tienen que venir en latitud y longitud (WGS 84).'))
            nuevos.append({'type': 'Feature', 'geometry': mapping(shapely.force_2d(q)), 'properties': {
                'id': hashlib.sha1((nombre + q.wkt + str(time.time_ns())).encode()).hexdigest()[:10], 'nombre': str(p.get('nombre') or p.get('name') or i18n('Ducto'))[:160], 'sustancia': sustancia(p.get('sustancia') or p.get('substance') or p.get('nombre') or p.get('name')),
                'diametro': str(p.get('diametro') or p.get('diameter') or '')[:20], 'operador': str(p.get('operador') or p.get('operator') or '')[:80], 'fuente': str(p.get('fuente') or fuente or nombre)[:160],
                'error_m': _numero(p.get('error_m'), err, .01, 5000, i18n('Error del trazo')), 'cargado': time.strftime('%Y-%m-%d')}})
    if ext in ('geojson', 'json'):
        d = json.loads(texto)
        for f in d.get('features') or [d]:
            if f.get('geometry'):
                agrega(shape(f['geometry']), f.get('properties') or {})
    elif ext == 'kml':
        if '<!ENTITY' in texto:
            raise ValueError(i18n('El KML trae contenido no permitido.'))
        for m in (x for x in ET.fromstring(texto.encode()).iter() if x.tag.endswith('Placemark')):
            nom = next((x.text for x in m if x.tag.endswith('name') and x.text), i18n('Ducto'))
            for l in (x for x in m.iter() if x.tag.endswith('LineString')):
                c = next((x.text for x in l if x.tag.endswith('coordinates') and x.text), '')
                co = [tuple(map(float, q.split(',')[:2])) for q in c.split()]
                if len(co) > 1:
                    agrega(LineString(co), {'nombre': nom})
    elif ext == 'csv':
        gr = {}
        for r in csv.DictReader(texto.lstrip('\ufeff').splitlines()):
            r = {str(k).strip().lower(): v for k, v in r.items()}
            if not {'ducto', 'lat', 'lon'} <= set(r):
                raise ValueError(i18n('El CSV necesita las columnas ducto, lat y lon.'))
            gr.setdefault(r['ducto'], ([], r))[0].append((float(r['lon']), float(r['lat'])))
        for k, (co, r) in gr.items():
            if len(co) > 1:
                agrega(LineString(co), {**r, 'nombre': k})
    else:
        raise ValueError(i18n('Usa un archivo GeoJSON, KML o CSV.'))
    if not nuevos:
        raise ValueError(i18n('El archivo no trae líneas.'))
    fs = listar()
    with _lock:
        _guardar(fs + nuevos)
    return nuevos


def borrar(ident):
    fs = [f for f in listar() if f['properties'].get('id') != ident]
    with _lock:
        _guardar(fs)


def oficiales(caja):
    """Capas públicas de la SEMARNAT. Se consulta un rectángulo redondeado a 0.1 grados: el sitio exacto no sale de este equipo."""
    import math
    c = [math.floor(caja[0] * 10) / 10, math.floor(caja[1] * 10) / 10, math.ceil(caja[2] * 10) / 10, math.ceil(caja[3] * 10) / 10]
    ruta = temporal.carpeta() / f"semarnat_ductos_{'_'.join(f'{x:.1f}' for x in c)}.json"
    if ruta.exists() and time.time() - ruta.stat().st_mtime < 90 * 86400:
        return json.loads(ruta.read_text(encoding='utf-8'))
    r = []
    for capa, err, fuente in (('apsDev/Beneficio_Ambiental_ASEA_test/MapServer/2', ERROR_CNIH, i18n('SEMARNAT, datos de Pemex y CNIH')), ('EstructuraBase/Socioecon%C3%B3mica_Infraestructura/MapServer/3', ERROR_ESQUEMA, i18n('SEMARNAT, trazo esquemático de SENER'))):
        d = pedir_json(OFICIAL + capa + '/query', params={'f': 'geojson', 'geometry': ','.join(map(str, c)), 'geometryType': 'esriGeometryEnvelope', 'inSR': 4326, 'outSR': 4326, 'spatialRel': 'esriSpatialRelIntersects', 'outFields': '*', 'returnGeometry': 'true'})
        if 'features' not in d:
            raise RuntimeError(i18n('La SEMARNAT no entregó los ductos.'))
        for f in d['features']:
            p = f.get('properties') or {}
            if f.get('geometry'):
                r.append({'geometry': f['geometry'], 'properties': {'nombre': p.get('denominaci') or p.get('ducto') or i18n('Ducto'), 'sustancia': sustancia(f"{p.get('servicio') or ''} {p.get('tipo_de_hi') or ''}"), 'diametro': f"{p['dimetro_ex']}\"" if p.get('dimetro_ex') else '',
                                                                    'operador': 'Pemex', 'estado': p.get('ltimo_esta') or '', 'fuente': fuente, 'error_m': err}})
    escribir_json(ruta, r)
    return r


def reunir(geom, distancia_m=0):
    """Todos los ductos dentro y alrededor. Devuelve (filas, avisos)."""
    from . import infra as I
    caja = perimetro(geom, distancia_m).bounds if distancia_m else geom.bounds
    c = geom.envelope.centroid
    ida, _ = proyeccion_local(c.y, c.x)
    m = transform(ida, geom)
    crudos, avisos = [(f['geometry'], f['properties']) for f in listar()], []
    try:
        crudos += [(f['geometry'], f['properties']) for f in oficiales(caja)]
    except (RuntimeError, OSError, ValueError) as e:
        avisos.append(i18n('Sin capa oficial: {0}', e))
    try:
        for q in I.en_area(geom, {'tipos': {'ductos': []}}, [distancia_m] if distancia_m else []):
            crudos.append((mapping(q['geom']), {'nombre': q['nombre'] or q['tipo'], 'sustancia': sustancia(f"{q['sustancia']} {q['tipo']}"), 'diametro': str(q['detalle'].get('diameter', '')), 'operador': q['operador'], 'fuente': 'OpenStreetMap', 'error_m': ERROR_OSM}))
    except (RuntimeError, OSError) as e:
        avisos.append(i18n('Sin OpenStreetMap: {0}', e))
    filas = []
    for g, p in crudos:
        g = shape(g)
        if g.geom_type not in ('LineString', 'MultiLineString'):
            continue
        l = transform(ida, g)
        d = m.distance(l)
        if d > distancia_m:
            continue
        banda = l.buffer(p['error_m'])
        filas.append({**p, 'geom': g, 'local': l, 'distancia_m': round(d, 1), 'distancia_min_m': round(max(d - p['error_m'], 0), 1), 'largo_dentro_m': round(m.intersection(l).length, 1), 'banda_dentro_m2': round(m.intersection(banda).area, 1)})
    return sorted(filas, key=lambda f: (f['distancia_m'], f['error_m'])), avisos


COLUMNAS = ['nombre', 'sustancia', 'diametro', 'operador', 'estado', 'fuente', 'error_m', 'distancia_m', 'distancia_min_m', 'largo_dentro_m', 'banda_dentro_m2']


def a_csv(ruta, filas):
    seguro = lambda v: "'" + v if isinstance(v, str) and v[:1] in '=+-@' else v
    with open(ruta, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow([i18n(k) for k in COLUMNAS])
        w.writerows([seguro(i18n(x.get(k, '')) if k == 'sustancia' else x.get(k, '')) for k in COLUMNAS] for x in filas)
