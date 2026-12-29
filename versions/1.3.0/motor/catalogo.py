"""Qué mapas hay y con qué finura se pueden pedir. Solo datos y aritmética: lo usa el portero, que no carga librerías pesadas."""
from __future__ import annotations
from .idioma import i18n
import math
from datetime import date


def _hex(s):
    return [tuple(int(x[i:i + 2], 16) for i in (0, 2, 4)) for x in s.split()]


# viridis, magma e inferno: perceptualmente uniformes. BrBG y RdYlBu: ColorBrewer, legibles con daltonismo.
PALETAS = {
    'terreno': [(26, 70, 52), (86, 128, 72), (190, 174, 112), (142, 101, 74), (236, 233, 225)],
    'viridis': _hex('440154 482878 3e4989 31688e 26828e 1f9e89 35b779 6ece58 b5de2b fde725'),
    'magma': _hex('000004 180f3d 440f76 721f81 9e2f7f cd4071 f1605d fd9668 feca8d fcfdbf'),
    'inferno': _hex('000004 1b0c41 4a0c6b 781c6d a52c60 cf4446 ed6925 fb9b06 f7d13d fcffa4'),
    'vegetacion': _hex('543005 8c510a bf812d dfc27d f6e8c3 f5f5f5 c7eae5 80cdc1 35978f 01665e 003c30'),
    'calor': _hex('313695 4575b4 74add1 abd9e9 e0f3f8 ffffbf fee090 fdae61 f46d43 d73027 a50026'),
    'azules': _hex('f7fbff deebf7 c6dbef 9ecae1 6baed6 4292c6 2171b5 08519c 08306b'),
    'tierras': _hex('ffffe5 fff7bc fee391 fec44f fe9929 ec7014 cc4c02 993404 662506'),
    'grises': [(60, 66, 60), (245, 243, 238)],
    'grises_oscuros': [(20, 24, 21), (232, 232, 226)],
    'ciclica': _hex('0d1137 3b6ea5 e9e7e0 c2703d 0d1137'),
}
COLORES = ['#3e7d5a', '#c2703d', '#3b6ea5', '#a3518f', '#b08d2e', '#4d8f91', '#8a4b3a', '#5c6bb0']

NOTA_IND = 'Señala anomalías espectrales que hay que verificar en campo; no mide concentración de mineral.'
# índices: (nombre, código, bandas, paleta, sin vegetación, nativa, explicación). La fórmula vive en productos.py
INDICES = {
    'ndvi': ('Vegetación (NDVI)', 'NDVI', ('nir', 'red'), 'vegetacion', False, 10, 'NDVI = (B08 − B04) / (B08 + B04). Más alto es vegetación más densa y vigorosa.'),
    'ndwi': ('Agua superficial (NDWI)', 'NDWI', ('green', 'nir'), 'azules', False, 10, 'NDWI = (B03 − B08) / (B03 + B08). Los valores positivos suelen ser agua.'),
    'ndmi': ('Humedad de la vegetación (NDMI)', 'NDMI', ('nir08', 'swir16'), 'vegetacion', False, 20, 'NDMI = (B8A − B11) / (B8A + B11). Agua contenida en la vegetación y en el suelo superficial.'),
    'ndbi': ('Superficie construida (NDBI)', 'NDBI', ('swir16', 'nir08'), 'magma', False, 20, 'NDBI = (B11 − B8A) / (B11 + B8A). Alto en zonas construidas y también en suelo seco.'),
    'bsi': ('Suelo desnudo (BSI)', 'SUELO_DESNUDO', ('swir16', 'red', 'nir', 'blue'), 'tierras', False, 20, 'BSI = ((B11 + B04) − (B08 + B02)) / suma. Alto donde el suelo o la roca están expuestos.'),
    'oxidos': ('Óxidos de hierro (indicador)', 'OXIDOS', ('red', 'blue'), 'magma', True, 10, 'Cociente B04 / B02. ' + NOTA_IND),
    'ferrico': ('Hierro férrico (indicador)', 'FERRICO', ('red', 'green'), 'magma', True, 10, 'Cociente B04 / B03, sensible a hematita y goethita. ' + NOTA_IND),
    'ferrosos': ('Minerales ferrosos (indicador)', 'FERROSOS', ('swir16', 'nir08'), 'viridis', True, 20, 'Cociente B11 / B8A. ' + NOTA_IND),
    'arcillas': ('Arcillas e hidroxilos (indicador)', 'ARCILLAS', ('swir16', 'swir22'), 'magma', True, 20, 'Cociente B11 / B12: absorción de Al-OH y Mg-OH, propia de arcillas, micas y alteración hidrotermal. ' + NOTA_IND),
    'gossan': ('Sombrero de hierro (indicador)', 'GOSSAN', ('swir16', 'red'), 'inferno', True, 20, 'Cociente B11 / B04, usado para buscar gossan sobre sulfuros oxidados. ' + NOTA_IND),
}
COLOR_S2 = {
    'natural': ('Color natural (Sentinel-2)', 'COLOR_S2', ('red', 'green', 'blue'), 'Bandas B04, B03 y B02.', 10),
    'falso': ('Infrarrojo color', 'INFRARROJO', ('nir', 'red', 'green'), 'Bandas B08, B04 y B03. La vegetación sana se ve roja; el suelo, pardo; el agua, oscura.', 10),
    'swir': ('Onda corta', 'ONDA_CORTA', ('swir22', 'nir08', 'red'), 'Bandas B12, B8A y B04. Separa suelo desnudo, vegetación y zonas quemadas, y atraviesa bruma.', 20),
    'geocolor': ('Compuesto geológico', 'GEOLOGICO', ('swir22', 'swir16', 'blue'), 'Bandas B12, B11 y B02. Resalta diferencias de roca y suelo expuesto.', 20),
}
BANDAS_20 = {'nir08', 'swir16', 'swir22'}
SUELO = {
    'arcilla_s': ('Arcilla del suelo', 'SUELO_ARCILLA', 'clay_0-5cm_mean', 10, '%', 'tierras', 1), 'arena_s': ('Arena del suelo', 'SUELO_ARENA', 'sand_0-5cm_mean', 10, '%', 'tierras', 1),
    'ph_s': ('pH del suelo', 'SUELO_PH', 'phh2o_0-5cm_mean', 10, '', 'viridis', 1), 'carbono_s': ('Carbono orgánico del suelo', 'SUELO_CARBONO', 'soc_0-5cm_mean', 10, 'g/kg', 'viridis', 1),
    'retencion_s': ('Retención de agua del suelo', 'SUELO_RETENCION', 'wv0033_0-5cm_mean', 10, '% vol.', 'azules', 1),
    'densidad_s': ('Densidad del suelo', 'SUELO_DENSIDAD', 'bdod_0-5cm_mean', 100, 'g/cm³', 'tierras', 2), 'cic_s': ('Capacidad de intercambio catiónico', 'SUELO_CIC', 'cec_0-5cm_mean', 10, 'cmol/kg', 'viridis', 1),
}
PROFUNDIDADES = ('0-5', '5-15', '15-30', '30-60', '60-100', '100-200')
COBERTURA = {10: ('Árboles', (0, 100, 0)), 20: ('Matorral', (255, 187, 34)), 30: ('Pastizal', (255, 255, 76)), 40: ('Cultivos', (240, 150, 255)), 50: ('Construido', (250, 0, 0)), 60: ('Suelo desnudo', (180, 180, 180)),
             70: ('Nieve y hielo', (240, 240, 240)), 80: ('Agua', (0, 100, 200)), 90: ('Humedal', (0, 150, 160)), 95: ('Manglar', (0, 207, 117)), 100: ('Musgo y líquenes', (250, 230, 160))}


def _c(clave, nombre, codigo, grupo, mision, nativa, desc, fuentes):
    return dict(clave=clave, nombre=nombre, codigo=codigo, grupo=grupo, mision=mision, nativa=nativa, desc=desc, fuentes=fuentes)


_BAL = ['power', 'soilgrids', 'worldcover', 'cop30']
CATALOGO = [
    _c('mosaico', 'Mosaico satelital', 'MOSAICO', 'Imagen', 'esri', .3, 'Color natural de alta resolución', ['esri']),
    *[_c(k, v[0], v[1], 'Imagen', 's2', v[4], d, ['sentinel']) for (k, v), d in zip(COLOR_S2.items(), ('Como lo vería el ojo, muy reciente', 'Vegetación sana en rojo', 'Suelo, vegetación y quemas', 'Contraste entre rocas y suelos'))],
    _c('sombra', 'Relieve sombreado', 'RELIEVE', 'Relieve', 'dem', 30, 'Color por altura con sombreado', ['cop30']),
    _c('pendiente', 'Pendiente', 'PENDIENTE', 'Relieve', 'dem', 30, 'Qué tan inclinado está', ['cop30']),
    _c('orientacion', 'Orientación de laderas', 'ORIENTACION', 'Relieve', 'dem', 30, 'Hacia dónde mira cada ladera', ['cop30']),
    _c('curvas', 'Curvas de nivel', 'CURVAS', 'Relieve', 'dem', 30, 'Con cotas y equidistancia a elegir', ['cop30']),
    _c('rugosidad', 'Rugosidad del terreno', 'RUGOSIDAD', 'Relieve', 'dem', 30, 'Qué tan quebrado es', ['cop30']),
    _c('lineas', 'Lineamientos', 'LINEAMIENTOS', 'Relieve', 'dem', 30, 'Candidatos a falla, contacto o veta, con roseta', ['cop30']),
    _c('perfil', 'Perfil topográfico', 'PERFIL', 'Relieve', 'dem', 30, 'A lo largo de una franja', ['cop30']),
    _c('volumen', 'Volumen', 'VOLUMEN', 'Relieve', 'dem', 30, 'Sobre y bajo el plano del contorno', ['cop30']),
    _c('stl', 'Modelo 3D', 'MODELO3D', 'Relieve', 'dem', 30, 'Archivo STL para imprimir', ['cop30']),
    _c('drenaje', 'Cauces y cuencas', 'DRENAJE', 'Agua', 'dem', 30, 'Por dónde baja el agua cuando llueve', ['cop30']),
    _c('twi', 'Humedad topográfica', 'HUMEDAD_TOPOGRAFICA', 'Agua', 'dem', 30, 'Dónde tiende a juntarse el agua (TWI)', ['cop30']),
    _c('ndmi', INDICES['ndmi'][0], 'NDMI', 'Agua', 's2', 20, 'Agua en vegetación y suelo superficial', ['sentinel']),
    _c('ndwi', INDICES['ndwi'][0], 'NDWI', 'Agua', 's2', 10, 'Ríos, presas y charcos visibles', ['sentinel']),
    _c('agua_hist', 'Agua superficial histórica', 'AGUA_HISTORICA', 'Agua', 'landsat', 30, 'Qué tan seguido hubo agua, 1984 a 2021', ['jrc']),
    _c('inundacion', 'Frecuencia de inundación', 'INUNDACION', 'Agua', 's2', 10, 'Radar: qué tan seguido hay agua abierta, aun con nubes', ['sentinel1']),
    _c('humedad_radar', 'Humedad relativa por radar', 'HUMEDAD_RADAR', 'Agua', 's2', 10, 'De lo más seco a lo más húmedo visto en cada lugar', ['sentinel1']),
    _c('recarga', 'Agua que se va por el subsuelo', 'BALANCE_SUBSUELO', 'Agua', 'dem', 30, 'Balance diario: salida subterránea al año', _BAL),
    _c('escurre', 'Agua que escurre', 'BALANCE_ESCURRE', 'Agua', 'dem', 30, 'Balance diario: lo que corre hacia los cauces', _BAL),
    _c('encharca', 'Días encharcados al año', 'BALANCE_ENCHARCA', 'Agua', 'dem', 30, 'Balance diario: suelo casi saturado', _BAL),
    _c('lluvia', 'Lluvia media anual', 'LLUVIA_ANUAL', 'Clima', 'landsat', 1000, 'Climatología 1981 a 2010', ['chelsa']),
    _c('temp_media', 'Temperatura media anual', 'TEMPERATURA_ANUAL', 'Clima', 'landsat', 1000, 'Climatología 1981 a 2010', ['chelsa']),
    _c('lluvia_periodo', 'Lluvia del periodo', 'LLUVIA_PERIODO', 'Clima', 'landsat', 50000, 'Suma entre las fechas elegidas', ['power']),
    _c('humedad_suelo', 'Humedad del suelo', 'HUMEDAD_SUELO', 'Clima', 'landsat', 50000, 'Media de 0 a 5 cm en las fechas elegidas', ['power']),
    _c('temp', 'Temperatura de superficie', 'TEMPERATURA', 'Clima', 'landsat', 100, 'Medida por Landsat 8 y 9', ['landsat']),
    _c('cobertura', 'Cobertura del terreno', 'COBERTURA', 'Vegetación y uso', 'wc', 10, 'Bosque, cultivo, ciudad, agua', ['worldcover']),
    *[_c(k, INDICES[k][0], INDICES[k][1], 'Vegetación y uso', 's2', INDICES[k][5], INDICES[k][6].split('. ')[-1], ['sentinel']) for k in ('ndvi', 'ndbi', 'bsi')],
    *[_c(k, INDICES[k][0], INDICES[k][1], 'Minerales de superficie', 's2', INDICES[k][5], 'Indicador, no concentración', ['sentinel']) for k in ('oxidos', 'ferrico', 'ferrosos', 'arcillas', 'gossan')],
    _c('infra', 'Mapa de infraestructura', 'INFRAESTRUCTURA', 'Infraestructura', 'dem', 30, 'Con los filtros activos en Infraestructura', ['osm', 'cop30']),
    _c('ductos', 'Ductos con su margen de error', 'DUCTOS', 'Infraestructura', 'dem', 30, 'Planos propios, capa oficial y OpenStreetMap', ['osm', 'semarnat', 'propios', 'cop30']),
    *[_c(k, v[0], v[1], 'Suelo', 'landsat', 250, 'Modelo de 250 m, a la profundidad elegida', ['soilgrids']) for k, v in SUELO.items()],
    _c('apt_cultivo', 'Aptitud para cultivos', 'APTITUD_CULTIVO', 'Aptitud y riesgo', 'dem', 30, 'Suelo, clima, pendiente y encharcamiento', [*_BAL, 'chelsa']),
    _c('apt_ganado', 'Aptitud para ganado', 'APTITUD_GANADO', 'Aptitud y riesgo', 'dem', 30, 'Pastoreo: agua, calor, pendiente y suelo', [*_BAL, 'chelsa']),
    _c('cimentar', 'Dificultad para cimentar', 'CIMENTAR', 'Aptitud y riesgo', 'dem', 30, 'Suelo blando, arcilla, agua, ladera y altura', _BAL),
    _c('contamina', 'Exposición a contaminación', 'CONTAMINACION', 'Aptitud y riesgo', 'dem', 30, 'Cercanía a ductos, industria, residuos y minas', ['osm', 'semarnat', 'soilgrids', 'cop30']),
    _c('cambio', 'Cambio entre fechas', 'CAMBIO', 'Cambio y riesgo', 's2', 10, 'Vegetación, agua y construcción: qué se ganó y qué se perdió', ['sentinel']),
    _c('quemadas', 'Áreas quemadas', 'QUEMADAS', 'Cambio y riesgo', 's2', 20, 'Severidad de un incendio, antes y después', ['sentinel']),
    _c('deslave', 'Susceptibilidad a deslizamientos', 'DESLIZAMIENTOS', 'Cambio y riesgo', 'dem', 30, 'Pendiente, lluvia, suelo, agua y cobertura', ['cop30', 'soilgrids', 'worldcover', 'chelsa']),
    _c('erosion', 'Pérdida de suelo (RUSLE)', 'EROSION', 'Cambio y riesgo', 'dem', 30, 'Toneladas por hectárea al año que arranca la lluvia', ['cop30', 'soilgrids', 'worldcover', 'chelsa']),
    _c('solar', 'Potencial solar', 'SOLAR', 'Planeación', 'dem', 30, 'Energía al año por ladera, con la sombra de los cerros', ['cop30', 'power']),
    _c('visual', 'Cuenca visual', 'CUENCA_VISUAL', 'Planeación', 'dem', 30, 'Qué se alcanza a ver desde un punto', ['cop30']),
    _c('ruta', 'Ruta más fácil', 'RUTA', 'Planeación', 'dem', 30, 'El trazo de menor esfuerzo entre dos puntos', ['cop30', 'worldcover']),
    _c('presas', 'Sitios para presas', 'PRESAS', 'Planeación', 'dem', 30, 'Dónde un bordo guarda más agua', ['cop30', 'chelsa']),
]
POR_CLAVE = {c['clave']: c for c in CATALOGO}
CLASES = ('recarga', 'escurre', 'encharca', 'apt_cultivo', 'apt_ganado', 'cimentar', 'contamina', 'deslave', 'erosion', 'solar')
CULTIVOS = ['Maíz', 'Sorgo', 'Frijol', 'Arroz', 'Caña de azúcar', 'Palma de coco', 'Palma de aceite', 'Cítricos', 'Mango', 'Papaya', 'Cacao', 'Sandía y melón']
# Relieves de OpenTopography: (nombre, metros). El detalle vive en opentopo.py, que carga librerías pesadas
RELIEVES_OT = {'NASADEM': ('NASADEM', 30), 'SRTMGL1': ('SRTM GL1', 30), 'AW3D30': ('ALOS World 3D', 30), 'GEDTM30': ('GEDTM30', 30), 'ANADEM': ('ANADEM', 30), 'EU_DTM': ('EU-DTM', 30), 'USGS10m': ('USGS 3DEP', 10)}
# Los que necesitan toda la zona en memoria a la vez
PESADOS = ('lineas', 'infra', 'ductos', 'drenaje', 'twi', 'stl', 'volumen', 'curvas', 'perfil', 'visual', 'ruta', 'presas')
# bytes por celda que ocupan mientras se calculan, medidos: sirven para avisar antes de empezar
_BYTES = {'drenaje': 95, 'twi': 95, 'presas': 130, 'lineas': 60, 'ruta': 60, 'stl': 60}
# Se calculan a un píxel razonable para su método y el resultado se afina después: a 1 m la ventana del radar o el margen de nubes perderían sentido
CALCULO = {**{k: 30 for k in CLASES}, 'inundacion': 10, 'humedad_radar': 10, 'temp': 30}
MAX_GLOBAL = 60e6                                                     # celdas para los cálculos que necesitan toda la zona en memoria
MAX_STL = 4e6
MAX_CLASES = 4e6
MAX_AFINADO = 400e6                                                   # más píxeles interpolados que esto solo pesan
MAX_TESELAS = 150000
_M0 = 2 * math.pi * 6378137.0


def metros_grado(lat):
    f, e2 = math.radians(lat), 0.0066943799901413165
    k = math.sqrt(1 - e2 * math.sin(f) ** 2)
    return math.pi / 180 * 6378137.0 / k * math.cos(f), math.pi / 180 * 6378137.0 * (1 - e2) / k ** 3


def metros(m):
    return f'{m / 1000:.4g} km' if m >= 1000 else f'{m:.3g} m' if m < 100 else f'{m:.0f} m'


def _arriba(p):
    """Redondea hacia arriba a tres cifras: el mínimo que se muestra siempre se puede usar."""
    d = 10 ** (math.floor(math.log10(p)) - 2)
    return float(f'{math.ceil(p / d - 1e-9) * d:.6g}')


def _redondo(p):
    d = 10 ** math.floor(math.log10(p))
    return next(x * d for x in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if x * d >= p * .9999)


def nativa(k, o):
    rel = str((o or {}).get('relieve') or '')
    return {'inegi5': 5, 'ot:USGS10m': 10}[rel] if rel in ('inegi5', 'ot:USGS10m') and POR_CLAVE[k]['mision'] == 'dem' and k not in CLASES else POR_CLAVE[k]['nativa']


def caja_zona(area, o):
    """Caja de la zona con su margen. Usa las medidas guardadas del área."""
    c = area['medidas']['caja'] if area.get('medidas') else None
    if c is None:
        pts = []

        def junta(q):
            if isinstance(q[0], (int, float)):
                pts.append(q)
            else:
                for x in q:
                    junta(x)
        junta(area['geometria']['coordinates'])
        c = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
    m = float((o or {}).get('margen_m') or 0)
    if m < 0:
        raise ValueError(i18n('El margen no puede ser negativo.'))
    mx, my = metros_grado((c[1] + c[3]) / 2)
    return [c[0] - m / mx, c[1] - m / my, c[2] + m / mx, c[3] + m / my]


def teselas(caja, z):
    n = 2 ** z

    def y(lat):
        return (1 - math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / math.pi) / 2 * n
    return (int((caja[2] + 180) / 360 * n) - int((caja[0] + 180) / 360 * n) + 1) * (int(y(caja[1])) - int(y(caja[3])) + 1)


def limite(k, caja, ancho, alto, o, libre_mb=None):
    """(píxel más fino que se puede pedir, por qué). Es exactamente lo que pone el botón de máximo detalle."""
    sup, nat = ancho * alto * 1.01, nativa(k, o)                       # 1 % de holgura por redondeos de la rejilla
    lat = (caja[1] + caja[3]) / 2
    topes = [(.05, i18n('el programa no baja de 5 cm'))]
    if k in PESADOS:
        n = MAX_STL if k == 'stl' else MAX_GLOBAL
        topes.append((math.sqrt(sup / n), i18n('este cálculo admite {0} millones de celdas', f'{n / 1e6:.0f}')))
    if libre_mb:
        topes.append((math.sqrt(sup * 9 * .55 * 2 / (libre_mb * .45 * 1e6)), i18n('el espacio libre en disco')))
    topes.append((math.sqrt(sup / 4e10), i18n('el tamaño máximo de una imagen')))
    if k == 'mosaico':
        z = 19
        while z > 1 and teselas(caja, z) > MAX_TESELAS:
            z -= 1
        if z < 19:
            topes.append((_M0 / 256 * math.cos(math.radians(lat)) / 2 ** z * 1.001, i18n('Esri permite hasta {0} teselas', f'{MAX_TESELAS:,}')))
    duro = max(topes)
    if duro[0] >= nat:
        return _arriba(duro[0]), duro[1]
    veces = 3 if k == 'mosaico' else 30
    fino = max((1.0, i18n('para un dato de este tamaño ya no cambia la imagen')), (math.sqrt(sup / 25e6), i18n('25 millones de píxeles bastan para un dato tan grueso'))) if nat >= 250 else max((nat / veces, i18n('más fino que 1/{0} del dato ya no cambia la imagen', veces)), (math.sqrt(sup / MAX_AFINADO), i18n('{0} millones de píxeles es lo más que conviene interpolar', f'{MAX_AFINADO / 1e6:.0f}')))
    fino = min(fino, (nat, i18n('es el detalle real del dato')))
    r = max(duro, fino)
    return _arriba(r[0]), r[1]


def _p_auto(k, ancho, alto, o):
    n = nativa(k, o)
    tope = 36e6 if k == 'mosaico' else 2e6 if k in CLASES else 6e6 if k in ('drenaje', 'twi', 'lineas', 'infra', 'ductos', 'visual') else 3e6 if k in ('ruta', 'presas') else 1.5e6 if k == 'stl' else 100e6
    p = max(n, math.sqrt(ancho * alto / tope))
    if n >= 250:                                                      # datos muy gruesos: se afina la rejilla para que la lámina no salga en bloques enormes
        p = max(min(n, max(ancho, alto) / 800), 10)
    return n if p == n else _redondo(p)


def fechas(o):
    """Revisa el periodo antes de pedirle nada a un servidor."""
    d = []
    for k, n in (('desde', i18n('Desde')), ('hasta', i18n('Hasta'))):
        v = o.get(k)
        try:
            d.append(date.fromisoformat(v) if v else None)
        except (TypeError, ValueError):
            raise ValueError(i18n('La fecha «{0}» no es válida.', n)) from None
    if all(d) and d[0] > d[1]:
        raise ValueError(i18n('La fecha «Desde» es posterior a «Hasta». Cámbialas de lugar.'))
    if d[0] and d[0] > date.today():
        raise ValueError(i18n('La fecha «Desde» todavía no llega: no hay imágenes del futuro.'))
    try:
        n = o.get('nubes')
        mal = n not in (None, '') and not 0 <= float(n) <= 100
    except (TypeError, ValueError):
        mal = True
    if mal:
        raise ValueError(i18n('Las nubes por escena van de 0 a 100 %.'))


def _coordenada(v):
    try:
        return len(v) == 2 and all(math.isfinite(float(x)) for x in v)
    except (TypeError, ValueError):
        return False


def falta(k, area, o):
    """Lo que un mapa necesita y esta corrida no tiene. Se dice antes de empezar, no a media noche."""
    franja = area.get('tipo') == 'corredor'
    if k == 'perfil' and not franja:
        return i18n('Necesita un área de tipo «franja»: dibuja la línea y dale un ancho.')
    if k == 'quemadas' and not o.get('fecha_fuego'):
        return i18n('Falta la fecha del incendio, en las opciones de cálculo.')
    if k == 'visual' and not _coordenada(o.get('mirador')):
        return i18n('Falta el punto de observación, en las opciones de cálculo.')
    if k == 'ruta' and not franja and not (_coordenada(o.get('ruta_a')) and _coordenada(o.get('ruta_b'))):
        return i18n('Faltan el inicio y el final de la ruta, en las opciones de cálculo. También sirve un área de tipo «franja».')
    usa = ['mirador'] if k == 'visual' else ['ruta_a', 'ruta_b'] if k == 'ruta' and o.get('ruta_a') else []
    c = caja_zona(area, o)
    if any(not (c[1] <= float(o[q][0]) <= c[3] and c[0] <= float(o[q][1]) <= c[2]) for q in usa):
        return i18n('El punto que elegiste queda fuera del área.')
    return ''


def plan(area, claves, o, libre_mb=None, ram_mb=None) -> list[dict]:
    """Tamaño, peso y límites de cada mapa. Nunca rechaza una finura: la sube a la mínima posible y lo dice."""
    o = o or {}
    fechas(o)
    caja = caja_zona(area, o)
    mx, my = metros_grado((caja[1] + caja[3]) / 2)
    ancho, alto = (caja[2] - caja[0]) * mx, (caja[3] - caja[1]) * my
    r = []
    for k in claves:
        c, nat = POR_CLAVE[k], nativa(k, o)
        pide = (o.get('res') or {}).get(k) or o.get('res_todas') or o.get('modo')
        modo, pide = (pide, None) if pide in ('auto', 'dato', 'min') else ('auto', pide)      # «min» y «dato» se resuelven aquí: valen para cualquier zona
        try:
            pide = float(pide) if pide else None
        except (TypeError, ValueError):
            raise ValueError(i18n('{0}: escribe un número de metros por píxel.', i18n(c['nombre']))) from None
        if pide is not None and not (0 < pide <= 1e5):
            raise ValueError(i18n('El tamaño de píxel tiene que ser mayor que cero y de hasta 100 km.'))
        minimo, porque = limite(k, caja, ancho, alto, o, libre_mb)
        p = max(pide or (minimo if modo == 'min' else nat if modo == 'dato' else _p_auto(k, ancho, alto, o)), minimo)
        p = min(p, max(max(ancho, alto) / 16, minimo))
        w, h = max(16, round(ancho / p)), max(16, round(alto / p))
        px = w * h
        avisos, no = [], falta(k, area, o)
        if no:
            avisos.append(no)
        memoria = px * _BYTES.get(k, 30) / 1e6 * (1.7 if k in ('drenaje', 'twi', 'presas', 'solar') else 1) if k in PESADOS or k in CLASES else 0
        if ram_mb and memoria > ram_mb * .8:
            avisos.append(i18n('Va a usar cerca de {0} GB de memoria y hay {1} GB libres: puede ir muy lento o fallar. Cierra otros programas o usa un píxel mayor.', f'{memoria / 1000:.1f}', f'{ram_mb / 1000:.1f}'))
        if pide and pide < minimo * .9999:
            avisos.append(i18n('Pediste {0}; aquí lo más fino es {1}: {2}.', metros(pide), metros(minimo), porque))
        if p < nat * .8:
            avisos.append(i18n('El dato mide cada {0}: ', metros(nat)) + (i18n('se muestran sus píxeles originales.') if o.get('finura') == 'pixel' else i18n('a {0} se afina con interpolación, sin inventar mediciones.', metros(p))))
        mb = px * {'esri': .35, 's2': 1.5 * (len(INDICES[k][2]) if k in INDICES else 3), 'dem': 2.6 if p >= 30 else 2.6 * (p / 30) ** 2, 'landsat': 1.0, 'wc': .08}[c['mision']] / 1e6
        if c['nativa'] >= 250 or k == 'agua_hist':
            mb = 2
        elif k in ('cambio', 'quemadas'):                              # dos periodos con varias tomas cada uno
            mb *= 4
        if c['nativa'] < 250 and c['mision'] not in ('dem',) and k != 'agua_hist' and p < c['nativa']:
            mb *= (p / c['nativa']) ** 2
        if k == 'mosaico':
            z = max(1, math.ceil(math.log2(_M0 / 256 * math.cos(math.radians((caja[1] + caja[3]) / 2)) / p) - .05))
            n = teselas(caja, min(z, 19))
            mb = n * .012
            if n > 20000:
                avisos.append(i18n('Son {0} teselas de Esri. Para zonas así conviene Sentinel-2 (10 m): Esri limita la descarga masiva.', f'{n:,}'))
        r.append({'clave': k, 'nombre': i18n(c['nombre']), 'mision': c['mision'], 'p': p, 'modo': modo if not pide else 'numero', 'pedido': pide, 'p_min': minimo, 'porque': porque, 'p_dato': max(nat, minimo), 'nativa': nat, 'w': w, 'h': h,
                  'descarga_mb': round(mb, 1), 'disco_mb': round(px * (9 if c['mision'] != 'esri' else 6) * .55 / 1e6, 1), 'avisos': avisos, 'bloquea': bool(no), 'memoria_mb': round(memoria)})
    return r


# ---------------------------------------------------------------- idioma
def _pon(d, k, i):
    d[k] = tuple(i18n(x) if j in i else x for j, x in enumerate(d[k]))


def traducir():
    """Deja las tablas en el idioma elegido. Lo llama el taller al abrir: es un proceso nuevo, así que se hace una sola vez."""
    for c in CATALOGO:
        c.update(visible(c))
    for tabla, i in ((INDICES, (0, 1, 6)), (COLOR_S2, (0, 1, 3)), (SUELO, (0, 1, 4)), (COBERTURA, (0,))):
        for k in tabla:
            _pon(tabla, k, i)


def visible(c: dict) -> dict:
    """Una entrada del catálogo como la ve el usuario."""
    return {**c, **{k: i18n(c[k]) for k in ('nombre', 'codigo', 'grupo', 'desc')}}
