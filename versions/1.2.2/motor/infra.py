"""Infraestructura de México desde OpenStreetMap, en una base local (SQLite con índice espacial). Búsqueda con filtros por todo."""
from __future__ import annotations
import csv
import json
import os
import re
import sqlite3
import time
from functools import lru_cache

import shapely
from shapely import wkb
from shapely.geometry import mapping

from .idioma import i18n, tipo
from .areas import GEOD, perimetro, proyeccion_local, transform
from .nucleo import DATOS, Trabajo, sesion

URL_PBF = 'https://download.geofabrik.de/north-america/mexico-latest.osm.pbf'
PBF, BASE = DATOS / 'mexico-latest.osm.pbf', DATOS / 'infraestructura.sqlite'

# categoría: (nombre, color)
CATEGORIAS = {
    'ductos': ('Ductos', '#d1495b'), 'petroleo': ('Petróleo, gas y combustibles', '#7a3b2e'), 'electricidad': ('Electricidad', '#e0a030'),
    'agua': ('Agua potable y riego', '#2f7fb8'), 'drenaje': ('Drenaje y saneamiento', '#6b705c'), 'hidrografia': ('Ríos, arroyos y cuerpos de agua', '#5aa9c9'),
    'mineria': ('Minería', '#9c6644'), 'industria': ('Industria', '#8d6a9f'), 'telecom': ('Telecomunicaciones', '#4f6d9a'),
    'transporte': ('Carreteras y caminos', '#5b6058'), 'ferrocarril': ('Ferrocarril', '#343a40'), 'aereo': ('Aeropuertos', '#4d8f91'), 'maritimo': ('Puertos', '#1d5c7a'),
    'residuos': ('Residuos', '#7f7f4c'), 'salud': ('Salud', '#c44569'), 'educacion': ('Educación', '#b08d2e'), 'emergencia': ('Seguridad y emergencia', '#c2703d'),
    'gobierno': ('Gobierno y servicios', '#6c757d'), 'naturaleza': ('Rasgos naturales', '#3e7d5a'), 'protegidas': ('Áreas protegidas', '#588157'),
    'patrimonio': ('Patrimonio y arqueología', '#a3518f'), 'uso': ('Uso de suelo', '#a7a37e'), 'localidades': ('Localidades', '#101210'),
}
_SUST = [('ammon', 'Amoniaco'), ('gasoline', 'Combustibles'), ('gasolina', 'Combustibles'), ('gasoil', 'Combustibles'), ('amon', 'Amoniaco'), ('methane', 'Gas natural'), ('cng', 'Gas natural'), ('biogas', 'Gas'), ('petroleum', 'Petróleo'), ('leachate', 'Lixiviados'), ('natural_gas', 'Gas natural'), ('lng', 'Gas natural'), ('lpg', 'Gas LP'), ('propane', 'Gas LP'), ('ethane', 'Etano'), ('gas', 'Gas'), ('crude', 'Petróleo crudo'), ('oil', 'Petróleo'),
         ('fuel', 'Combustibles'), ('gasoline', 'Combustibles'), ('diesel', 'Combustibles'), ('petrol', 'Combustibles'), ('hydrocarbon', 'Hidrocarburos'), ('condensate', 'Hidrocarburos'),
         ('sewage', 'Drenaje'), ('waste', 'Drenaje'), ('storm', 'Drenaje pluvial'), ('rain', 'Drenaje pluvial'), ('steam', 'Vapor'), ('brine', 'Salmuera'), ('slurry', 'Mineral en pulpa'), ('mineral', 'Mineral en pulpa'),
         ('ore', 'Mineral en pulpa'), ('chemical', 'Químicos'), ('ethylene', 'Etileno'), ('oxygen', 'Oxígeno'), ('nitrogen', 'Nitrógeno'), ('hydrogen', 'Hidrógeno'), ('carbon', 'CO₂'), ('co2', 'CO₂'), ('water', 'Agua')]
_HIDROCARBUROS = {'Gas', 'Gas natural', 'Gas LP', 'Etano', 'Petróleo', 'Petróleo crudo', 'Combustibles', 'Hidrocarburos'}
_VIAS = {'motorway': 'Autopista', 'trunk': 'Carretera troncal', 'primary': 'Carretera primaria', 'secondary': 'Carretera secundaria', 'tertiary': 'Carretera local', 'unclassified': 'Camino vecinal', 'track': 'Terracería o brecha'}
_AMEN = {'fuel': ('petroleo', 'Gasolinera'), 'hospital': ('salud', 'Hospital'), 'clinic': ('salud', 'Clínica'), 'doctors': ('salud', 'Consultorio'), 'pharmacy': ('salud', 'Farmacia'),
         'school': ('educacion', 'Escuela'), 'university': ('educacion', 'Universidad'), 'college': ('educacion', 'Preparatoria o técnica'), 'kindergarten': ('educacion', 'Preescolar'), 'library': ('educacion', 'Biblioteca'),
         'research_institute': ('educacion', 'Centro de investigación'), 'police': ('emergencia', 'Policía'), 'fire_station': ('emergencia', 'Bomberos'), 'townhall': ('gobierno', 'Ayuntamiento'), 'courthouse': ('gobierno', 'Juzgado'),
         'prison': ('gobierno', 'Prisión'), 'post_office': ('gobierno', 'Correos'), 'bank': ('gobierno', 'Banco'), 'marketplace': ('gobierno', 'Mercado'), 'place_of_worship': ('gobierno', 'Templo'), 'grave_yard': ('gobierno', 'Panteón'),
         'charging_station': ('electricidad', 'Cargador de autos'), 'bus_station': ('transporte', 'Central de autobuses'), 'ferry_terminal': ('maritimo', 'Terminal de transbordador'),
         'recycling': ('residuos', 'Reciclaje'), 'waste_transfer_station': ('residuos', 'Estación de transferencia'), 'waste_disposal': ('residuos', 'Depósito de basura'), 'drinking_water': ('agua', 'Toma de agua'), 'water_point': ('agua', 'Toma de agua')}
_MM = {'water_works': ('agua', 'Planta potabilizadora'), 'water_well': ('agua', 'Pozo de agua'), 'water_tower': ('agua', 'Tanque elevado'), 'reservoir_covered': ('agua', 'Tanque de agua'), 'pumping_station': ('agua', 'Estación de bombeo'),
       'wastewater_plant': ('drenaje', 'Planta de tratamiento'), 'petroleum_well': ('petroleo', 'Pozo petrolero'), 'offshore_platform': ('petroleo', 'Plataforma marina'), 'gasometer': ('petroleo', 'Depósito de gas'),
       'flare': ('petroleo', 'Quemador'), 'works': ('industria', 'Fábrica'), 'silo': ('industria', 'Silo'), 'chimney': ('industria', 'Chimenea'), 'kiln': ('industria', 'Horno'), 'mineshaft': ('mineria', 'Tiro de mina'),
       'adit': ('mineria', 'Socavón'), 'tailings_pond': ('mineria', 'Presa de jales'), 'spoil_heap': ('mineria', 'Terrero'), 'communications_tower': ('telecom', 'Torre de comunicación'), 'mast': ('telecom', 'Antena'),
       'pier': ('maritimo', 'Muelle'), 'breakwater': ('maritimo', 'Rompeolas'), 'lighthouse': ('maritimo', 'Faro'), 'monitoring_station': ('gobierno', 'Estación de monitoreo'), 'dyke': ('hidrografia', 'Bordo'), 'embankment': None}
_POWER = {'line': 'Línea de transmisión', 'minor_line': 'Línea de distribución', 'cable': 'Cable eléctrico', 'substation': 'Subestación', 'plant': 'Central eléctrica', 'generator': 'Generador', 'transformer': 'Transformador', 'switch': 'Seccionador'}
_AGUA = {'river': ('hidrografia', 'Río'), 'stream': ('hidrografia', 'Arroyo'), 'canal': ('agua', 'Canal'), 'ditch': ('agua', 'Zanja o acequia'), 'drain': ('drenaje', 'Dren'), 'dam': ('agua', 'Presa (cortina)'), 'weir': ('agua', 'Vertedor'),
         'waterfall': ('hidrografia', 'Cascada'), 'lock_gate': ('agua', 'Compuerta'), 'pressurised': ('agua', 'Conducto a presión')}
_USO = {'industrial': ('industria', 'Zona industrial'), 'quarry': ('mineria', 'Mina a cielo abierto o banco'), 'landfill': ('residuos', 'Relleno sanitario'), 'reservoir': ('agua', 'Embalse'), 'basin': ('drenaje', 'Vaso regulador'), 'port': ('maritimo', 'Recinto portuario'),
        'railway': ('ferrocarril', 'Patio ferroviario'), 'salt_pond': ('industria', 'Salina'), 'residential': ('uso', 'Zona habitacional'), 'commercial': ('uso', 'Zona comercial'), 'retail': ('uso', 'Comercio'), 'farmland': ('uso', 'Cultivo'),
        'orchard': ('uso', 'Huerta'), 'greenhouse_horticulture': ('uso', 'Invernaderos'), 'forest': ('uso', 'Forestal'), 'aquaculture': ('uso', 'Acuacultura'), 'cemetery': ('gobierno', 'Panteón'), 'military': None}
_NAT = {'volcano': 'Volcán', 'peak': 'Cerro', 'cave_entrance': 'Cueva', 'spring': 'Manantial', 'hot_spring': 'Manantial termal', 'geyser': 'Géiser', 'sinkhole': 'Dolina o cenote', 'cliff': 'Escarpe', 'ridge': 'Parteaguas', 'saddle': 'Puerto', 'wetland': 'Humedal', 'bay': 'Bahía'}
_LUGAR = {'city': 'Ciudad', 'town': 'Localidad urbana', 'village': 'Pueblo', 'hamlet': 'Ranchería', 'suburb': 'Colonia o barrio', 'neighbourhood': 'Colonia o barrio', 'locality': 'Paraje', 'isolated_dwelling': 'Vivienda aislada', 'island': 'Isla'}
_AERO = {'aerodrome': 'Aeropuerto o aeródromo', 'runway': 'Pista', 'helipad': 'Helipuerto', 'terminal': 'Terminal aérea'}
_RIEL = {'rail': 'Vía férrea', 'light_rail': 'Tren ligero', 'subway': 'Metro', 'tram': 'Tranvía', 'narrow_gauge': 'Vía angosta', 'disused': 'Vía en desuso', 'abandoned': 'Vía abandonada', 'construction': 'Vía en construcción', 'station': 'Estación de tren', 'halt': 'Estación de tren', 'level_crossing': 'Cruce de tren'}
_HIST = {'archaeological_site': 'Sitio arqueológico', 'ruins': 'Ruinas', 'monument': 'Monumento', 'mine': 'Mina histórica', 'aqueduct': 'Acueducto histórico', 'fort': 'Fuerte'}
_INDS = {'refinery': ('petroleo', 'Refinería'), 'oil': ('petroleo', 'Instalación petrolera'), 'gas': ('petroleo', 'Instalación de gas'), 'oil_storage': ('petroleo', 'Terminal de almacenamiento'), 'petroleum_terminal': ('petroleo', 'Terminal de almacenamiento'),
         'fuel': ('petroleo', 'Terminal de almacenamiento'), 'mine': ('mineria', 'Mina'), 'port': ('maritimo', 'Recinto portuario'), 'chemical': ('industria', 'Planta química')}
_LINEALES = {'pipeline', 'pier', 'breakwater', 'dyke'}

FILTRO = [('man_made', k) for k in [*_MM, 'pipeline', 'storage_tank', 'tower', 'penstock'] if k != 'embankment'] + [('power', k) for k in _POWER] + [('waterway', k) for k in _AGUA] + [('landuse', k) for k in _USO if k != 'military'] \
    + [('natural', k) for k in [*_NAT, 'water']] + [('place', k) for k in _LUGAR] + [('aeroway', k) for k in _AERO] + [('railway', k) for k in _RIEL] + [('historic', k) for k in _HIST] + [('industrial', k) for k in _INDS] \
    + [('amenity', k) for k in _AMEN] + [('highway', k) for k in _VIAS] + [('boundary', 'protected_area'), ('boundary', 'national_park'), ('leisure', 'nature_reserve'), ('leisure', 'marina'), ('telecom', 'exchange'),
                                                                     ('telecom', 'data_center'), ('communication', 'line'), ('pipeline', 'substation'), ('pipeline', 'valve'), ('pipeline', 'marker'), ('geological', 'outcrop'), ('geological', 'volcanic_vent'),
                                                                     ('geological', 'volcanic_lava_field'), ('geological', 'volcanic_caldera_rim'), ('harbour', 'yes'), ('emergency', 'ambulance_station'), ('social_facility', 'shelter')]


def sustancia(t):
    s = ' '.join(t.get(k, '') for k in ('substance', 'content', 'type')).lower()
    for k, v in _SUST:
        if re.search(rf'(^|[^a-z]){k}', s) or (len(k) > 4 and k in s):
            return v
    return ''


def clasificar(t: dict):
    """(categoría, tipo, sustancia) o None. El primer criterio que cumple manda: va de lo más específico a lo general."""
    mm = t.get('man_made')
    s = sustancia(t) if mm in ('pipeline', 'storage_tank', 'penstock') or 'pipeline' in t else ''
    if mm == 'pipeline':
        if s.startswith('Drenaje'):
            return 'drenaje', 'Tubería de drenaje', s
        return 'ductos', {'Agua': 'Acueducto o tubería de agua', 'Gas natural': 'Gasoducto', 'Gas': 'Gasoducto', 'Gas LP': 'Ducto de gas LP', 'Petróleo crudo': 'Oleoducto', 'Petróleo': 'Oleoducto', 'Combustibles': 'Poliducto',
                          'Amoniaco': 'Amoniacoducto', 'Mineral en pulpa': 'Mineroducto'}.get(s, f'Ducto de {s.lower()}' if s else 'Ducto sin sustancia registrada'), s
    if t.get('pipeline') in ('substation', 'valve', 'marker'):
        return 'ductos', {'substation': 'Estación de ducto', 'valve': 'Válvula de ducto', 'marker': 'Señal de ducto'}[t['pipeline']], s
    if mm == 'penstock':
        return 'electricidad', 'Tubería forzada', 'Agua'
    if mm == 'storage_tank':
        return ('agua', 'Tanque de agua', s) if s == 'Agua' else ('drenaje', 'Tanque de aguas residuales', s) if s.startswith('Drenaje') else ('petroleo', 'Tanque de almacenamiento', s) if s in _HIDROCARBUROS else ('industria', 'Tanque industrial', s) if s else ('industria', 'Tanque sin contenido registrado', '')
    if mm == 'tower':
        return ('telecom', 'Torre de comunicación', '') if t.get('tower:type') == 'communication' or any(k.startswith('communication') for k in t) else None
    if mm == 'pumping_station' and sustancia(t).startswith('Drenaje'):
        return 'drenaje', 'Cárcamo de bombeo', 'Drenaje'
    if mm == 'pumping_station' and sustancia(t) not in ('', 'Agua'):
        return 'ductos', 'Estación de ducto', sustancia(t)
    if t.get('industrial') in _INDS:
        return (*_INDS[t['industrial']], '')
    if _MM.get(mm):
        return (*_MM[mm], '')
    if t.get('power') in _POWER:
        return 'electricidad', _POWER[t['power']], ''
    if t.get('communication') == 'line' or t.get('telecom') in ('exchange', 'data_center'):
        return 'telecom', {'exchange': 'Central telefónica', 'data_center': 'Centro de datos'}.get(t.get('telecom'), 'Línea de telecomunicación'), ''
    if t.get('waterway') in _AGUA:
        return (*_AGUA[t['waterway']], '')
    if t.get('amenity') in _AMEN:
        return (*_AMEN[t['amenity']], '')
    if t.get('aeroway') in _AERO:
        return 'aereo', _AERO[t['aeroway']], ''
    if t.get('railway') in _RIEL:
        return 'ferrocarril', _RIEL[t['railway']], ''
    if t.get('highway') in _VIAS:
        return 'transporte', _VIAS[t['highway']], ''
    if t.get('historic') in _HIST:
        return ('mineria', _HIST['mine'], '') if t['historic'] == 'mine' else ('patrimonio', _HIST[t['historic']], '')
    if t.get('boundary') in ('protected_area', 'national_park') or t.get('leisure') == 'nature_reserve':
        return 'protegidas', 'Parque nacional' if t.get('boundary') == 'national_park' else 'Área protegida', ''
    if t.get('leisure') == 'marina' or t.get('harbour') == 'yes':
        return 'maritimo', 'Marina' if t.get('leisure') == 'marina' else 'Puerto', ''
    if t.get('emergency') == 'ambulance_station':
        return 'emergencia', 'Ambulancias', ''
    if t.get('social_facility') == 'shelter':
        return 'emergencia', 'Albergue', ''
    if t.get('natural') == 'water':
        return ('agua', 'Embalse', '') if t.get('water') == 'reservoir' else ('drenaje', 'Vaso regulador', '') if t.get('water') in ('basin', 'wastewater') else ('hidrografia', 'Laguna o cuerpo de agua', '')
    if t.get('natural') in _NAT:
        return 'naturaleza', _NAT[t['natural']], ''
    if 'geological' in t:
        return 'naturaleza', {'outcrop': 'Afloramiento', 'volcanic_vent': 'Boca volcánica', 'volcanic_lava_field': 'Campo de lava'}.get(t['geological'], 'Borde de caldera'), ''
    if t.get('place') in _LUGAR:
        return 'localidades', _LUGAR[t['place']], ''
    if _USO.get(t.get('landuse')):
        return (*_USO[t['landuse']], '')
    return None


_BUSCABLES = ['localidades', 'naturaleza', 'hidrografia', 'aereo', 'mineria', 'petroleo', 'protegidas', 'industria', 'electricidad', 'agua', 'ductos', 'maritimo', 'patrimonio']


def _es_linea(t):
    """Una vía cerrada solo es superficie cuando la etiqueta lo es."""
    return t.get('man_made') in _LINEALES or t.get('power') in ('line', 'minor_line', 'cable') or t.get('highway') in _VIAS or t.get('railway') in ('rail', 'light_rail', 'subway', 'tram', 'narrow_gauge', 'disused', 'abandoned', 'construction') \
        or t.get('waterway') in ('river', 'stream', 'canal', 'ditch', 'drain') or t.get('natural') in ('cliff', 'ridge') or t.get('communication') == 'line'


_DETALLE = ('voltage', 'cables', 'circuits', 'diameter', 'location', 'usage', 'ref', 'capacity', 'plant:source', 'generator:source', 'plant:output:electricity', 'generator:output:electricity', 'pressure', 'depth', 'layer', 'height', 'ele', 'surface', 'lanes',
            'maxspeed', 'tunnel', 'bridge', 'intermittent', 'resource', 'product', 'mineral', 'disused', 'abandoned', 'start_date', 'population', 'website', 'wikidata', 'iata', 'icao', 'gauge', 'electrified', 'brand', 'owner', 'protect_class', 'protection_title', 'content', 'substance', 'description', 'source')


# La misma empresa aparece escrita de muchas formas: se unifica para que el filtro no se deje nada.
_EMPRESAS = [(r'^(pemex|p\.?e\.?mex|petr[oó]leos mexicanos)\b(?! *(gas|log[ií]stica|exploraci|etileno|fertili|transformaci|refinaci|petroqu))', 'Pemex'), (r'^(cfe|c\.f\.e\.?|comisi[oó]n federal de electricidad)$', 'CFE'),
             (r'^(conagua|cna|comisi[oó]n nacional del agua)$', 'Conagua'), (r'^(cenagas|centro nacional de control del gas natural)$', 'Cenagas'), (r'^(telmex|tel[eé]fonos de m[eé]xico)$', 'Telmex'), (r'^(imss|instituto mexicano del seguro social)$', 'IMSS'),
             (r'^(capufe|caminos y puentes federales.*)$', 'Capufe'), (r'^(sct|sict|secretar[ií]a de (infraestructura, )?comunicaciones y transportes)$', 'SICT')]


def empresa(n):
    n = re.sub(r'\s+', ' ', n).strip()
    for r, v in _EMPRESAS:
        if re.match(r, n, re.I):
            return v
    return n


def poblacion(t):
    m = re.sub(r'[ ,.]', '', t.get('population', ''))
    return int(m) if m.isdigit() and len(m) < 10 else None


def construir(tr: Trabajo) -> dict:
    """Descarga el extracto si falta y arma la base. Se escribe en un archivo aparte y se cambia al final."""
    try:
        import osmium                                                 # solo hace falta al crear la base
        from osmium.filter import TagFilter
    except ImportError:
        raise RuntimeError(i18n('Este sistema no dejó cargar la librería osmium, que solo hace falta para crear la base de infraestructura. En Windows suele ser el Control inteligente de aplicaciones. Lo demás funciona igual.')) from None
    if not PBF.exists():
        with sesion().get(URL_PBF, stream=True, timeout=120) as r:
            r.raise_for_status()
            total = int(r.headers.get('content-length', 0))
            tr.etapa(i18n('Descargando OpenStreetMap de México'), total // 1048576)
            tmp = PBF.with_suffix('.parcial')
            with open(tmp, 'wb') as f:
                for b in r.iter_content(1 << 20):
                    f.write(b)
                    tr.avanza(1, len(b))
            if total and tmp.stat().st_size != total:
                raise RuntimeError(i18n('La descarga quedó incompleta. Vuelve a intentarlo.'))
            tmp.replace(PBF)
    tr.etapa(i18n('Leyendo el mapa de México y clasificando la infraestructura'))
    nueva = BASE.with_suffix('.nueva')
    nueva.unlink(missing_ok=True)
    db = sqlite3.connect(nueva)
    db.executescript('''PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-200000;
        CREATE TABLE objeto(id INTEGER PRIMARY KEY, osm TEXT, cat TEXT, tipo TEXT, nombre TEXT, operador TEXT, sustancia TEXT, detalle TEXT, fecha TEXT, calidad TEXT, poblacion INTEGER, largo_m REAL, area_m2 REAL, geom BLOB, busca TEXT);
        CREATE VIRTUAL TABLE caja USING rtree(id, x0, x1, y0, y1);
        CREATE TABLE meta(clave TEXT PRIMARY KEY, valor TEXT);''')
    wf = osmium.geom.WKBFactory()
    lote, cajas, n, vistos, fallas = [], [], 0, 0, 0
    pares = TagFilter(*FILTRO)
    limite_reciente = str(int(time.strftime('%Y')) - 5) + time.strftime('-%m-%d')

    def vaciar():
        db.executemany('INSERT INTO objeto VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', lote)
        db.executemany('INSERT INTO caja VALUES(?,?,?,?,?)', cajas)
        lote.clear()
        cajas.clear()
    fp = osmium.FileProcessor(str(PBF)).with_locations('flex_mem').with_areas(pares).with_filter(pares)
    for o in fp:
        vistos += 1
        if vistos % 20000 == 0:
            tr.texto = i18n('Clasificando infraestructura: {0} elementos', f'{n:,}')
            tr.revisar()
        t = {k.k: k.v for k in o.tags}
        c = clasificar(t)
        if not c:
            continue
        try:
            if o.is_node():
                g, ident = wf.create_point(o), f'n{o.id}'
            elif o.is_way():
                if o.is_closed() and not _es_linea(t):
                    continue                                          # llega también como superficie
                g, ident = wf.create_linestring(o), f'w{o.id}'
            elif o.is_area():
                if _es_linea(t) and o.from_way():
                    continue
                g, ident = wf.create_multipolygon(o), f"{'w' if o.from_way() else 'r'}{o.orig_id()}"
            else:
                continue
            geo = wkb.loads(g, hex=True)
        except Exception:
            fallas += 1                                               # geometría rota o cortada en la frontera del extracto
            continue
        if geo.geom_type == 'MultiPolygon' and len(geo.geoms) == 1:
            geo = geo.geoms[0]
        largo = GEOD.geometry_length(geo) if geo.geom_type == 'LineString' else None
        sup = abs(GEOD.geometry_area_perimeter(geo)[0]) if 'Polygon' in geo.geom_type else None
        n += 1
        fecha = o.timestamp.strftime('%Y-%m-%d') if o.timestamp else ''
        nombre, oper = t.get('name', ''), empresa(t.get('operator') or t.get('owner') or t.get('brand') or '')
        calidad = 'CBA'[(1 if nombre or oper else 0) + (1 if fecha >= limite_reciente else 0)]
        x0, y0, x1, y1 = geo.bounds
        det = json.dumps({k: t[k] for k in _DETALLE if k in t}, ensure_ascii=False)
        lote.append((n, ident, c[0], c[1], nombre, oper, c[2], det, fecha, calidad, poblacion(t), largo, sup, shapely.to_wkb(shapely.set_precision(geo, 1e-7, mode='pointwise')), plano(f'{nombre} {oper} {c[1]} {c[2]} {det}')))
        cajas.append((n, x0, x1, y0, y1))
        if len(lote) >= 20000:
            vaciar()
    vaciar()
    tr.etapa(i18n('Creando índices'))
    indices(db)
    with osmium.io.Reader(str(PBF)) as r:
        corte = r.header().get('osmosis_replication_timestamp', '')[:10]
    db.executemany('INSERT INTO meta VALUES(?,?)', [('corte', corte), ('creada', time.strftime('%Y-%m-%d %H:%M')), ('total', str(n)), ('fallas', str(fallas)), ('catalogo', json.dumps(_contar(db), ensure_ascii=False))])
    db.commit()
    db.close()
    os.replace(nueva, BASE)
    catalogo.cache_clear()
    _nombres.cache_clear()
    return {'total': n, 'corte': corte, 'fallas': fallas}


def indices(db):
    db.executescript('''DROP TABLE IF EXISTS lugar; DROP TABLE IF EXISTS letras; CREATE VIRTUAL TABLE letras USING fts5(busca, tokenize='trigram', content=''); CREATE TABLE lugar(id INTEGER PRIMARY KEY, p TEXT, prioridad INTEGER, poblacion INTEGER);
        CREATE INDEX IF NOT EXISTS i_cat ON objeto(cat, tipo);''')
    db.create_function('plano', 1, plano, deterministic=True)
    db.execute(f'''INSERT INTO lugar SELECT id, plano(nombre), cat='localidades', coalesce(poblacion,0) FROM objeto WHERE nombre<>'' AND cat IN ({','.join('?' * len(_BUSCABLES))})''', _BUSCABLES)
    db.execute('INSERT INTO letras(rowid, busca) SELECT id, busca FROM objeto')
    db.execute('ANALYZE')


def _contar(db):
    r = {}
    for cat, tipo, n, km in db.execute('SELECT cat, tipo, count(*), coalesce(sum(largo_m),0)/1000 FROM objeto GROUP BY cat, tipo ORDER BY count(*) DESC'):
        r.setdefault(cat, []).append([tipo, n, round(km)])
    return r


def conectar():
    if not BASE.exists():
        raise RuntimeError(i18n('La base de infraestructura todavía no se ha creado. Ábrela en «Infraestructura» y pulsa «Crear base».'))
    db = sqlite3.connect(f'file:{BASE.as_posix()}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.create_function('plano', 1, plano, deterministic=True)
    return db


_ACENTOS = str.maketrans('áéíóúüàèìòùâêîôûÁÉÍÓÚÜ', 'aeiouuaeiouaeiouaeiouu')


def plano(s):
    return (s or '').translate(_ACENTOS).lower()


@lru_cache(1)
def catalogo() -> dict:
    if not BASE.exists():
        return {'lista': False, 'categorias': []}
    db = conectar()
    m = dict(db.execute('SELECT clave, valor FROM meta').fetchall())
    cat = json.loads(m['catalogo'])
    sust = [list(x) for x in db.execute("SELECT sustancia, count(*) FROM objeto WHERE sustancia<>'' GROUP BY 1 ORDER BY 2 DESC")]
    oper = [list(x) for x in db.execute("SELECT operador, count(*) c FROM objeto WHERE operador<>'' AND cat NOT IN ('gobierno','salud','educacion') GROUP BY 1 ORDER BY c DESC LIMIT 400")]
    db.close()
    return {'lista': True, 'corte': m['corte'], 'creada': m['creada'], 'total': int(m['total']), 'sustancias': sust, 'operadores': oper,
            'categorias': [{'clave': k, 'nombre': n, 'color': c, 'tipos': cat.get(k, []), 'total': sum(t[1] for t in cat.get(k, []))} for k, (n, c) in CATEGORIAS.items() if cat.get(k)]}


def _contiene(x):
    """Busca un trozo de texto en cualquier parte. Con tres letras o más usa el índice."""
    if len(x) >= 3:
        return 'o.id IN (SELECT rowid FROM letras WHERE letras MATCH ?)', '"' + x.replace('"', '""') + '"'
    return 'instr(o.busca, ?)>0', x


@lru_cache(1)
def _nombres():
    return sorted({t[0] for c in catalogo()['categorias'] for t in c['tipos']})


def _donde(f: dict, caja=None):
    q, v = [], []
    if caja:
        q.append('c.x1>=? AND c.x0<=? AND c.y1>=? AND c.y0<=?')
        v += [caja[0], caja[2], caja[1], caja[3]]
    sel = f.get('tipos')                                               # {categoria: [tipos] o [] para todos}
    if sel is not None:
        p = []
        for cat, tipos in sel.items():
            if tipos:
                p.append(f"(o.cat=? AND o.tipo IN ({','.join('?' * len(tipos))}))")
                v += [cat, *tipos]
            else:
                p.append('o.cat=?')
                v.append(cat)
        q.append('(' + (' OR '.join(p) or '0') + ')')
    for campo, clave in (('sustancia', 'sustancias'), ('calidad', 'calidades')):
        if f.get(clave):
            q.append(f"o.{campo} IN ({','.join('?' * len(f[clave]))})")
            v += f[clave]
    for campo, clave in (('operador', 'operador'), ('nombre', 'nombre')):
        if (f.get(clave) or '').strip():
            x = plano(empresa(f[clave].strip()) if campo == 'operador' else f[clave].strip())
            cond, val = _contiene(x)
            q.append(f'{cond} AND instr(plano(o.{campo}), ?)>0')
            v += [val, x]
    if len(plano(f.get('texto') or '').strip()) >= 3:                  # con menos letras coincide casi todo
        x = plano(f['texto'].strip())
        cond, val = _contiene(x)
        ts = [n for n in _nombres() if x in plano(i18n(n))]             # la base está en español: también se busca por el nombre traducido
        q.append(f"({cond}{' OR o.tipo IN (' + ','.join('?' * len(ts)) + ')' if ts else ''})")
        v += [val, *ts]
    if f.get('desde'):
        q.append('o.fecha>=?')
        v.append(f['desde'])
    if f.get('hasta'):
        q.append("o.fecha<=? AND o.fecha<>''")
        v.append(f['hasta'])
    for campo, clave, k in (('largo_m', 'largo_min_km', 1000), ('area_m2', 'area_min_ha', 10000), ('poblacion', 'poblacion_min', 1)):
        if f.get(clave) not in (None, ''):
            q.append(f'(o.{campo} IS NULL OR o.{campo}>=?)' if campo != 'poblacion' else 'o.poblacion>=?')
            v.append(float(f[clave]) * k)
    if f.get('con_nombre'):
        q.append("o.nombre<>''")
    if f.get('con_operador'):
        q.append("o.operador<>''")
    if f.get('geometria'):
        q.append({'punto': 'o.largo_m IS NULL AND o.area_m2 IS NULL', 'linea': 'o.largo_m IS NOT NULL', 'superficie': 'o.area_m2 IS NOT NULL'}[f['geometria']])
    return ' AND '.join(q) or '1', v


CAMPOS = 'o.id, o.osm, o.cat, o.tipo, o.nombre, o.operador, o.sustancia, o.detalle, o.fecha, o.calidad, o.poblacion, o.largo_m, o.area_m2, o.geom'


def ver_mapa(f: dict, caja, tolerancia: float, tope=12000) -> dict:
    """GeoJSON para pintar en el mapa. Si hay más de «tope» se muestran primero los más grandes y se avisa."""
    db = conectar()
    d, v = _donde(f, caja)
    filas = db.execute(f'SELECT {CAMPOS} FROM caja c JOIN objeto o ON o.id=c.id WHERE {d} LIMIT ?', [*v, tope + 1]).fetchall()
    recorte = len(filas) > tope
    if recorte:
        filas = db.execute(f'SELECT {CAMPOS} FROM caja c JOIN objeto o ON o.id=c.id WHERE {d} ORDER BY coalesce(o.area_m2/1000, o.largo_m, o.poblacion, 0) DESC LIMIT ?', [*v, tope]).fetchall()
    db.close()
    if not filas:
        return {'type': 'FeatureCollection', 'features': [], 'recorte': False}
    geos = shapely.from_wkb([r['geom'] for r in filas])
    if tolerancia > 0:
        geos = shapely.simplify(geos, tolerancia, preserve_topology=False)
    fs = []
    for r, g in zip(filas, geos):
        if g is None or g.is_empty:
            g = wkb.loads(r['geom']).representative_point()
        fs.append({'type': 'Feature', 'id': r['id'], 'geometry': mapping(shapely.set_precision(g, 1e-6, mode='pointwise')), 'properties': {'id': r['id'], 'c': r['cat'], 't': r['tipo'], 'n': r['nombre'], 'col': CATEGORIAS[r['cat']][1]}})
    return {'type': 'FeatureCollection', 'features': fs, 'recorte': recorte}


def ficha(ident: int) -> dict:
    db = conectar()
    r = db.execute(f'SELECT {CAMPOS} FROM objeto o WHERE o.id=?', [ident]).fetchone()
    db.close()
    if not r:
        raise ValueError(i18n('Ese elemento ya no está en la base.'))
    g = wkb.loads(r['geom'])
    p = g.representative_point()
    letra = {'n': 'node', 'w': 'way', 'r': 'relation'}[r['osm'][0]]
    return {**{k: r[k] for k in ('id', 'cat', 'tipo', 'nombre', 'operador', 'sustancia', 'fecha', 'calidad', 'poblacion', 'largo_m', 'area_m2')}, 'categoria': i18n(CATEGORIAS[r['cat']][0]), 'detalle': json.loads(r['detalle']),
            'lat': p.y, 'lon': p.x, 'geometria': mapping(g), 'enlace': f"https://www.openstreetmap.org/{letra}/{r['osm'][1:]}"}


def en_area(geom, f: dict, distancias_m=(), tope=200000) -> list[dict]:
    """Todo lo que cumple los filtros dentro del área y en cada anillo. Largo y superficie se recortan a la zona; la distancia es al borde del área."""
    lejos = max([0, *distancias_m])
    c = geom.envelope.centroid
    ida, _ = proyeccion_local(c.y, c.x)
    m = transform(ida, geom)
    caja = perimetro(geom, lejos).bounds if lejos else geom.bounds
    db = conectar()
    d, v = _donde(f, caja)
    filas = db.execute(f'SELECT {CAMPOS} FROM caja c JOIN objeto o ON o.id=c.id WHERE {d} LIMIT ?', [*v, tope + 1]).fetchall()
    db.close()
    if len(filas) > tope:
        raise RuntimeError(i18n('Hay más de {0} elementos en la zona. Usa filtros o un área menor.', f'{tope:,}'))
    if not filas:
        return []
    shapely.prepare(m)
    pre = m
    crudas = shapely.from_wkb([r['geom'] for r in filas])
    locales = shapely.transform(crudas, lambda p: __import__('numpy').column_stack(ida(p[:, 0], p[:, 1])))
    locales = shapely.make_valid(locales)
    dist = shapely.distance(pre, locales)
    limites = [0, *sorted(distancias_m)]
    r2 = []
    for r, g, geo, x in zip(filas, locales, crudas, dist):
        if x > lejos or (x == 0 and not pre.intersects(g)):
            continue
        dentro = x == 0
        rec = pre.intersection(g) if dentro and (r['largo_m'] or r['area_m2']) else None
        p = geo.representative_point()
        r2.append({**{k: r[k] for k in ('id', 'osm', 'cat', 'tipo', 'nombre', 'operador', 'sustancia', 'fecha', 'calidad', 'poblacion', 'largo_m', 'area_m2')}, 'detalle': json.loads(r['detalle']), 'lat': round(p.y, 6), 'lon': round(p.x, 6),
                   'distancia_m': round(float(x), 1), 'anillo': 0 if dentro else next(i for i, q in enumerate(limites) if x <= q),
                   'largo_dentro_m': round(rec.length, 1) if rec is not None and r['largo_m'] else None, 'area_dentro_m2': round(rec.area, 1) if rec is not None and r['area_m2'] else None, 'geom': geo})
    return sorted(r2, key=lambda q: (q['distancia_m'], q['cat'], q['tipo']))


COLUMNAS = ['osm', 'categoria', 'tipo', 'nombre', 'operador', 'sustancia', 'calidad', 'fecha', 'lat', 'lon', 'distancia_m', 'largo_m', 'largo_dentro_m', 'area_m2', 'area_dentro_m2', 'poblacion', 'detalle']


def a_csv(ruta, filas):
    with open(ruta, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow([i18n(k) for k in COLUMNAS])
        for r in filas:
            x = {**r, 'tipo': tipo(r['cat'], r['tipo']), 'sustancia': i18n(r['sustancia'] or ''), 'categoria': i18n(CATEGORIAS[r['cat']][0]), 'detalle': '; '.join(f'{k}={v}' for k, v in r['detalle'].items())}
            # una celda que empieza con = + - @ se ejecutaría como fórmula al abrirla en Excel
            w.writerow([("'" + q if isinstance(q := x.get(k), str) and q[:1] in '=+-@' and not re.fullmatch(r'[+-]?[\d.]+', q) else q) for k in COLUMNAS])


def a_geojson(ruta, filas):
    fs = [{'type': 'Feature', 'geometry': mapping(r['geom']), 'properties': {**{k: r.get(k) for k in COLUMNAS if k not in ('categoria', 'detalle')}, 'tipo': tipo(r['cat'], r['tipo']), 'sustancia': i18n(r['sustancia'] or ''), 'categoria': i18n(CATEGORIAS[r['cat']][0]), **r['detalle']}} for r in filas]
    ruta.write_text(json.dumps({'type': 'FeatureCollection', 'features': fs}, ensure_ascii=False), encoding='utf-8')


def lugares(q: str, n=12) -> list[dict]:
    """Buscador sin conexión: localidades y rasgos con nombre, primero los que empiezan igual y los más poblados."""
    p = plano(q.strip())
    if len(p) < 2 or not BASE.exists():
        return []
    db = conectar()
    r = db.execute('''SELECT o.id, o.nombre, o.tipo, o.poblacion, c.x0, c.x1, c.y0, c.y1 FROM (SELECT id, p=:q igual, prioridad, poblacion, instr(p, :q) donde, length(p) largo FROM lugar WHERE instr(p, :q)>0
                      ORDER BY igual DESC, prioridad DESC, poblacion DESC, donde, largo LIMIT :n) l JOIN objeto o ON o.id=l.id JOIN caja c ON c.id=l.id ORDER BY l.igual DESC, l.prioridad DESC, l.poblacion DESC, l.donde, l.largo''', {'q': p, 'n': n}).fetchall()
    db.close()
    return [{'id': x['id'], 'nombre': x['nombre'], 'tipo': x['tipo'], 'poblacion': x['poblacion'], 'lat': (x['y0'] + x['y1']) / 2, 'lon': (x['x0'] + x['x1']) / 2} for x in r]
