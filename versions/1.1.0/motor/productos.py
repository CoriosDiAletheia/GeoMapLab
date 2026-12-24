"""Catálogo de productos y su generación: gráfico limpio, lámina técnica gemela y datos georreferenciados."""
from __future__ import annotations
import csv
import json
import warnings
import math
import re
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import contourpy
import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window
from shapely.geometry import mapping, shape

from .idioma import i18n, tipo
from . import areas as A, opentopo
from . import fuentes as F
from . import rejilla as RJ
from . import inegi
from . import relieve as R
from .extra import CATALOGO as CATALOGO_EXTRA
from .extra import Extra
from .dibujo import PALETAS, angulo_de, colorear, rotulo, trazar
from .lamina import componer, metros, miles, sellar
from .nucleo import Trabajo, carpeta_resultados, escribir_json
from .rejilla import BLOQUE, Rejilla, metros_por_grado

warnings.filterwarnings('ignore', category=rasterio.errors.NotGeoreferencedWarning)   # el perfil es una gráfica, no un mapa
NOTA_IND = i18n('Señala anomalías espectrales que hay que verificar en campo; no mide concentración de mineral.')
# índices: (nombre, código, bandas, función, paleta, sin vegetación, nativa, explicación)
_nd = lambda a, b: (a - b) / (a + b)
INDICES = {
    'ndvi': (i18n('Vegetación (NDVI)'), 'NDVI', ('nir', 'red'), lambda b: _nd(b['nir'], b['red']), 'vegetacion', False, 10, i18n('NDVI = (B08 − B04) / (B08 + B04). Más alto es vegetación más densa y vigorosa.')),
    'ndwi': (i18n('Agua superficial (NDWI)'), 'NDWI', ('green', 'nir'), lambda b: _nd(b['green'], b['nir']), 'azules', False, 10, i18n('NDWI = (B03 − B08) / (B03 + B08). Los valores positivos suelen ser agua.')),
    'ndmi': (i18n('Humedad de la vegetación (NDMI)'), 'NDMI', ('nir08', 'swir16'), lambda b: _nd(b['nir08'], b['swir16']), 'vegetacion', False, 20, i18n('NDMI = (B8A − B11) / (B8A + B11). Agua contenida en la vegetación y en el suelo superficial.')),
    'ndbi': (i18n('Superficie construida (NDBI)'), 'NDBI', ('swir16', 'nir08'), lambda b: _nd(b['swir16'], b['nir08']), 'magma', False, 20, i18n('NDBI = (B11 − B8A) / (B11 + B8A). Alto en zonas construidas y también en suelo seco.')),
    'bsi': (i18n('Suelo desnudo (BSI)'), i18n('SUELO_DESNUDO'), ('swir16', 'red', 'nir', 'blue'), lambda b: _nd(b['swir16'] + b['red'], b['nir'] + b['blue']), 'tierras', False, 20, i18n('BSI = ((B11 + B04) − (B08 + B02)) / suma. Alto donde el suelo o la roca están expuestos.')),
    'oxidos': (i18n('Óxidos de hierro (indicador)'), i18n('OXIDOS'), ('red', 'blue'), lambda b: b['red'] / b['blue'], 'magma', True, 10, i18n('Cociente B04 / B02. ') + NOTA_IND),
    'ferrico': (i18n('Hierro férrico (indicador)'), i18n('FERRICO'), ('red', 'green'), lambda b: b['red'] / b['green'], 'magma', True, 10, i18n('Cociente B04 / B03, sensible a hematita y goethita. ') + NOTA_IND),
    'ferrosos': (i18n('Minerales ferrosos (indicador)'), i18n('FERROSOS'), ('swir16', 'nir08'), lambda b: b['swir16'] / b['nir08'], 'viridis', True, 20, i18n('Cociente B11 / B8A. ') + NOTA_IND),
    'arcillas': (i18n('Arcillas e hidroxilos (indicador)'), i18n('ARCILLAS'), ('swir16', 'swir22'), lambda b: b['swir16'] / b['swir22'], 'magma', True, 20, i18n('Cociente B11 / B12: absorción de Al-OH y Mg-OH, propia de arcillas, micas y alteración hidrotermal. ') + NOTA_IND),
    'gossan': (i18n('Sombrero de hierro (indicador)'), 'GOSSAN', ('swir16', 'red'), lambda b: b['swir16'] / b['red'], 'inferno', True, 20, i18n('Cociente B11 / B04, usado para buscar gossan sobre sulfuros oxidados. ') + NOTA_IND),
}
COLOR_S2 = {
    'natural': (i18n('Color natural (Sentinel-2)'), 'COLOR_S2', ('red', 'green', 'blue'), i18n('Bandas B04, B03 y B02.'), 10),
    'falso': (i18n('Infrarrojo color'), i18n('INFRARROJO'), ('nir', 'red', 'green'), i18n('Bandas B08, B04 y B03. La vegetación sana se ve roja; el suelo, pardo; el agua, oscura.'), 10),
    'swir': (i18n('Onda corta'), i18n('ONDA_CORTA'), ('swir22', 'nir08', 'red'), i18n('Bandas B12, B8A y B04. Separa suelo desnudo, vegetación y zonas quemadas, y atraviesa bruma.'), 20),
    'geocolor': (i18n('Compuesto geológico'), i18n('GEOLOGICO'), ('swir22', 'swir16', 'blue'), i18n('Bandas B12, B11 y B02. Resalta diferencias de roca y suelo expuesto.'), 20),
}
SUELO = {
    'arcilla_s': (i18n('Arcilla del suelo'), i18n('SUELO_ARCILLA'), 'clay_0-5cm_mean', 10, '%', 'tierras', 1), 'arena_s': (i18n('Arena del suelo'), i18n('SUELO_ARENA'), 'sand_0-5cm_mean', 10, '%', 'tierras', 1),
    'ph_s': (i18n('pH del suelo'), i18n('SUELO_PH'), 'phh2o_0-5cm_mean', 10, '', 'viridis', 1), 'carbono_s': (i18n('Carbono orgánico del suelo'), i18n('SUELO_CARBONO'), 'soc_0-5cm_mean', 10, 'g/kg', 'viridis', 1),
    'retencion_s': (i18n('Retención de agua del suelo'), i18n('SUELO_RETENCION'), 'wv0033_0-5cm_mean', 10, i18n('% vol.'), 'azules', 1),
    'densidad_s': (i18n('Densidad del suelo'), i18n('SUELO_DENSIDAD'), 'bdod_0-5cm_mean', 100, 'g/cm³', 'tierras', 2), 'cic_s': (i18n('Capacidad de intercambio catiónico'), i18n('SUELO_CIC'), 'cec_0-5cm_mean', 10, 'cmol/kg', 'viridis', 1),
}
PROFUNDIDADES = ('0-5', '5-15', '15-30', '30-60', '60-100', '100-200')
COBERTURA = {10: (i18n('Árboles'), (0, 100, 0)), 20: (i18n('Matorral'), (255, 187, 34)), 30: (i18n('Pastizal'), (255, 255, 76)), 40: (i18n('Cultivos'), (240, 150, 255)), 50: (i18n('Construido'), (250, 0, 0)), 60: (i18n('Suelo desnudo'), (180, 180, 180)),
             70: (i18n('Nieve y hielo'), (240, 240, 240)), 80: (i18n('Agua'), (0, 100, 200)), 90: (i18n('Humedal'), (0, 150, 160)), 95: (i18n('Manglar'), (0, 207, 117)), 100: (i18n('Musgo y líquenes'), (250, 230, 160))}

_c = lambda clave, nombre, codigo, grupo, mision, nativa, desc, fuentes: dict(clave=clave, nombre=nombre, codigo=codigo, grupo=grupo, mision=mision, nativa=nativa, desc=desc, fuentes=fuentes)
CATALOGO = [
    _c('mosaico', i18n('Mosaico satelital'), i18n('MOSAICO'), i18n('Imagen'), 'esri', .3, i18n('Color natural de alta resolución'), ['esri']),
    *[_c(k, v[0], v[1], i18n('Imagen'), 's2', v[4], d, ['sentinel']) for (k, v), d in zip(COLOR_S2.items(), (i18n('Como lo vería el ojo, muy reciente'), i18n('Vegetación sana en rojo'), i18n('Suelo, vegetación y quemas'), i18n('Contraste entre rocas y suelos')))],
    _c('sombra', i18n('Relieve sombreado'), i18n('RELIEVE'), i18n('Relieve'), 'dem', 30, i18n('Color por altura con sombreado'), ['cop30']),
    _c('pendiente', i18n('Pendiente'), i18n('PENDIENTE'), i18n('Relieve'), 'dem', 30, i18n('Qué tan inclinado está'), ['cop30']),
    _c('orientacion', i18n('Orientación de laderas'), i18n('ORIENTACION'), i18n('Relieve'), 'dem', 30, i18n('Hacia dónde mira cada ladera'), ['cop30']),
    _c('curvas', i18n('Curvas de nivel'), i18n('CURVAS'), i18n('Relieve'), 'dem', 30, i18n('Con cotas y equidistancia a elegir'), ['cop30']),
    _c('rugosidad', i18n('Rugosidad del terreno'), i18n('RUGOSIDAD'), i18n('Relieve'), 'dem', 30, i18n('Qué tan quebrado es'), ['cop30']),
    _c('lineas', i18n('Lineamientos'), i18n('LINEAMIENTOS'), i18n('Relieve'), 'dem', 30, i18n('Candidatos a falla, contacto o veta, con roseta'), ['cop30']),
    _c('perfil', i18n('Perfil topográfico'), i18n('PERFIL'), i18n('Relieve'), 'dem', 30, i18n('A lo largo de una franja'), ['cop30']),
    _c('volumen', i18n('Volumen'), i18n('VOLUMEN'), i18n('Relieve'), 'dem', 30, i18n('Sobre y bajo el plano del contorno'), ['cop30']),
    _c('stl', i18n('Modelo 3D'), i18n('MODELO3D'), i18n('Relieve'), 'dem', 30, i18n('Archivo STL para imprimir'), ['cop30']),
    _c('drenaje', i18n('Cauces y cuencas'), i18n('DRENAJE'), i18n('Agua'), 'dem', 30, i18n('Por dónde baja el agua cuando llueve'), ['cop30']),
    _c('twi', i18n('Humedad topográfica'), i18n('HUMEDAD_TOPOGRAFICA'), i18n('Agua'), 'dem', 30, i18n('Dónde tiende a juntarse el agua (TWI)'), ['cop30']),
    _c('ndmi', INDICES['ndmi'][0], 'NDMI', i18n('Agua'), 's2', 20, i18n('Agua en vegetación y suelo superficial'), ['sentinel']),
    _c('ndwi', INDICES['ndwi'][0], 'NDWI', i18n('Agua'), 's2', 10, i18n('Ríos, presas y charcos visibles'), ['sentinel']),
    _c('agua_hist', i18n('Agua superficial histórica'), i18n('AGUA_HISTORICA'), i18n('Agua'), 'landsat', 30, i18n('Qué tan seguido hubo agua, 1984 a 2021'), ['jrc']),
    _c('lluvia', i18n('Lluvia media anual'), i18n('LLUVIA_ANUAL'), i18n('Clima'), 'landsat', 1000, i18n('Climatología 1981 a 2010'), ['chelsa']),
    _c('temp_media', i18n('Temperatura media anual'), i18n('TEMPERATURA_ANUAL'), i18n('Clima'), 'landsat', 1000, i18n('Climatología 1981 a 2010'), ['chelsa']),
    _c('lluvia_periodo', i18n('Lluvia del periodo'), i18n('LLUVIA_PERIODO'), i18n('Clima'), 'landsat', 50000, i18n('Suma entre las fechas elegidas'), ['power']),
    _c('humedad_suelo', i18n('Humedad del suelo'), i18n('HUMEDAD_SUELO'), i18n('Clima'), 'landsat', 50000, i18n('Media de 0 a 5 cm en las fechas elegidas'), ['power']),
    _c('temp', i18n('Temperatura de superficie'), i18n('TEMPERATURA'), i18n('Clima'), 'landsat', 100, i18n('Medida por Landsat 8 y 9'), ['landsat']),
    _c('cobertura', i18n('Cobertura del terreno'), i18n('COBERTURA'), i18n('Vegetación y uso'), 'wc', 10, i18n('Bosque, cultivo, ciudad, agua'), ['worldcover']),
    *[_c(k, INDICES[k][0], INDICES[k][1], i18n('Vegetación y uso'), 's2', INDICES[k][6], INDICES[k][7].split('. ')[-1], ['sentinel']) for k in ('ndvi', 'ndbi', 'bsi')],
    *[_c(k, INDICES[k][0], INDICES[k][1], i18n('Minerales de superficie'), 's2', INDICES[k][6], i18n('Indicador, no concentración'), ['sentinel']) for k in ('oxidos', 'ferrico', 'ferrosos', 'arcillas', 'gossan')],
    _c('infra', i18n('Mapa de infraestructura'), i18n('INFRAESTRUCTURA'), i18n('Infraestructura'), 'dem', 30, i18n('Con los filtros activos en Infraestructura'), ['osm', 'cop30']),
    *[_c(k, v[0], v[1], i18n('Suelo'), 'landsat', 250, i18n('Modelo de 250 m, a la profundidad elegida'), ['soilgrids']) for k, v in SUELO.items()],
]
CATALOGO += CATALOGO_EXTRA
_orden = list(dict.fromkeys(c['grupo'] for c in CATALOGO))
CATALOGO.sort(key=lambda c: _orden.index(c['grupo']))
POR_CLAVE = {c['clave']: c for c in CATALOGO}
PESADOS = ('lineas', 'infra', 'drenaje', 'twi', 'stl', 'volumen', 'curvas', 'perfil', *(c['clave'] for c in CATALOGO_EXTRA if c['mision'] == 'dem'))
CLASES = ('recarga', 'escurre', 'encharca', 'apt_cultivo', 'apt_ganado', 'cimentar', 'contamina')
MAX_GLOBAL = 60e6                                                     # celdas para los cálculos que necesitan toda la zona en memoria
MAX_DIBUJO = 120e6
_ESPACIO = threading.Lock()


# ================================================================ planeación
def zona(area: dict, o: dict):
    g = shape(area['geometria'])
    m = float(o.get('margen_m') or 0)
    if m < 0:
        raise ValueError(i18n('El margen no puede ser negativo.'))
    return g, (A.perimetro(g, m, 'rectangulo').bounds if m else g.bounds)


def _p_auto(c, ancho, alto):
    tope = 36e6 if c['clave'] == 'mosaico' else 2e6 if c['clave'] in CLASES else 6e6 if c['clave'] in ('drenaje', 'twi', 'lineas', 'infra', 'ductos') else 1.5e6 if c['clave'] == 'stl' else 100e6
    p = max(c['nativa'], math.sqrt(ancho * alto / tope))
    if c['nativa'] >= 250:                                            # datos muy gruesos: se afina la rejilla para que la lámina no salga en bloques enormes
        p = max(min(c['nativa'], max(ancho, alto) / 800), 10)
    return p


def _redondo(p):
    d = 10 ** math.floor(math.log10(p))
    return next(x * d for x in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if x * d >= p * .9999)


def plan(area, claves, o) -> list[dict]:
    g, caja = zona(area, o)
    mx, my = metros_por_grado((caja[1] + caja[3]) / 2)
    ancho, alto = (caja[2] - caja[0]) * mx, (caja[3] - caja[1]) * my
    r = []
    for k in claves:
        c = POR_CLAVE[k]
        if o.get('relieve') == 'inegi5' and c['mision'] == 'dem' and k not in CLASES:
            c = {**c, 'nativa': 5}
        p = (o.get('res') or {}).get(k) or o.get('res_todas')
        auto = not p
        p = float(p) if p else (c['nativa'] if c['nativa'] == _p_auto(c, ancho, alto) else _redondo(_p_auto(c, ancho, alto)))
        if not (0.05 <= p <= 1e5):
            raise ValueError(i18n('El tamaño de píxel va de 0.05 m a 100 km.'))
        w, h = max(16, round(ancho / p)), max(16, round(alto / p))
        px = w * h
        avisos = []
        if p < c['nativa'] * .999 and c['nativa'] < 250:
            avisos.append(i18n('El dato mide cada {0}: a {1} no hay más detalle, solo se interpola.', metros(c['nativa']), metros(p)))
        elif c['nativa'] >= 250:
            avisos.append(i18n('El dato original es de {0}; la imagen se interpola para verse continua.', metros(c['nativa'])))
        if k in PESADOS:
            if px > MAX_GLOBAL:
                avisos.append(i18n('Este cálculo admite hasta {0} millones de celdas. Usa un píxel de {1} o más.', miles(MAX_GLOBAL / 1e6), metros(_redondo(math.sqrt(ancho * alto / MAX_GLOBAL)))))
        mb = px * {'esri': .35, 's2': 1.5 * (len(INDICES[k][2]) if k in INDICES else 3), 'dem': 2.6 if p >= 30 else 2.6 * (p / 30) ** 2, 'landsat': 1.0, 'wc': .08}[c['mision']] / 1e6
        if c['nativa'] >= 250 or k == 'agua_hist':
            mb = 2
        elif c['mision'] != 'dem' and p < c['nativa']:
            mb *= (p / c['nativa']) ** 2
        teselas = 0
        if k == 'mosaico':
            z = max(1, math.ceil(math.log2(F._M0 / 256 * math.cos(math.radians((caja[1] + caja[3]) / 2)) / p) - .05))
            rj = Rejilla(*caja, p)
            teselas = F.teselas_de(rj, min(z, 19))
            mb = teselas * .012
            if teselas > 20000:
                avisos.append(i18n('Son {0} teselas de Esri. Para zonas así conviene Sentinel-2 (10 m): Esri limita la descarga masiva.', miles(teselas)))
        r.append({'clave': k, 'nombre': c['nombre'], 'mision': c['mision'], 'p': p, 'auto': auto, 'w': w, 'h': h, 'descarga_mb': round(mb, 1), 'disco_mb': round(px * (9 if c['mision'] != 'esri' else 6) * .55 / 1e6, 1), 'avisos': avisos,
                  'bloquea': (px > (4e6 if k in CLASES else MAX_GLOBAL) and k in PESADOS) or teselas > 150000 or px > 4e10})
    return r


# ================================================================ utilería de bloques
def por_bloques(tr: Trabajo, rej: Rejilla, ruta: Path, bandas: int, dtype: str, nodata, fn, hilos=6):
    """Calcula y escribe bloque por bloque. La memoria no crece con el tamaño de la zona."""
    lista = list(rej.bloques())
    tr.etapa(tr.texto, len(lista))
    with rasterio.open(ruta, 'w', **rej.perfil(bandas, dtype, nodata)) as dst, ThreadPoolExecutor(hilos) as ex:
        it, vivos = iter(lista), {}
        try:
            while True:
                while len(vivos) < hilos + 2 and (v := next(it, None)) is not None:
                    vivos[ex.submit(fn, v)] = v
                if not vivos:
                    break
                for f in wait(vivos, return_when=FIRST_COMPLETED)[0]:
                    v = vivos.pop(f)
                    a = f.result()
                    dst.write(a if a.ndim == 3 else a[None], window=v)
                    tr.avanza()
        except BaseException:
            for f in vivos:
                f.cancel()
            raise


def muestra(ruta, bandas=None, lado=1600):
    """Lectura reducida para estadística de color."""
    with rasterio.open(ruta) as d:
        k = max(1, math.ceil(max(d.width, d.height) / lado))
        a = d.read(bandas, out_shape=((d.count if bandas is None else len(bandas)), math.ceil(d.height / k), math.ceil(d.width / k)), masked=True, resampling=Resampling.nearest)
        return a.astype('f4').filled(np.nan)


def rango_de(a, bajo=2, alto=98):
    v = a[np.isfinite(a)]
    if not v.size:
        raise RuntimeError(i18n('No quedaron píxeles útiles: todo está cubierto por nubes, vegetación o sin dato. Prueba otras fechas.'))
    lo, hi = np.percentile(v, [bajo, alto])
    return [float(lo), float(hi if hi > lo else lo + max(abs(lo), 1) * 1e-3)]


class Salida:
    """Lo que un producto entrega para armar sus archivos."""
    def __init__(self, titulo=None, texto='', leyenda=(), fecha='', extra=(), sin_leyenda=None):
        self.titulo, self.texto, self.leyenda, self.fecha, self.extra, self.sin_leyenda = titulo, texto, list(leyenda), fecha, list(extra), sin_leyenda
        self.stats: dict = {}


class Generador(Extra):
    def __init__(self, tr: Trabajo, area: dict, claves: list[str], o: dict):
        self.tr, self.area, self.o = tr, area, o
        self.planes = plan(area, claves, o)
        malos = [p for p in self.planes if p['bloquea']]
        if malos:
            raise ValueError(f"{malos[0]['nombre']}: {malos[0]['avisos'][-1] if malos[0]['avisos'] else i18n('la imagen es demasiado grande.')}")
        self.geom, self.caja = zona(area, o)
        self.dir = carpeta_resultados() / A.nombre_carpeta(area['nombre'])
        self.d1, self.d2, self.d3 = (self.dir / n for n in ('1_graphics', '2_sheets', '3_data'))
        self.tmp = self.dir / '.temporal'
        self.dems: dict = {}
        self.bandas: dict = {}
        self.recortar = bool(o.get('recortar'))
        self.rect = self.geom.equals_exact(self.geom.envelope, 1e-7) or abs(self.geom.area / self.geom.envelope.area - 1) < 1e-4
        self.hoy = time.strftime('%Y-%m-%d')

    # ------------------------------------------------------------ flujo general
    def correr(self) -> dict:
        for d in (self.d1, self.d2, self.d3, self.tmp):
            d.mkdir(parents=True, exist_ok=True)
        libre = shutil.disk_usage(self.dir).free / 1e6
        pide = sum(p['disco_mb'] for p in self.planes) * 2
        if pide > libre * .9:
            raise RuntimeError(i18n('Hacen falta unos {0} GB libres y quedan {1} GB.', miles(pide / 1000), miles(libre / 1000)))
        self.tr.lote = [[p['nombre'], 'espera'] for p in self.planes]
        hechos, fallos = [], []
        RJ.revisar = self.tr.revisar
        try:
            for i, p in enumerate(self.planes):
                self.tr.revisar()
                self.tr.mision, self.tr.satelite = p['clave'], ''
                self.tr.lote[i][1] = 'activa'
                try:
                    hechos.append(self.uno(p))
                    self.tr.lote[i][1] = 'lista'
                except (RuntimeError, ValueError, OSError) as e:      # un producto que falla no tira a los demás
                    self.tr.lote[i][1] = 'falla'
                    fallos.append([p['nombre'], str(e)])
                    if len(self.planes) == 1:
                        raise
        finally:
            RJ.revisar = RJ._nada
            shutil.rmtree(self.tmp, ignore_errors=True)
        return {'area': self.area['id'], 'carpeta': str(self.dir), 'hechos': hechos, 'fallos': fallos}

    def rejilla(self, p):
        return Rejilla(*self.caja, p)

    def uno(self, p):
        k, c = p['clave'], POR_CLAVE[p['clave']]
        otro = 'inegi5' if self.o.get('relieve') == 'inegi5' else 'ot_' + opentopo.codigo(self.o.get('relieve')) if opentopo.codigo(self.o.get('relieve')) else ''
        if otro and 'cop30' in c['fuentes']:
            c = {**c, 'fuentes': [otro if x == 'cop30' else x for x in c['fuentes']]}
        rej = self.rejilla(p['p'])
        base = self.tmp / k
        base.mkdir(exist_ok=True)
        self.color, self.valores, self.anexos = base / 'color.tif', None, {}
        self.tr.etapa(i18n('{0}: preparando', c['nombre']))
        if k in INDICES:
            s = self.indice(k, rej, base)
        elif k in COLOR_S2:
            s = self.color_s2(k, rej)
        elif k in SUELO:
            s = self.suelo(k, rej, base)
        else:
            s = getattr(self, 'p_' + k)(rej, base)
        if otro and otro in c['fuentes']:
            cambia = lambda t: re.sub(i18n('(Copernicus DEM( GLO-30)?|relieve Copernicus|elevación Copernicus|Copernicus GLO-30)'), i18n('relieve INEGI de 5 m') if otro == 'inegi5' else i18n('relieve {0} de OpenTopography', opentopo.DATOS[otro[3:]][0]), t) if isinstance(t, str) else t
            s.texto = cambia(s.texto)
            s.leyenda = [{q: cambia(x) for q, x in l.items()} for l in s.leyenda]
            s.fecha = s.fecha or (i18n('edición de la hoja INEGI') if otro == 'inegi5' else '')
        return self.entregar(c, rej, s)

    def nombre(self, c, fecha):
        lat, lon = (self.caja[1] + self.caja[3]) / 2, (self.caja[0] + self.caja[2]) / 2
        r = Rejilla(*self.caja, max(1, 1e3))
        km = max(r.ancho_m, r.alto_m) / 1000
        dia = re.findall(r'\d{4}-\d\d-\d\d', fecha or '')
        base = f"GeoMapLab_{lat:.5f}_{lon:.5f}_{f'{km:.2f}'.rstrip('0').rstrip('.')}km_{c['codigo']}_{dia[-1] if dia else self.hoy}"
        n, i = base, 2
        while (self.d1 / f'{n}.png').exists() or (self.d3 / f'{n}.stl').exists():
            n, i = f'{base}_{i}', i + 1
        return n

    def entregar(self, c, rej, s: Salida):
        tr = self.tr
        nombre = self.nombre(c, s.fecha)
        titulo = s.titulo or c['nombre']
        if 'cop30' in c['fuentes'] and not s.fecha:
            s.fecha = i18n('{0} a {1}', 2011, 2015)
        reg = {'nombre': nombre, 'clave': c['clave'], 'titulo': titulo, 'texto': s.texto, 'fecha_toma': s.fecha, 'generado': time.strftime('%Y-%m-%d %H:%M'), 'stats': s.stats, 'caja': list(rej.caja), 'res': rej.res, 'px': [rej.w, rej.h],
               'fuentes': c['fuentes'], 'archivos': []}
        for ext, ruta in self.anexos.items():
            shutil.move(ruta, self.d3 / f'{nombre}{ext}')
            reg['archivos'].append(f'3_data/{nombre}{ext}')
        if self.valores and self.valores.exists():
            shutil.move(self.valores, self.d3 / f'{nombre}_values.tif')
            reg['archivos'].append(f'3_data/{nombre}_values.tif')
        if self.color.exists():
            tr.etapa(i18n('{0}: guardando el gráfico', titulo))
            limpio, vista = self.d1 / f'{nombre}.png', self.d3 / 'previews' / f'{nombre}.png'
            vista.parent.mkdir(exist_ok=True)
            geo = s.stats.pop('_sin_geo', None) is None
            with rasterio.open(self.color) as d:
                dw, dh, nb = d.width, d.height, d.count
                opaco = nb == 3 or self._opaco(d)
                if dw * dh <= 300e6:
                    a = d.read(list(range(1, 4 if opaco else nb + 1))).transpose(1, 2, 0)
                    img = Image.fromarray(a)
                    img.save(limpio, compress_level=4)
                else:
                    img = None
            if img is None:
                rasterio.shutil.copy(self.color, limpio, driver='PNG', ZLEVEL='4')
                limpio.with_suffix('.png.aux.xml').unlink(missing_ok=True)
                with rasterio.open(self.color) as d:                  # para la lámina basta una lectura reducida
                    q = math.ceil(math.sqrt(dw * dh / 140e6))
                    a = d.read(out_shape=(nb, dh // q, dw // q), resampling=Resampling.average).transpose(1, 2, 0)
                    img = Image.fromarray(a)
            tr.etapa(i18n('{0}: componiendo la lámina', titulo))
            lat, lon = (rej.sur + rej.norte) / 2, (rej.oeste + rej.este) / 2
            contorno = None
            fuente_px = i18n('{0} × {1} celdas; dibujo de {2} × {3} px', miles(rej.w), miles(rej.h), miles(dw), miles(dh)) if (dw, dh) != (rej.w, rej.h) and geo else None
            if geo and not self.rect:
                contorno = [list(a.coords) for pol in (self.geom.geoms if self.geom.geom_type == 'MultiPolygon' else [self.geom]) for a in (pol.exterior, *pol.interiors)]
            hoja = componer(img, {'titulo': titulo, 'codigo': c['codigo'], 'texto': s.texto, 'leyenda': s.leyenda, 'sin_leyenda': s.sin_leyenda, 'fuentes': [F.FUENTES[f] for f in c['fuentes']], 'fecha_toma': s.fecha, 'fecha_gen': self.hoy,
                                  'caja': rej.caja if geo else None, 'res': rej.res, 'ancho_m': rej.ancho_m, 'alto_m': rej.alto_m, 'centro': (lat, lon), 'area': self.area['nombre'], 'contorno': contorno, 'archivo': f'{nombre}.png', 'extra': s.extra,
                                  'datos_px': (dw, dh), 'datos_txt': fuente_px})
            lam = self.d2 / f'{nombre}.png'
            tr.etapa(i18n('{0}: guardando la lámina', titulo))
            hoja.save(lam, compress_level=4)
            campos = {'Title': titulo, 'Description': s.texto, 'Software': 'GeoMapLab', 'Source': '; '.join(F.FUENTES[f][0] for f in c['fuentes']), 'License': '; '.join(F.FUENTES[f][1] for f in c['fuentes']), 'Area': self.area['nombre'],
                      'Latitude': f'{lat:.6f}', 'Longitude': f'{lon:.6f}', 'BBox': ','.join(f'{x:.7f}' for x in rej.caja), 'CRS': 'EPSG:4326', 'ResolutionMetersPerPixel': f'{rej.res:.4f}', 'CaptureDate': s.fecha, 'GenerationDate': self.hoy}
            for r in (limpio, lam):
                sellar(r, campos, lat, lon, f'{titulo}. {lat:.5f}, {lon:.5f}.')
            if geo:
                self._vista(vista, reg)
                shutil.move(self.color, self.d3 / f'{nombre}_color.tif')
                reg['archivos'].append(f'3_data/{nombre}_color.tif')
            else:
                img.convert('RGB').resize((1200, round(1200 * dh / dw))).save(vista)
            reg['archivos'] = [f'1_graphics/{nombre}.png', f'2_sheets/{nombre}.png', *reg['archivos']]
            reg['vista'] = f'3_data/previews/{nombre}.png'
        with _ESPACIO:
            ind = self.d3 / 'index.json'
            try:
                todo = json.loads(ind.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                todo = []
            escribir_json(ind, [reg, *todo])
            self._tabla([reg, *todo])
        return reg

    def _tabla(self, todo):
        with open(self.d3 / 'statistics.csv', 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow([i18n(q) for q in ('archivo', 'producto', 'fecha_toma', 'generado', 'medida', 'valor')])
            for r in todo:
                for k, v in r['stats'].items():
                    w.writerow([r['nombre'], r['titulo'], r['fecha_toma'], r['generado'], k, v])

    @staticmethod
    def _opaco(d):
        return all((d.read(4, window=v) == 255).all() for _, v in d.block_windows(4))

    def _vista(self, ruta, reg):
        """Versión ligera en la proyección del mapa, para encimarla en pantalla."""
        with rasterio.open(self.color) as d:
            nv = [1, 2, 3, 4] if d.count == 4 else [1, 2, 3]
            k = max(1, max(d.width, d.height) / 1800)
            with WarpedVRT(d, crs='EPSG:3857', resampling=Resampling.average if k > 1.5 else Resampling.nearest, add_alpha=d.count == 3) as v:
                q = max(1, max(v.width, v.height) / 1800)
                a = v.read([1, 2, 3, 4] if len(nv) == 4 or v.count == 4 else nv, out_shape=(4, max(1, round(v.height / q)), max(1, round(v.width / q))), resampling=Resampling.average if q > 1.2 else Resampling.nearest)
                b = rasterio.warp.transform_bounds('EPSG:3857', 'EPSG:4326', *v.bounds)
        Image.fromarray(a.transpose(1, 2, 0)).save(ruta, compress_level=6)
        reg['esquinas'] = [[b[0], b[3]], [b[2], b[3]], [b[2], b[1]], [b[0], b[1]]]

    # ------------------------------------------------------------ piezas compartidas
    def dentro(self, rej, v):
        return geometry_mask([mapping(self.geom)], (int(v.height), int(v.width)), rej.transform_de(v), invert=True)

    def pintar_valores(self, rej, valores: Path, paleta, rango, sombra=None, mezcla=0.0):
        """De valores a color, por bloques. sombra(v) devuelve el sombreado del bloque."""
        self.tr.etapa(self.tr.texto.split(':')[0] + i18n(': pintando'))
        cerrojo = threading.Lock()
        with rasterio.open(valores) as src:
            def fn(v):
                with cerrojo:
                    a = src.read(1, window=v, masked=True).astype('f4').filled(np.nan)
                rgb, ok = colorear(a, paleta, rango, sombra(v) if sombra else None, mezcla)
                if self.recortar:
                    ok &= self.dentro(rej, v)
                return np.concatenate([rgb, (ok * 255).astype('u1')[..., None]], -1).transpose(2, 0, 1)
            por_bloques(self.tr, rej, self.color, 4, 'uint8', None, fn)

    def estadistica(self, rej, valores: Path, unidad=''):
        """Estadística dentro del polígono, con todos los píxeles (percentiles sobre un histograma fino)."""
        n = s = s2 = 0.0
        lo, hi, tot = np.inf, -np.inf, 0
        with rasterio.open(valores) as d:
            m = muestra(valores)
            f = m[np.isfinite(m)]
            if not f.size:
                return {}
            a, b = float(f.min()), float(f.max())
            e = (b - a) * .02 or 1
            bordes = np.linspace(a - e, b + e, 4097)
            h = np.zeros(4096)
            for v in rej.bloques():
                self.tr.revisar()
                x = d.read(1, window=v, masked=True).astype('f8').filled(np.nan)
                z = self.dentro(rej, v)
                tot += int(z.sum())
                x = x[z & np.isfinite(x)]
                if x.size:
                    n += x.size
                    s += x.sum()
                    s2 += (x * x).sum()
                    lo, hi = min(lo, x.min()), max(hi, x.max())
                    h += np.histogram(np.clip(x, bordes[0], bordes[-1]), bordes)[0]
        if not n:
            return {}
        ac = np.cumsum(h) / h.sum()
        pc = lambda q: float(np.clip(np.interp(q, ac, bordes[1:]), lo, hi))
        u = f' ({unidad})' if unidad else ''
        r = lambda x: float(f'{x:.5g}')
        return {i18n('media{0}', u): r(s / n), i18n('desviación{0}', u): r(math.sqrt(max(s2 / n - (s / n) ** 2, 0))), i18n('mínimo{0}', u): r(lo), i18n('percentil 5{0}', u): r(pc(.05)), i18n('mediana{0}', u): r(pc(.5)), i18n('percentil 95{0}', u): r(pc(.95)), i18n('máximo{0}', u): r(hi),
                i18n('cobertura del dato (%)'): round(100 * n / max(tot, 1), 1)}

    def continuo(self, c_nombre, rej, base, fn, paleta, unidad, dec, texto, *, fecha='', rango=None, nota='', hilos=6, titulo=None, sombra=None, mezcla=0.0, extra=()):
        self.valores = base / 'valores.tif'
        por_bloques(self.tr, rej, self.valores, 1, 'float32', float('nan'), fn, hilos)
        return self.acabar(c_nombre, rej, paleta, unidad, dec, texto, fecha=fecha, rango=rango, nota=nota, titulo=titulo, sombra=sombra, mezcla=mezcla, extra=extra)

    def acabar(self, nombre, rej, paleta, unidad, dec, texto, *, fecha='', rango=None, nota='', titulo=None, sombra=None, mezcla=0.0, extra=()):
        k = self.tr.mision
        propio = (self.o.get('rangos') or {}).get(k)
        a = muestra(self.valores)
        auto = rango is None and not propio
        rango = [float(x) for x in propio] if propio else rango or rango_de(a)
        if not rango[1] > rango[0]:
            raise ValueError(i18n('En la escala de color el máximo tiene que ser mayor que el mínimo.'))
        paleta = (self.o.get('paletas') or {}).get(k) or paleta
        self.pintar_valores(rej, self.valores, paleta if paleta in PALETAS else 'viridis', rango, sombra, mezcla)
        s = Salida(titulo, '', [{'tipo': 'continua', 'nombre': nombre, 'unidad': unidad, 'paleta': paleta, 'rango': rango, 'decimales': dec, 'nota': ' '.join(x for x in (i18n('Escala del 2 % al 98 % de los valores de la zona.') if auto else '', nota) if x)}], fecha() if callable(fecha) else fecha, extra)
        s.stats = self.estadistica(rej, self.valores, unidad)
        media = next((f'{v:,.{dec}f}' for q, v in s.stats.items() if q.startswith(i18n('media{0}', ''))), None)
        u = '' if unidad in (i18n('índice'), i18n('cociente')) else unidad if unidad[:1] == '°' else f' {unidad}'
        s.texto = texto + (i18n(' Media dentro del área: {0}{1}.', media, u.rstrip(".")) if media else '') + i18n(' {0} por píxel.', metros(rej.res))
        return s

    # ------------------------------------------------------------ relieve
    def dem(self, rej, m=1):
        """Elevación con m celdas de margen, en disco. Se comparte entre productos de igual píxel."""
        k = (rej.w, rej.h, m)
        if k not in self.dems:
            g = Rejilla(rej.oeste - m * rej.px, rej.sur - m * rej.py, rej.este + m * rej.px, rej.norte + m * rej.py, rej.res, rej.w + 2 * m, rej.h + 2 * m)
            ruta = self.tmp / f'dem_{rej.w}_{rej.h}_{m}.tif'
            self.tr.texto = self.tr.texto.split(':')[0] + i18n(': leyendo la elevación')
            fn = opentopo.lector(self.o.get('relieve'), g, self.tr)
            por_bloques(self.tr, g, ruta, 1, 'float32', float('nan'), fn)
            if not np.isfinite(muestra(ruta)).any():
                raise RuntimeError(i18n('No hay elevación en esta zona: parece mar abierto.'))
            self.dems[k] = (ruta, g)
        return self.dems[k]

    def lector_dem(self, rej, halo=1):
        ruta, _ = self.dem(rej, 2)
        loc = threading.local()

        def leer(v):
            if not hasattr(loc, 'd'):
                loc.d = rasterio.open(ruta)
            q = Window(v.col_off + 2 - halo, v.row_off + 2 - halo, v.width + 2 * halo, v.height + 2 * halo)
            return loc.d.read(1, window=q)
        return leer

    def sombra_de(self, rej):
        z = self.lector_dem(rej)
        az, al, ex = (float(self.o.get(k) or d) for k, d in (('sol_azimut', 315), ('sol_altura', 45), ('exageracion', 1)))
        self._luz = i18n('Luz desde {0}° de azimut y {1}° de altura', f'{az:.0f}', f'{al:.0f}') + (i18n(', relieve exagerado ×{0}.', f'{ex:g}') if ex != 1 else '.')
        return lambda v: np.nan_to_num(R.sombreado(z(v), *rej.filas(v), az, al, ex), nan=1)

    def p_sombra(self, rej, base):
        z, sombra = self.lector_dem(rej, 0), self.sombra_de(rej)
        ruta, _ = self.dem(rej, 2)
        m = muestra(ruta)
        s = self.continuo(i18n('Elevación'), rej, base, z, 'terreno', 'm', 1 if np.nanmax(m) - np.nanmin(m) < 20 else 0, i18n('Color por altura con sombreado. {0}', self._luz), rango=[float(np.nanmin(m)), float(np.nanmax(m))], sombra=sombra, mezcla=.85, nota=i18n('INEGI, hojas 1:10 000: altura del terreno, sin árboles ni edificios.') if self.o.get('relieve') == 'inegi5' else i18n(opentopo.DATOS[opentopo.codigo(self.o.get('relieve'))][4]) if opentopo.codigo(self.o.get('relieve')) else i18n('Copernicus DEM GLO-30: altura de la superficie (incluye árboles y edificios) sobre el geoide EGM2008.'))
        return s

    def p_pendiente(self, rej, base):
        z = self.lector_dem(rej)
        return self.continuo(i18n('Pendiente'), rej, base, lambda v: R.pendiente_orientacion(z(v), *rej.filas(v))[0], 'magma', '°', 1, i18n('Inclinación del terreno. Oscuro es plano, claro es empinado.'), rango=[0, 55], nota=i18n('Método de Horn (1981) con distancias sobre el elipsoide.'))

    def p_orientacion(self, rej, base):
        z = self.lector_dem(rej)

        def fn(v):
            p, o = R.pendiente_orientacion(z(v), *rej.filas(v))
            o[p < 1] = np.nan
            return o
        s = self.continuo(i18n('Orientación de la ladera'), rej, base, fn, 'ciclica', i18n('° desde el norte'), 0, i18n('Hacia dónde baja cada ladera: 0 y 360 es norte, 90 este, 180 sur, 270 oeste. Lo casi plano (menos de 1°) queda sin dato.'), rango=[0, 360])
        with rasterio.open(self.valores) as d:                       # la media de ángulos no significa nada: se reporta el reparto por rumbo
            h = np.zeros(8)
            for v in rej.bloques():
                x = d.read(1, window=v)
                x = x[self.dentro(rej, v) & np.isfinite(x)]
                h += np.bincount((np.round(x / 45).astype(int) % 8), minlength=8)
        s.stats = {i18n('laderas al {0} (%)', i18n(n)): round(100 * q / max(h.sum(), 1), 1) for n, q in zip(('norte', 'noreste', 'este', 'sureste', 'sur', 'suroeste', 'oeste', 'noroeste'), h)}
        s.texto = re.sub(i18n(' Media dentro del área: [^.]*(\\.\\d+)?[^.]*\\.'), '', s.texto)
        return s

    def p_rugosidad(self, rej, base):
        z = self.lector_dem(rej)
        return self.continuo(i18n('Índice de rugosidad (TRI)'), rej, base, lambda v: R.rugosidad(z(v)), 'inferno', 'm', 1, i18n('Diferencia de altura de cada celda con sus ocho vecinas (Riley y otros, 1999). Depende del tamaño de píxel.'))

    def _dem_total(self, rej, margen=0.0):
        """Relieve completo en memoria, con un margen extra para que el agua que entra de fuera también cuente."""
        m = int(margen * max(rej.w, rej.h))
        while m and (rej.w + 2 * m) * (rej.h + 2 * m) > MAX_GLOBAL:
            m //= 2
        ruta, g = self.dem(rej, m)
        with rasterio.open(ruta) as d:
            return d.read(1), g, m

    def _lienzo(self, rej, fondo):
        """Imagen de dibujo: el fondo ampliado un número entero de veces si es chico, para que las líneas salgan finas."""
        k = max(1, min(12, math.ceil(2400 / max(rej.w, rej.h))))
        if rej.pixeles * k * k > MAX_DIBUJO:
            raise ValueError(i18n('La imagen es demasiado grande para dibujar líneas. Usa un píxel mayor.'))
        img = Image.fromarray(fondo)
        return (img.resize((rej.w * k, rej.h * k), Image.Resampling.BICUBIC) if k > 1 else img), k

    def _guardar_dibujo(self, rej, img):
        a = np.asarray(img.convert('RGB')).transpose(2, 0, 1)
        g = Rejilla(*rej.caja, rej.res, img.width, img.height)
        if self.recortar:
            m = geometry_mask([mapping(self.geom)], (g.h, g.w), g.transform, invert=True)
            a = np.concatenate([a, (m * 255).astype('u1')[None]])
        with rasterio.open(self.color, 'w', **g.perfil(len(a), 'uint8')) as d:
            d.write(a)

    def _geojson(self, ext, elementos):
        ruta = self.color.parent / ext.strip('_.').replace('.', '_')
        ruta.write_text(json.dumps({'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': g, 'properties': p} for g, p in elementos]}, ensure_ascii=False), encoding='utf-8')
        self.anexos[ext] = ruta

    def _sombra_total(self, z, g, paleta='grises'):
        s = np.nan_to_num(R.sombreado(R.con_margen(z), g.dx, g.dy), nan=1)
        return colorear(s, paleta, [0, 1])[0]

    def p_curvas(self, rej, base):
        z, g, _ = self._dem_total(rej)
        lo, hi = float(np.nanmin(z)), float(np.nanmax(z))
        eq = float(self.o.get('equidistancia') or next((i for i in (1, 2, 5, 10, 20, 50, 100, 200, 500) if (hi - lo) / i <= 40), 500))
        if eq <= 0 or (hi - lo) / eq > 2000:
            raise ValueError(i18n('La equidistancia es demasiado chica para este desnivel.'))
        img, k = self._lienzo(rej, self._sombra_total(z, g))
        self.tr.etapa(i18n('Curvas de nivel: trazando'))
        gen = contourpy.contour_generator(np.arange(rej.w), np.arange(rej.h), np.ma.masked_invalid(z), line_type='Separate')
        u = max(img.width, img.height) / 1800
        lineas, rot, geo = [], [], []
        for i in range(math.ceil(lo / eq), math.floor(hi / eq) + 1):
            self.tr.revisar()
            maestra = i % 5 == 0
            for p in gen.lines(i * eq):
                if len(p) < 3:
                    continue
                q = (p + .5) * k
                lineas.append((q, (1.5 if maestra else .7) * u, (38, 34, 26, 255 if maestra else 190)))
                geo.append(({'type': 'LineString', 'coordinates': [[round(rej.oeste + (x + .5) * rej.px, 7), round(rej.norte - (y + .5) * rej.py, 7)] for x, y in p]}, {'cota_m': i * eq, 'maestra': maestra}))
                if maestra and np.hypot(*np.diff(q, axis=0).T).sum() > 260 * u:
                    rot.append((q, f'{i * eq:g}'))
        trazar(img, sorted(lineas, key=lambda t: t[1]))
        puestos = []
        for q, t in sorted(rot, key=lambda r: -len(r[0])):
            for j in (len(q) // 2, len(q) // 4, 3 * len(q) // 4):
                x, y = q[j]
                if 40 * u < x < img.width - 40 * u and 20 * u < y < img.height - 20 * u and all(math.hypot(x - a, y - b) > 130 * u for a, b in puestos):
                    rotulo(img, t, (x, y), 15 * u, angulo_de(q, j))
                    puestos.append((x, y))
                    break
        self._guardar_dibujo(rej, img)
        self._geojson('_contours.geojson', geo)
        s = Salida(texto=i18n('Una curva cada {0} m; la más gruesa, cada {1} m, lleva su cota. Relieve de {2} a {3} m, leído a {4} por celda.', f'{eq:g}', f'{eq * 5:g}', f'{lo:,.0f}', f'{hi:,.0f}', metros(rej.res)),
                   leyenda=[{'tipo': 'simbolos', 'items': [((38, 34, 26), i18n('Curva maestra, cada {0} m', f'{eq * 5:g}'), 'linea'), ((110, 106, 96), i18n('Curva de nivel, cada {0} m', f'{eq:g}'), 'linea')]}])
        s.stats = {i18n('mínimo (m)'): round(lo), i18n('máximo (m)'): round(hi), i18n('equidistancia (m)'): eq, 'curvas': len(geo)}
        return s

    def _flujo(self, rej):
        k = ('flujo', rej.w, rej.h)
        if k not in self.dems:
            z, g, m = self._dem_total(rej, .15)
            self.tr.etapa(self.tr.texto.split(':')[0] + i18n(': siguiendo el agua ladera abajo'))
            self.dems[k] = (z, g, m, *R.flujo(z, g.dx, g.dy))
        return self.dems[k]

    def p_drenaje(self, rej, base):
        z, g, m, rec, orden, acum = self._flujo(rej)
        umbral = float(self.o.get('umbral_km2') or max(.02, float(f'{rej.ancho_m * rej.alto_m / 1e6 * .002:.1g}')))
        tramos = R.red_drenaje(rec, orden, acum, umbral)
        if not tramos:
            raise RuntimeError(i18n('Ningún cauce junta {0} km². Baja el umbral de área drenada.', f'{umbral:g}'))
        corte = slice(m, m + rej.h), slice(m, m + rej.w)
        img, k = self._lienzo(rej, self._sombra_total(z[corte], rej))
        u = max(img.width, img.height) / 1800
        extra = []
        cuenca_txt = ''
        pt = self.o.get('salida')
        cap = None
        if pt:
            f, c = g.celda(*pt)
            if not (0 <= f < g.h and 0 <= c < g.w):
                raise ValueError(i18n('El punto de salida de la cuenca está fuera de la zona.'))
            mas, (sf, sc), toca = R.cuenca(rec, orden, acum, f, c)
            km2 = float((mas * (g.dx * g.dy)[:, None]).sum() / 1e6)
            v = Image.fromarray((mas[corte] * 95).astype('u1')).resize(img.size, Image.Resampling.BILINEAR)
            img.paste((62, 160, 100), (0, 0), v)
            la, lo = g.norte - (sf + .5) * g.py, g.oeste + (sc + .5) * g.px
            cuenca_txt = i18n(' La cuenca con salida en {0}, {1} mide {2} km²{3}.', f'{la:.5f}', f'{lo:.5f}', f'{km2:,.3f}', i18n(' y sigue más allá del recorte: es mayor') if toca else "")
            cap = ((139, 190, 158), i18n('Cuenca que drena al punto'), 'area')
            extra = [(i18n('Cuenca'), f'{km2:,.3f} km²')]
        maxo = max(t[1] for t in tramos)
        lineas, geo = [], []
        largo = Counter()
        for celdas, o, km in tramos:
            q = celdas[:, ::-1] - m + .5
            fin = q[-1]
            if (q[:, 0] < -1).all() or (q[:, 1] < -1).all() or (q[:, 0] > rej.w + 1).all() or (q[:, 1] > rej.h + 1).all():
                continue
            lineas.append((q * k, (.8 + 1.15 * (o - 1)) * u, (22, 93, 168, 255)))
            co = [[round(rej.oeste + x * rej.px, 7), round(rej.norte - y * rej.py, 7)] for x, y in q]
            L = A.GEOD.line_length([x for x, _ in co], [y for _, y in co])
            largo[o] += L
            geo.append(({'type': 'LineString', 'coordinates': co}, {'orden_strahler': o, 'area_drenada_km2': round(km, 4), 'largo_m': round(L, 1)}))
        trazar(img, sorted(lineas, key=lambda t: t[1]))
        self._guardar_dibujo(rej, img)
        self._geojson('_channels.geojson', geo)
        self.valores = base / 'valores.tif'
        with rasterio.open(self.valores, 'w', **rej.perfil(1, 'float32', float('nan'))) as d:
            d.write(acum[corte].astype('f4'), 1)
        s = Salida(texto=i18n('Cauces por donde baja el agua cuando llueve: todo lo que junta {0} km² o más. El grosor crece con el orden de Strahler (hasta {1}).{2} Calculado con el relieve, no observado: algunos solo llevan agua en lluvias. El agua que nace fuera del margen de {3} no se cuenta. {4} por celda.', f'{umbral:g}', maxo, cuenca_txt, metros(m * rej.res), metros(rej.res)),
                   leyenda=[{'tipo': 'simbolos', 'items': [((22, 93, 168), i18n('Cauce con {0} km² o más aguas arriba', f'{umbral:g}'), 'linea'), *([cap] if cap else [])]}], extra=[(i18n('Método'), i18n('D8 con inundación por prioridad (Barnes, 2014)')), *extra])
        s.stats = {i18n('cauces (km)'): round(sum(largo.values()) / 1000, 2), i18n('umbral (km²)'): umbral, **{i18n('orden {0} (km)', o): round(v / 1000, 2) for o, v in sorted(largo.items())}, i18n('densidad de drenaje (km/km²)'): round(sum(largo.values()) / 1000 / (rej.ancho_m * rej.alto_m / 1e6), 3)}
        return s

    def p_twi(self, rej, base):
        z, g, m, rec, orden, acum = self._flujo(rej)
        pend, _ = R.pendiente_orientacion(R.con_margen(z), g.dx, g.dy)
        t = R.humedad_topografica(acum, pend, g.dx, g.dy)
        t[~np.isfinite(z)] = np.nan
        self.valores = base / 'valores.tif'
        with rasterio.open(self.valores, 'w', **rej.perfil(1, 'float32', float('nan'))) as d:
            d.write(t[m:m + rej.h, m:m + rej.w], 1)
        return self.acabar(i18n('Índice topográfico de humedad (TWI)'), rej, 'azules', '', 1, i18n('Más oscuro es donde el relieve junta agua: fondos planos y valles. No mide humedad real; indica dónde tiende a acumularse.'), nota=i18n('TWI = ln(a / tan de la pendiente), Beven y Kirkby (1979).'))

    def p_lineas(self, rej, base):
        z, g, m = self._dem_total(rej, .08)                           # con margen: la orilla de la imagen no se confunde con un borde del relieve
        self.tr.etapa(i18n('Lineamientos: buscando bordes rectos'))
        minimo = float(self.o.get('lineamiento_min_m') or max(300, rej.res * 10))
        ls = []
        for l in R.lineamientos(z, g.dx, g.dy, minimo):
            l['extremos'] = [(f - m, c - m) for f, c in l['extremos']]
            f, c = np.mean(l['extremos'], 0)
            if 0 <= f < rej.h and 0 <= c < rej.w:
                ls.append(l)
        img, k = self._lienzo(rej, self._sombra_total(z, g, 'grises_oscuros')[m:m + rej.h, m:m + rej.w])
        u = max(img.width, img.height) / 1800
        trazar(img, [(np.array([[(c + .5) * k, (f + .5) * k] for f, c in l['extremos']]), 2.4 * u, (255, 122, 26, 255)) for l in ls])
        rad = min(img.size) * .11
        cx, cy = img.width - rad - 24 * u, img.height - rad - 24 * u
        con = np.zeros(18)
        for l in ls:
            con[int(l['azimut'] // 10) % 18] += l['largo_m']
        if ls:                                                       # roseta con radio proporcional a la raíz: el área representa el largo
            esc = 3
            t = Image.new('RGBA', (round(2 * rad + 20 * u) * esc,) * 2)
            from PIL import ImageDraw
            d = ImageDraw.Draw(t)
            o = t.width / 2
            d.ellipse((2, 2, t.width - 3, t.height - 3), fill=(15, 18, 16, 225))
            for q in (.5, 1):
                d.ellipse((o - rad * esc * q, o - rad * esc * q, o + rad * esc * q, o + rad * esc * q), outline=(120, 130, 122, 255), width=round(1.2 * u * esc))
            for i, v in enumerate(con):
                L = rad * esc * math.sqrt(v / con.max())
                for giro in (0, 180):
                    if L > 1:
                        d.pieslice((o - L, o - L, o + L, o + L), i * 10 - 90 + giro, i * 10 - 80 + giro, fill=(143, 207, 168, 255), outline=(15, 18, 16, 255))
            t = t.resize((t.width // esc,) * 2, Image.Resampling.BOX)
            img.paste(t.convert('RGB'), (round(cx - t.width / 2), round(cy - t.height / 2)), t.getchannel('A'))
        self._guardar_dibujo(rej, img)
        aGeo = lambda e: [round(rej.oeste + (e[1] + .5) * rej.px, 7), round(rej.norte - (e[0] + .5) * rej.py, 7)]
        self._geojson('_lineaments.geojson', [({'type': 'LineString', 'coordinates': [aGeo(e) for e in l['extremos']]}, {'largo_m': round(l['largo_m']), 'azimut': round(l['azimut'], 1)}) for l in ls])
        dom = i18n(' El rumbo dominante es de {0} a {1}°.', int(con.argmax()) * 10, int(con.argmax()) * 10 + 10) if ls else ''
        s = Salida(texto=i18n('{0} candidatos de {1} o más.{2} Son bordes rectos del relieve: pueden ser fallas, vetas, contactos, cauces, caminos o linderos. Hay que verificarlos en campo. {3} por celda.', miles(len(ls)), metros(minimo), dom, metros(rej.res)),
                   leyenda=[{'tipo': 'simbolos', 'items': [((255, 122, 26), i18n('Lineamiento candidato'), 'linea'), ((143, 207, 168), i18n('Roseta: largo acumulado por rumbo'), 'area')]}])
        s.stats = {i18n('lineamientos'): len(ls), i18n('largo total (km)'): round(sum(l['largo_m'] for l in ls) / 1000, 2), **({i18n('rumbo dominante (°)'): i18n('{0} a {1}', int(con.argmax()) * 10, int(con.argmax()) * 10 + 10)} if ls else {})}
        return s

    def p_infra(self, rej, base):
        from . import infra as I
        from shapely.geometry import box
        z, g, _ = self._dem_total(rej)
        self.tr.etapa(i18n('Mapa de infraestructura: buscando'))
        filas = I.en_area(box(*rej.caja), self.o.get('filtros') or {})
        if not filas:
            raise RuntimeError(i18n('No hay elementos registrados con esos filtros en la zona. Eso significa sin datos, no que no haya nada.'))
        fondo = self._sombra_total(z, g).astype('f4') * .35 + 160              # relieve muy tenue: manda la infraestructura
        img, k = self._lienzo(rej, fondo.astype('u1'))
        u = max(img.width, img.height) / 1800
        from PIL import ImageDraw
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        P = lambda co: np.c_[(np.asarray(co)[:, 0] - rej.oeste) / rej.px * k, (rej.norte - np.asarray(co)[:, 1]) / rej.py * k]
        # cada tipo lleva un tono propio dentro del color de su categoría
        cuenta = Counter((f['cat'], f['tipo']) for f in filas)
        tono, tinta = Counter(), {}
        for ct, _n in cuenta.most_common():
            j = tono[ct[0]]
            tono[ct[0]] += 1
            f_ = (1, .68, 1.3, .5, 1.5)[j % 5]
            tinta[ct] = tuple(int(min(235, max(20, v * f_))) for v in rgb(I.CATEGORIAS[ct[0]][1]))
        ancho = {'Autopista': 3.4, 'Carretera troncal': 3, 'Carretera primaria': 2.4, 'Carretera secundaria': 1.8, 'Carretera local': 1.3, 'Camino vecinal': .9, 'Terracería o brecha': .8, 'Arroyo': .9, 'Zanja o acequia': .8, 'Línea de distribución': 1.3}
        capa = Image.new('RGBA', img.size)
        dc = ImageDraw.Draw(capa)
        lineas, puntos = [], []
        for f in sorted(filas, key=lambda f: -(f['area_m2'] or 0)):
            c = tinta[f['cat'], f['tipo']]
            for q in getattr(f['geom'], 'geoms', [f['geom']]):
                if q.geom_type == 'Polygon':
                    co = P(q.exterior.coords)
                    if np.ptp(co, 0).max() > 9 * u:
                        dc.polygon([tuple(x) for x in co], fill=(*c, 105))
                        lineas.append((co, 1.1 * u, (*c, 255)))
                    else:
                        puntos.append((P([q.representative_point().coords[0]])[0], c))
                elif q.geom_type == 'LineString':
                    lineas.append((P(q.coords), ancho.get(f['tipo'], 2.6) * u, (*c, 255)))
                elif q.geom_type == 'Point':
                    puntos.append((P(q.coords)[0], c))
        img.paste(capa.convert('RGB'), (0, 0), capa.getchannel('A'))
        trazar(img, sorted(lineas, key=lambda t: t[1]))
        d = ImageDraw.Draw(img)
        for (x, y), c in puntos:
            r = 4.6 * u
            d.ellipse((x - r - 1.4 * u, y - r - 1.4 * u, x + r + 1.4 * u, y + r + 1.4 * u), fill=(255, 255, 255))
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        self._guardar_dibujo(rej, img)
        self.anexos['_features.csv'], self.anexos['_features.geojson'] = base / 'e.csv', base / 'e.geojson'
        I.a_csv(self.anexos['_features.csv'], filas)
        I.a_geojson(self.anexos['_features.geojson'], filas)
        km = Counter()
        for f in filas:
            km[f['cat'], f['tipo']] += (f['largo_dentro_m'] or 0) / 1000
        orden = [q for q, _n in cuenta.most_common()]
        es_linea = {(f['cat'], f['tipo']) for f in filas if f['largo_m']}
        items = [(tinta[q], f"{tipo(*q)}: {miles(cuenta[q])}" + (f' ({km[q]:,.1f} km)' if km[q] else ''), 'linea' if q in es_linea else 'area') for q in orden[:22]]
        if len(orden) > 22:
            items.append(((150, 150, 150), i18n('y {0} tipos más, en el CSV', len(orden) - 22), 'area'))
        s = Salida(texto=i18n('{0} elementos de OpenStreetMap, corte del {1}. Lo cartografían voluntarios: hay huecos, y donde no aparece nada significa «sin datos». Las posiciones son aproximadas y no sirven para excavar ni perforar. Fondo: relieve Copernicus.', miles(len(filas)), I.catalogo()['corte']),
                   leyenda=[{'tipo': 'simbolos', 'items': items}], fecha=i18n('corte del {0}', I.catalogo()['corte']))
        s.stats = {i18n('elementos'): len(filas), **{tipo(*q): cuenta[q] for q in orden}, **{f'{tipo(*q)} (km)': round(v, 2) for q, v in km.items() if v}}
        return s

    def p_perfil(self, rej, base):
        pts = (self.area.get('parametros') or {}).get('puntos')
        if self.area['tipo'] != 'corredor' or not pts:
            raise ValueError(i18n('El perfil necesita un área de tipo «franja»: dibuja la línea y dale un ancho.'))
        z, g, _ = self._dem_total(rej, .02)
        d, la, lo = [0.0], [pts[0][0]], [pts[0][1]]
        for a, b in zip(pts, pts[1:]):
            _, _, L = A.GEOD.inv(a[1], a[0], b[1], b[0])
            n = max(1, math.ceil(L / rej.res))
            for x, y in A.GEOD.npts(a[1], a[0], b[1], b[0], n - 1) if n > 1 else []:
                lo.append(x)
                la.append(y)
                d.append(d[-1] + L / n)
            lo.append(b[1])
            la.append(b[0])
            d.append(d[-1] + L / n)
        from scipy.ndimage import map_coordinates
        fila = (g.norte - np.array(la)) / g.py - .5
        col = (np.array(lo) - g.oeste) / g.px - .5
        e = map_coordinates(z, [fila, col], order=1, mode='nearest')
        d = np.array(d)
        sube = float(np.clip(np.diff(e), 0, None).sum())
        baja = float(-np.clip(np.diff(e), None, 0).sum())
        from PIL import ImageDraw
        from .dibujo import letra
        W, H = 3600, 1500
        img = Image.new('RGB', (W, H), (251, 250, 247))
        dr = ImageDraw.Draw(img)
        x0, x1, y0, y1 = 260, W - 80, 90, H - 220
        lo_, hi_ = float(np.nanmin(e)), float(np.nanmax(e))
        paso = next(q for q in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000) if (hi_ - lo_) / q <= 8)
        a_, b_ = math.floor(lo_ / paso) * paso, max(math.ceil(hi_ / paso) * paso, math.floor(lo_ / paso) * paso + paso)
        PX, PY = (lambda q: x0 + q / d[-1] * (x1 - x0)), (lambda q: y1 - (q - a_) / (b_ - a_) * (y1 - y0))
        for q in np.arange(a_, b_ + paso / 2, paso):
            dr.line((x0, PY(q), x1, PY(q)), fill=(214, 214, 208), width=3)
            dr.text((x0 - 24, PY(q)), f'{q:,.0f}', font=letra('mono', 44), fill=(91, 96, 88), anchor='rm')
        pk = next((q for q in (50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000) if d[-1] / q <= 10), 200000)
        for q in np.arange(0, d[-1] + 1, pk):
            dr.line((PX(q), y1, PX(q), y1 + 18), fill=(16, 18, 16), width=4)
            dr.text((PX(q), y1 + 30), f'{q / 1000:g}', font=letra('mono', 44), fill=(91, 96, 88), anchor='ma')
        poli = [(PX(q), PY(w)) for q, w in zip(d, e)]
        dr.polygon([*poli, (x1, y1), (x0, y1)], fill=(214, 226, 217))
        trazar(img, [(np.array(poli), 7, (31, 75, 53, 255))])
        dr.line((x0, y1, x1, y1), fill=(16, 18, 16), width=5)
        dr.text(((x0 + x1) / 2, H - 80), i18n('Distancia (km)'), font=letra('txt', 46), fill=(16, 18, 16), anchor='mm')
        dr.text((x0, 45), i18n('Altura (m)'), font=letra('txt', 46), fill=(16, 18, 16), anchor='lm')
        with rasterio.open(self.color, 'w', driver='GTiff', width=W, height=H, count=3, dtype='uint8') as t:
            t.write(np.asarray(img).transpose(2, 0, 1))
        r = base / 'perfil.csv'
        r.write_text('distancia_m,lat,lon,elevacion_m\n' + '\n'.join(f'{q:.1f},{y:.7f},{x:.7f},{w:.2f}' for q, y, x, w in zip(d, la, lo, e)), encoding='utf-8')
        self.anexos['_profile.csv'] = r
        ev = ((x1 - x0) / d[-1]) and ((y1 - y0) / (b_ - a_)) / ((x1 - x0) / d[-1])
        s = Salida(texto=i18n('{0} km, de {1} a {2} m. Sube {3} m y baja {4} m en total. La escala vertical está exagerada {5} veces. Elevación cada {6}.', f'{d[-1] / 1000:,.3f}', f'{lo_:,.0f}', f'{hi_:,.0f}', f'{sube:,.0f}', f'{baja:,.0f}', f'{ev:.1f}', metros(rej.res)), leyenda=[{'tipo': 'simbolos', 'items': [((31, 75, 53), i18n('Elevación a lo largo de la línea'), 'linea')]}])
        s.stats = {i18n('largo (km)'): round(d[-1] / 1000, 3), i18n('mínimo (m)'): round(lo_, 1), i18n('máximo (m)'): round(hi_, 1), i18n('sube (m)'): round(sube), i18n('baja (m)'): round(baja), '_sin_geo': 1}
        return s

    def p_volumen(self, rej, base):
        z, g, _ = self._dem_total(rej)
        den = geometry_mask([mapping(self.geom)], z.shape, rej.transform, invert=True)
        v = R.volumen(z, den, rej.dx, rej.dy)
        s0 = np.nan_to_num(R.sombreado(R.con_margen(z), rej.dx, rej.dy), nan=1)
        lo, hi = float(np.nanmin(z)), float(np.nanmax(z))
        img, k = self._lienzo(rej, colorear(z, 'terreno', [lo, hi], s0, .85)[0])
        img.paste((255, 122, 26), (0, 0), Image.fromarray((den * 110).astype('u1')).resize(img.size, Image.Resampling.NEAREST))
        self._guardar_dibujo(rej, img)
        s = Salida(texto=i18n('Sobre el plano ajustado al contorno hay {0} m³ y por debajo faltan {1} m³, en {2} m². Orientativo: el relieve mide cada 30 m con unos ±4 m de error vertical.', miles(v['sobre_m3']), miles(v['bajo_m3']), miles(v['area_m2'])),
                   leyenda=[{'tipo': 'simbolos', 'items': [((255, 160, 95), i18n('Polígono medido'), 'area')]}, {'tipo': 'continua', 'nombre': i18n('Elevación'), 'unidad': 'm', 'paleta': 'terreno', 'rango': [lo, hi], 'decimales': 0}])
        s.stats = {i18n('área (m²)'): round(v['area_m2']), i18n('sobre el plano (m³)'): round(v['sobre_m3']), i18n('bajo el plano (m³)'): round(v['bajo_m3'])}
        return s

    def p_stl(self, rej, base):
        if rej.pixeles > 4e6:
            raise ValueError(i18n('El modelo 3D admite hasta 4 millones de celdas. Usa un píxel mayor.'))
        z, g, _ = self._dem_total(rej)
        ex, mm = float(self.o.get('exageracion') or 1.5), float(self.o.get('stl_mm') or 150)
        r = base / 'modelo.stl'
        r.write_bytes(R.stl(z, rej.dx, rej.dy, ex, mm))
        self.anexos['.stl'] = r
        s = Salida(texto=i18n('Pieza de {0} mm por lado con el relieve exagerado ×{1}. Celdas de {2}.', f'{mm:g}', f'{ex:g}', metros(rej.res)))
        s.stats = {i18n('celdas'): rej.pixeles, i18n('exageración'): ex}
        return s

    # ------------------------------------------------------------ Sentinel-2
    def _bandas(self, rej):
        """Baja de una sola vez todas las bandas que usan los productos de Sentinel-2 con el mismo píxel."""
        k = (rej.w, rej.h)
        if k not in self.bandas:
            usa = set()
            for p in self.planes:
                if (p['w'], p['h']) == k and p['clave'] in {**INDICES, **COLOR_S2}:
                    usa |= set((INDICES.get(p['clave']) or COLOR_S2[p['clave']])[2])
                    if p['clave'] in INDICES and INDICES[p['clave']][5]:
                        usa |= {'nir', 'red', 'scl'}
            orden = sorted(usa - {'scl'}) + (['scl'] if 'scl' in usa else [])
            self.tr.etapa(i18n('Sentinel-2: buscando tomas despejadas'))
            esc = F.escenas_s2(rej, self.o)
            self.tr.satelite = 'SENTINEL-2'
            self.tr.texto = i18n('Sentinel-2: leyendo {0} bandas de {1} tomas', len(orden), miles(len(esc.items)))

            def fn(v):
                d = esc.bloque(rej, v, orden, F.leer_s2)
                return np.stack([np.nan_to_num(np.clip(d[b] * (1 if b == 'scl' else 10000), 0 if b == 'scl' else 1, 65535), nan=0).round().astype('u2') for b in orden])
            ruta = self.tmp / f's2_{rej.w}_{rej.h}.tif'
            por_bloques(self.tr, rej, ruta, len(orden), 'uint16', 0, fn, hilos=8)
            if not esc.fechas:
                raise RuntimeError(i18n('Las tomas de esas fechas están cubiertas de nubes en esta zona. Amplía el periodo.'))
            self.bandas[k] = (ruta, orden, esc)
        return self.bandas[k]

    def _texto_s2(self, esc):
        n = len(esc.fechas)
        t = i18n('Mediana de las tomas despejadas') if self.o.get('metodo') == 'mediana' else i18n('La toma despejada más reciente en cada punto')
        return i18n('{0} ({1} fecha{2}, {3}). Reflectancia de superficie L2A, sin nubes ni sombras según la clasificación de la escena.', t, n, "s" if n > 1 else "", esc.texto_fechas())

    def indice(self, k, rej, base):
        nombre, _, bandas, fn, paleta, sin_veg, nativa, expl = INDICES[k]
        ruta, orden, esc = self._bandas(rej)
        loc = threading.local()

        def bloque(v):
            if not hasattr(loc, 'd'):
                loc.d = rasterio.open(ruta)
            usa = [*bandas, *(['nir', 'red', 'scl'] if sin_veg else [])]
            b = {q: loc.d.read(orden.index(q) + 1, window=v).astype('f4') for q in set(usa)}
            ok = np.logical_and.reduce([b[q] > 0 for q in bandas])
            with np.errstate(all='ignore'):
                x = fn(b)
                if sin_veg:
                    ok &= ~(_nd(b['nir'], b['red']) > .4) & (b['scl'] != 6)
            return np.where(ok & np.isfinite(x), x, np.nan).astype('f4')
        self.tr.texto = i18n('{0}: calculando', nombre)
        nota = i18n('Sin dato (blanco) donde hay vegetación densa, agua o nubes.') if sin_veg else ''
        return self.continuo(re.sub(r' \((indicador|indicator)\)', '', nombre), rej, base, bloque, paleta, i18n('índice') if not sin_veg else i18n('cociente'), 2, f'{expl} {self._texto_s2(esc)}', fecha=esc.texto_fechas(), nota=nota, titulo=nombre)

    def color_s2(self, k, rej):
        nombre, _, bandas, expl, _ = COLOR_S2[k]
        ruta, orden, esc = self._bandas(rej)
        idx = [orden.index(b) + 1 for b in bandas]
        m = muestra(ruta, idx)
        m[m == 0] = np.nan
        lim = [rango_de(x, 1, 99) for x in m]
        loc = threading.local()

        def fn(v):
            if not hasattr(loc, 'd'):
                loc.d = rasterio.open(ruta)
            a = loc.d.read(idx, window=v).astype('f4')
            ok = (a > 0).all(0)
            r = np.stack([np.clip((x - lo) / (hi - lo), 0, 1) ** (1 / 1.25) * 255 for x, (lo, hi) in zip(a, lim)])
            if self.recortar:
                ok &= self.dentro(rej, v)
            return np.concatenate([(r + .5).astype('u1'), (ok * 255).astype('u1')[None]])
        self.tr.texto = i18n('{0}: pintando', nombre)
        por_bloques(self.tr, rej, self.color, 4, 'uint8', None, fn)
        s = Salida(texto=i18n('{0} {1} {2} por píxel.', expl, self._texto_s2(esc), metros(rej.res)), fecha=esc.texto_fechas(), sin_leyenda=i18n('Imagen en color, sin escala de valores.'),
                   extra=[(i18n('Realce'), i18n('Lineal del 1 al 99 % por banda, gamma 1.25'))])
        s.stats = {i18n('fechas usadas'): len(esc.fechas)}
        return s

    # ------------------------------------------------------------ las demás fuentes
    def p_temp(self, rej, base):
        self.tr.etapa(i18n('Temperatura de superficie: buscando tomas Landsat'))
        esc = F.escenas_landsat(rej, self.o)
        self.tr.satelite = 'LANDSAT 8/9'
        self.tr.texto = i18n('Temperatura de superficie: leyendo la banda térmica')
        s = self.continuo(i18n('Temperatura de superficie'), rej, base, lambda v: esc.bloque(rej, v, ['temp'], F.leer_landsat)['temp'], 'calor', '°C', 1, i18n('Temperatura del suelo o de la copa de los árboles, no del aire, hacia las 11 de la mañana.'), fecha=esc.texto_fechas, nota=i18n('Landsat Collection 2 nivel 2. La banda mide cada 100 m.'))
        s.texto += f' {i18n('Mediana de las tomas despejadas') if self.o.get("metodo") == "mediana" else i18n('Toma despejada más reciente en cada punto')}: {esc.texto_fechas()}.'
        return s

    def p_cobertura(self, rej, base):
        self.valores = base / 'valores.tif'
        self.tr.texto = i18n('Cobertura del terreno: leyendo ESA WorldCover')
        por_bloques(self.tr, rej, self.valores, 1, 'uint8', 0, lambda v: F.cobertura(rej, v))
        tab = np.zeros((256, 4), 'u1')
        for k, (_, c) in COBERTURA.items():
            tab[k] = (*c, 255)
        sup = np.zeros(256)
        cerrojo = threading.Lock()
        with rasterio.open(self.valores) as src:
            def fn(v):
                with cerrojo:
                    a = src.read(1, window=v)
                den = self.dentro(rej, v)
                dx, dy = rej.filas(v)
                con = np.bincount(a[den], weights=np.repeat(dx * dy, a.shape[1]).reshape(a.shape)[den], minlength=256)
                with cerrojo:
                    sup[:] += con
                rgba = tab[a]
                if self.recortar:
                    rgba[~den, 3] = 0
                return rgba.transpose(2, 0, 1)
            self.tr.texto = i18n('Cobertura del terreno: pintando')
            por_bloques(self.tr, rej, self.color, 4, 'uint8', None, fn)
        tot = sup[1:].sum()
        if not tot:
            raise RuntimeError(i18n('Sin datos de cobertura aquí: parece mar abierto.'))
        o = [(k, sup[k]) for k in np.argsort(-sup) if k in COBERTURA and sup[k] > 0]
        s = Salida(texto=i18n('Dentro del área: {0}. Mapa mundial de 2021 con Sentinel-1 y Sentinel-2; acierta en cerca del 77 % de los casos. {1} por píxel.', ', '.join(f'{COBERTURA[k][0].lower()} {100 * v / tot:.1f} %' for k, v in o[:5]), metros(rej.res)), fecha='2021',
                   leyenda=[{'tipo': 'simbolos', 'items': [(COBERTURA[k][1], f'{COBERTURA[k][0]}: {100 * v / tot:.1f} % · {v / 1e6:,.2f} km²', 'area') for k, v in o]}])
        s.stats = {q: x for k, v in o for q, x in ((f'{COBERTURA[k][0]} (km²)', round(v / 1e6, 4)), (f'{COBERTURA[k][0]} (%)', round(100 * v / tot, 2)))}
        return s

    def p_agua_hist(self, rej, base):
        s = self.continuo(i18n('Frecuencia de agua'), rej, base, lambda v: F.agua_historica(rej, v), 'azules', i18n('% del tiempo'), 0, i18n('Porcentaje de las observaciones de Landsat con agua entre 1984 y 2021. 100 es agua permanente.'), rango=[0, 100], fecha='1984 a 2021')
        return s

    def p_lluvia(self, rej, base):
        return self.continuo(i18n('Lluvia anual'), rej, base, lambda v: F.chelsa(rej, v, 'bio12'), 'azules', 'mm', 0, i18n('Lluvia media de un año, 1981 a 2010, de un modelo climático corregido con estaciones.'), fecha='1981 a 2010', nota=i18n('CHELSA V2.1, cerca de 1 km.'))

    def p_temp_media(self, rej, base):
        return self.continuo(i18n('Temperatura del aire'), rej, base, lambda v: F.chelsa(rej, v, 'bio1'), 'calor', '°C', 1, i18n('Temperatura media anual del aire a 2 m, 1981 a 2010.'), fecha='1981 a 2010', nota=i18n('CHELSA V2.1, cerca de 1 km.'))

    def _era5(self, rej, base, variable, nombre, unidad, k, paleta, texto):
        f, per = F.reanalisis(rej, self.o, variable)
        return self.continuo(nombre, rej, base, lambda v: f(rej, v) * k, paleta, unidad, 1, texto, fecha=per, nota=i18n('NASA POWER, reanálisis de unos 50 km, interpolado.'))

    def p_lluvia_periodo(self, rej, base):
        return self._era5(rej, base, 'PRECTOTCORR', i18n('Lluvia acumulada'), 'mm', 1, 'azules', i18n('Suma de lluvia entre las dos fechas. Es un modelo, no un pluviómetro: suaviza las tormentas locales.'))

    def p_humedad_suelo(self, rej, base):
        return self._era5(rej, base, 'GWETTOP', i18n('Humedad del suelo, 0 a 5 cm'), i18n('% de saturación'), 100, 'vegetacion', i18n('Qué tan lleno de agua está el suelo en sus primeros 5 cm: 100 es saturado. Promedio del periodo. Es un modelo; no ve diferencias dentro de un mismo cerro.'))

    def suelo(self, k, rej, base):
        nombre, _, prop, factor, unidad, paleta, dec = SUELO[k]
        h = self.o.get('profundidad') if self.o.get('profundidad') in PROFUNDIDADES else '0-5'
        prop = prop.replace('0-5cm', h + 'cm')
        self.tr.etapa(i18n('{0}: pidiendo la capa a SoilGrids', nombre))
        f = F.suelo(rej, prop, factor)
        self.tr.texto = i18n('{0}: calculando', nombre)
        extra = i18n(' Contenido de agua a 33 kPa: lo que el suelo retiene después de escurrir.') if k == 'retencion_s' else ''
        return self.continuo(nombre, rej, base, lambda v: f(rej, v), paleta, unidad, dec, i18n('Media estimada de {0} cm de profundidad.{1} Es un modelo estadístico mundial, no un análisis del sitio.', i18n('{0} a {1}', *h.split('-')), extra), nota='SoilGrids 2.0, 250 m.')

    def p_mosaico(self, rej, base):
        self.tr.etapa(i18n('Mosaico: revisando qué detalle hay aquí'))
        real = F.nivel_real_esri(rej)
        z = min(F.nivel_para(rej), real)
        origen = F._M0 / 256 * math.cos(math.radians((rej.sur + rej.norte) / 2)) / 2 ** z
        fechas = F.fechas_esri(rej)
        self.tr.satelite = str(Counter(f[2] for f in fechas).most_common(1)[0][0] or 'ESRI').upper() if fechas else 'ESRI WORLD IMAGERY'
        cuenta = Counter()
        self.tr.texto = i18n('Mosaico: uniendo {0} teselas de {1}', miles(F.teselas_de(rej, z)), metros(origen))

        def fn(v):
            local = Counter()
            a = F.mosaico(rej, v, z, local)
            with _ESPACIO:
                cuenta.update(local)
            if self.recortar:
                a = np.concatenate([a, (self.dentro(rej, v) * 255).astype('u1')[None]])
            return a
        por_bloques(self.tr, rej, self.color, 4 if self.recortar else 3, 'uint8', None, fn, hilos=8)
        tot = sum(cuenta.values()) or 1
        if cuenta['sin'] == tot:
            raise RuntimeError(i18n('Esri no tiene imagen en esta zona.'))
        dias = sorted({f[1] for f in fechas})
        fecha = dias[0] if len(dias) == 1 else i18n('{0} a {1}', dias[0], dias[-1]) if dias else ''
        s = Salida(texto=i18n('{0} por píxel (nivel {1}, teselas de origen de {2}).', metros(rej.res), z, metros(origen))
                   + (i18n(' El {0} % se amplió desde un nivel con menos detalle.', f'{100 * cuenta[1] / tot:.0f}') if cuenta[1] / tot >= .005 else '') + (i18n(' Falta imagen en el {0} %.', f"{100 * cuenta['sin'] / tot:.0f}") if cuenta['sin'] / tot >= .005 else '')
                   + (i18n(' Esri no tiene más detalle aquí: la imagen solo se ve más grande.') if rej.res < origen * .95 else '')
                   + (i18n(' Fechas publicadas por Esri en nueve puntos de la zona: {0}{1}.', ', '.join(dias[:6]), '…' if len(dias) > 6 else '') if dias else i18n(' Esri no publica la fecha aquí.')) + i18n(' Imagen © Esri y sus proveedores.'), fecha=fecha)
        s.stats = {i18n('nivel de teselas'): z, i18n('metros por píxel de origen'): round(origen, 3)}
        return s


def indice_resultados() -> list[dict]:
    r = []
    for d in sorted(carpeta_resultados().iterdir()):
        i = d / '3_data' / 'index.json'
        if i.exists():
            try:
                r.append({'carpeta': d.name, 'productos': [p for p in json.loads(i.read_text(encoding='utf-8')) if not p.get('archivos') or (d / p['archivos'][0]).exists()]})
            except ValueError:
                continue
    return r
