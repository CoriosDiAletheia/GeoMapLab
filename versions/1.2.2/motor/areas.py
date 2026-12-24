"""Áreas con nombre: polígonos, rectángulos, círculos, franjas y puntos. Medidas geodésicas sobre WGS 84."""
from __future__ import annotations
import csv
import json
import math
import re
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET

import shapely
from pyproj import Geod, Transformer
from shapely.geometry import LineString, MultiPoint, Point, Polygon, mapping, shape
from shapely.ops import unary_union

from .idioma import i18n
from .catalogo import COLORES
from .nucleo import DATOS, area_sana, carpeta_resultados, escribir_json, nombre_carpeta

GEOD = Geod(ellps='WGS84')
_ARCH = DATOS / 'areas.json'
_lock = threading.RLock()
METROS = i18n('Las coordenadas no están en grados: parecen metros (UTM) y el archivo no dice de qué zona. Expórtalo en WGS 84, latitud y longitud (EPSG:4326).')


def transform(f, g):
    return shapely.transform(g, f, interleaved=False)


def proyeccion_local(lat, lon):
    """Azimutal equidistante centrada en la zona: metros reales desde el centro. Devuelve (ida, vuelta)."""
    crs = f'+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs'
    return (Transformer.from_crs('EPSG:4326', crs, always_xy=True).transform, Transformer.from_crs(crs, 'EPSG:4326', always_xy=True).transform)


def _num(v, nombre, minimo=None, maximo=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(i18n('Falta un número válido en «{0}».', nombre)) from None
    if not math.isfinite(v) or (minimo is not None and v < minimo) or (maximo is not None and v > maximo):
        raise ValueError(i18n('«{0}» está fuera de rango.', nombre))
    return v


def _punto(p, nombre='punto'):
    return _num(p[1], i18n('longitud del {0}', nombre), -180, 180), _num(p[0], i18n('latitud del {0}', nombre), -85, 85)


def construir(e: dict):
    """Geometría a partir de la descripción. Los puntos llegan como [lat, lon]."""
    t = e.get('tipo')
    if t == 'geojson':
        g = shapely.force_2d(shape(e['geometria']))
    elif t in ('poligono', 'envolvente'):
        pts = [_punto(p) for p in e.get('puntos', [])]
        if len(set(pts)) < 3:
            raise ValueError(i18n('Un polígono necesita al menos tres puntos distintos.'))
        g = MultiPoint(pts).convex_hull if t == 'envolvente' else Polygon(pts)
    elif t in ('circulo', 'rectangulo'):
        lon, lat = _punto(e.get('centro') or [None, None], 'centro')
        _, vuelta = proyeccion_local(lat, lon)
        if t == 'circulo':
            g = transform(vuelta, Point(0, 0).buffer(_num(e.get('radio_m'), 'radio', 1, 2.5e6), quad_segs=64))
        else:
            a, b = _num(e.get('ancho_m'), 'ancho', 1, 5e6) / 2, _num(e.get('alto_m'), 'alto', 1, 5e6) / 2
            g = shapely.segmentize(Polygon([(-a, -b), (a, -b), (a, b), (-a, b)]), max(a, b) / 8)
            g = transform(vuelta, shapely.affinity.rotate(g, -_num(e.get('giro') or 0, 'giro', -360, 360), origin=(0, 0)))
    elif t == 'corredor':
        pts = [_punto(p) for p in e.get('puntos', [])]
        if len(set(pts)) < 2:
            raise ValueError(i18n('Una franja necesita una línea de al menos dos puntos.'))
        c = LineString(pts).envelope.centroid
        ida, vuelta = proyeccion_local(c.y, c.x)
        g = transform(vuelta, transform(ida, LineString(pts)).buffer(_num(e.get('ancho_m'), 'ancho', 1, 1e6) / 2, quad_segs=16))
    elif t == 'perimetro':
        g = perimetro(shape(e['geometria']), _num(e.get('distancia_m'), 'distancia', -1e6, 1e6), e.get('forma', 'redondo'), bool(e.get('solo_anillo')))
    else:
        raise ValueError(i18n('Tipo de área desconocido.'))
    if not g.is_valid:
        g = shapely.make_valid(g)
    if g.geom_type == 'GeometryCollection':
        g = unary_union([x for x in g.geoms if x.geom_type in ('Polygon', 'MultiPolygon')])
    if g.is_empty or g.geom_type not in ('Polygon', 'MultiPolygon'):
        raise ValueError(i18n('La figura no encierra ninguna superficie.'))
    _en_grados(g)
    return shapely.set_precision(g, 1e-9)


def _en_grados(g):
    """Un área en metros guardada como si fueran grados dejaba la lista completa sin poder abrirse."""
    o, s, e, n = g.bounds
    if not all(map(math.isfinite, (o, s, e, n))) or o < -181 or e > 181 or s < -90 or n > 90:
        raise ValueError(METROS)


def perimetro(g, distancia_m, forma='redondo', solo_anillo=False):
    """Contorno a cierta distancia: redondo, cuadrado (esquinas vivas), o el círculo o rectángulo que encierra todo."""
    c = g.envelope.centroid
    ida, vuelta = proyeccion_local(c.y, c.x)
    m = transform(ida, g)
    if forma == 'circulo':
        cc = shapely.minimum_bounding_circle(m)
        n = cc.centroid.buffer(shapely.minimum_bounding_radius(m) + distancia_m, quad_segs=64)
    elif forma == 'rectangulo':
        n = m.envelope.buffer(distancia_m, join_style='mitre')
    else:
        n = m.buffer(distancia_m, join_style='mitre' if forma == 'cuadrado' else 'round', quad_segs=16)
    if solo_anillo:
        n = n.symmetric_difference(m) if distancia_m < 0 else n.difference(m)
    return transform(vuelta, n)


def medir(g) -> dict:
    a, p = GEOD.geometry_area_perimeter(shapely.geometry.polygon.orient(g) if g.geom_type == 'Polygon' else
                                        shapely.MultiPolygon([shapely.geometry.polygon.orient(x) for x in g.geoms]))
    o, s, e, n = g.bounds
    c = g.centroid
    ancho = GEOD.inv(o, (s + n) / 2, e, (s + n) / 2)[2]
    alto = GEOD.inv((o + e) / 2, s, (o + e) / 2, n)[2]
    return {'area_m2': abs(a), 'perimetro_m': p, 'caja': [o, s, e, n], 'centro': [c.y, c.x], 'ancho_m': ancho, 'alto_m': alto}


# ---------------------------------------------------------------- archivo
def listar() -> list[dict]:
    with _lock:
        try:
            return [a for a in json.loads(_ARCH.read_text(encoding='utf-8')) if area_sana(a)]
        except (OSError, ValueError):
            return []


def buscar(ident: str) -> dict:
    for a in listar():
        if a['id'] == ident:
            return a
    raise ValueError(i18n('Esa área ya no existe.'))


def _mover_carpeta(antes: str, ahora: str):
    """Los mapas y reportes de un área siguen a su nombre. Devuelve cómo deshacerlo, o None si no había nada que mover."""
    a, b = nombre_carpeta(antes), nombre_carpeta(ahora)
    raiz = carpeta_resultados()
    if a == b or not (raiz / a).is_dir():
        return None
    if a.lower() != b.lower() and (raiz / b).exists():                # nunca se mezclan los mapas de dos carpetas
        raise ValueError(i18n('En tus resultados ya hay una carpeta «{0}» con otros archivos. Elige otro nombre o mueve esa carpeta.', b))
    try:
        (raiz / a).rename(raiz / b)
    except OSError:
        raise ValueError(i18n('No pude renombrar la carpeta «{0}»: tienes abierto algún archivo suyo, quizá en Excel, QGIS o el visor de fotos. Ciérralo e inténtalo otra vez.', a)) from None
    return lambda: (raiz / b).rename(raiz / a)


def guardar(e: dict) -> dict:
    with _lock:
        todas = listar()
        previa = next((a for a in todas if a['id'] == e.get('id')), None)
        if previa and 'tipo' not in e:                              # solo cambia nombre, color o notas
            nueva = {**previa, **{k: str(e[k]) for k in ('nombre', 'color', 'notas') if k in e}}
        else:
            g = construir(e)
            nueva = {'id': previa['id'] if previa else f'a{int(time.time() * 1000):x}', 'nombre': str(e.get('nombre') or '').strip(), 'color': e.get('color') or COLORES[len(todas) % len(COLORES)],
                     'notas': str(e.get('notas') or ''), 'tipo': e['tipo'], 'parametros': {k: e[k] for k in ('centro', 'radio_m', 'ancho_m', 'alto_m', 'giro', 'puntos', 'distancia_m', 'forma') if k in e},
                     'geometria': mapping(g), 'medidas': medir(g), 'creada': previa['creada'] if previa else time.strftime('%Y-%m-%d %H:%M')}
        base = nueva['nombre'].strip() or i18n('Área {0}', len(todas) + 1)
        otros = {nombre_carpeta(a['nombre']).lower() for a in todas if a['id'] != nueva['id']}
        nombre, k = base, 2
        while nombre_carpeta(nombre).lower() in otros:              # dos áreas nunca comparten carpeta
            nombre, k = f'{base} ({k})', k + 1
        nueva['nombre'] = nombre
        nueva = json.loads(json.dumps(nueva))                       # listas, igual que al leer del disco
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', nueva['color']):
            nueva['color'] = COLORES[0]
        todas = [nueva if a['id'] == nueva['id'] else a for a in todas] if previa else todas + [nueva]
        deshacer = _mover_carpeta(previa['nombre'], nombre) if previa else None
        try:
            escribir_json(_ARCH, todas)
        except BaseException:
            if deshacer:
                deshacer()
            raise
        return {**nueva, 'carpeta_renombrada': True} if deshacer else nueva


def borrar(ident: str) -> None:
    with _lock:
        escribir_json(_ARCH, [a for a in listar() if a['id'] != ident])


def _crs_de(d):
    """Sistema de coordenadas que declara un GeoJSON (los programas de mapas lo escriben cuando no son grados). None si son grados."""
    n = str((((d.get('crs') or {}).get('properties') or {}).get('name')) or '')
    m = re.search(r'EPSG:+(?:[\d.]*:)?(\d+)$', n)
    if not m or m[1] in ('4326', '4979'):
        return None
    try:
        return Transformer.from_crs(f'EPSG:{m[1]}', 'EPSG:4326', always_xy=True).transform
    except Exception:
        raise ValueError(i18n('No conozco el sistema de coordenadas EPSG:{0} del archivo. Expórtalo en WGS 84 (EPSG:4326).', m[1])) from None


_LAT, _LON = {'lat', 'latitud', 'latitude', 'y', 'lat_dd', 'latdd'}, {'lon', 'lng', 'long', 'longitud', 'longitude', 'x', 'lon_dd', 'londd'}
_CIFRA = re.compile(r'[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?')


def puntos_csv(texto: str) -> list[list[float]]:
    """[lat, lon] de una tabla. Primero manda el encabezado; sin él se ignoran nombres e identificadores y se deduce el orden."""
    filas = [l for l in texto.lstrip('\ufeff').splitlines() if l.strip()]
    if not filas:
        raise ValueError(i18n('El archivo está vacío.'))
    sep = next((s for s in ('\t', ';', ',') if s in filas[0]), None)
    if sep == ',' and all(';' in f for f in filas[1:]):
        sep = ';'
    coma = sep in ('\t', ';') or sep is None                          # 19,45 con coma decimal
    corta = lambda l: [x.strip().strip('"\'') for x in (next(csv.reader([l], delimiter=sep)) if sep else l.split())]
    num = lambda x: float(q) if _CIFRA.fullmatch(q := (x.replace(',', '.') if coma else x).rstrip('°').strip()) else None
    cab = [re.sub(r'[^a-z_]', '', unicodedata.normalize('NFD', x).lower()) for x in corta(filas[0])]
    a, b = (next((i for i, x in enumerate(cab) if x in n), None) for n in (_LAT, _LON))
    if a is not None and b is not None:
        pts = []
        for i, l in enumerate(filas[1:], 2):
            f = corta(l)
            v = [num(f[j]) if j < len(f) else None for j in (a, b)]
            if None in v:
                raise ValueError(i18n('Renglón {0}: no reconozco la latitud y la longitud.', i))
            pts.append(v)
    else:
        t = [q for q in ([num(x) for x in corta(l)] for l in filas) if sum(x is not None for x in q) >= 2]
        if not t:
            raise ValueError(i18n('No encontré dos columnas de números. Pon un encabezado con «lat» y «lon».'))
        n = min(map(len, t))
        cols = [j for j in range(n) if all(q[j] is not None for q in t)]
        if len(cols) > 2 and all(q[cols[0]] == t[0][cols[0]] + i for i, q in enumerate(t)) and float(t[0][cols[0]]).is_integer():
            cols = cols[1:]                                          # 1, 2, 3… es un número de punto, no una coordenada
        if len(cols) < 2:
            raise ValueError(i18n('No encontré dos columnas de números. Pon un encabezado con «lat» y «lon».'))
        pts = [[q[cols[0]], q[cols[1]]] for q in t]
        mx = lambda p: 14 <= p[0] <= 33.5 and -119 <= p[1] <= -86
        al_reves = [q[::-1] for q in pts]
        if any(90 < abs(p[0]) <= 180 for p in pts) and all(abs(p[1]) <= 90 for p in pts) or all(map(mx, al_reves)) and not any(map(mx, pts)):
            pts = al_reves                                           # vienen como longitud, latitud
    if any(abs(p[0]) > 90 or abs(p[1]) > 180 for p in pts):
        raise ValueError(METROS)
    return pts


def importar(nombre: str, texto: str) -> list[dict]:
    """GeoJSON, KML, GPX o CSV (lat, lon). Los polígonos entran tal cual; una lista de puntos se une en un polígono."""
    ext, base = nombre.lower().rsplit('.', 1)[-1], re.sub(r'\.[^.]+$', '', nombre)
    hechas = []
    if ext in ('geojson', 'json'):
        d = json.loads(texto.lstrip('\ufeff'))
        pasa = _crs_de(d)
        for i, f in enumerate(d.get('features') or ([d] if d.get('type') == 'Feature' else [{'geometry': d, 'properties': {}}])):
            if (f.get('geometry') or {}).get('type') in ('Polygon', 'MultiPolygon'):
                p = f.get('properties') or {}
                g = f['geometry'] if not pasa else mapping(transform(pasa, shapely.force_2d(shape(f['geometry']))))
                hechas.append(guardar({'tipo': 'geojson', 'geometria': g, 'nombre': p.get('nombre') or p.get('name') or p.get('NOMBRE') or p.get('NOMGEO') or f'{base} {i + 1}'}))
    elif ext == 'kml':
        if '<!ENTITY' in texto:
            raise ValueError(i18n('El KML trae contenido no permitido.'))
        raiz = ET.fromstring(texto.encode())
        for i, m in enumerate(x for x in raiz.iter() if x.tag.endswith('Placemark')):
            nom = next((x.text for x in m if x.tag.endswith('name') and x.text), f'{base} {i + 1}')
            polis = []
            for pol in (x for x in m.iter() if x.tag.endswith('}Polygon') or x.tag == 'Polygon'):
                aros = [[tuple(map(float, q.split(',')[:2])) for q in c.text.split()] for c in pol.iter() if c.tag.endswith('coordinates') and c.text]
                if aros and len(aros[0]) > 3:
                    polis.append(Polygon(aros[0], aros[1:]))
            if polis:
                hechas.append(guardar({'tipo': 'geojson', 'geometria': mapping(unary_union(polis)), 'nombre': nom}))
    elif ext in ('csv', 'txt', 'gpx'):
        if ext == 'gpx':
            if '<!ENTITY' in texto:
                raise ValueError(i18n('El GPX trae contenido no permitido.'))
            pts = [[float(x.get('lat')), float(x.get('lon'))] for x in ET.fromstring(texto.encode()).iter() if x.tag.endswith(('trkpt', 'rtept', 'wpt'))]
        else:
            pts = puntos_csv(texto)
        hechas.append(guardar({'tipo': 'poligono', 'puntos': pts, 'nombre': base}))
    else:
        raise ValueError(i18n('Usa un archivo GeoJSON, KML, GPX o CSV.'))
    if not hechas:
        raise ValueError(i18n('El archivo no trae polígonos.'))
    return hechas
