"""Productos de la versión 1.1: radar, balance de agua, aptitud, cimentación, contaminación y ductos."""
from __future__ import annotations
import csv
import math
import time

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt
from shapely.geometry import box, mapping

from .idioma import i18n
from . import agua as W
from . import aptitud as T
from . import clima as K
from . import fuentes as F
from . import radar as S1
from . import relieve as R
from .dibujo import trazar
from .rejilla import Rejilla

_c = lambda clave, nombre, codigo, grupo, mision, nativa, desc, fuentes: dict(clave=clave, nombre=nombre, codigo=codigo, grupo=grupo, mision=mision, nativa=nativa, desc=desc, fuentes=fuentes)
_BAL = ['power', 'soilgrids', 'worldcover', 'cop30']
CATALOGO = [
    _c('inundacion', i18n('Frecuencia de inundación'), i18n('INUNDACION'), i18n('Agua'), 's2', 10, i18n('Radar: qué tan seguido hay agua abierta, aun con nubes'), ['sentinel1']),
    _c('humedad_radar', i18n('Humedad relativa por radar'), i18n('HUMEDAD_RADAR'), i18n('Agua'), 's2', 10, i18n('De lo más seco a lo más húmedo visto en cada lugar'), ['sentinel1']),
    _c('recarga', i18n('Agua que se va por el subsuelo'), i18n('BALANCE_SUBSUELO'), i18n('Agua'), 'dem', 30, i18n('Balance diario: salida subterránea al año'), _BAL),
    _c('escurre', i18n('Agua que escurre'), i18n('BALANCE_ESCURRE'), i18n('Agua'), 'dem', 30, i18n('Balance diario: lo que corre hacia los cauces'), _BAL),
    _c('encharca', i18n('Días encharcados al año'), i18n('BALANCE_ENCHARCA'), i18n('Agua'), 'dem', 30, i18n('Balance diario: suelo casi saturado'), _BAL),
    _c('apt_cultivo', i18n('Aptitud para cultivos'), i18n('APTITUD_CULTIVO'), i18n('Aptitud y riesgo'), 'dem', 30, i18n('Suelo, clima, pendiente y encharcamiento'), [*_BAL, 'chelsa']),
    _c('apt_ganado', i18n('Aptitud para ganado'), i18n('APTITUD_GANADO'), i18n('Aptitud y riesgo'), 'dem', 30, i18n('Pastoreo: agua, calor, pendiente y suelo'), [*_BAL, 'chelsa']),
    _c('cimentar', i18n('Dificultad para cimentar'), i18n('CIMENTAR'), i18n('Aptitud y riesgo'), 'dem', 30, i18n('Suelo blando, arcilla, agua, ladera y altura'), _BAL),
    _c('contamina', i18n('Exposición a contaminación'), i18n('CONTAMINACION'), i18n('Aptitud y riesgo'), 'dem', 30, i18n('Cercanía a ductos, industria, residuos y minas'), ['osm', 'semarnat', 'soilgrids', 'cop30']),
    _c('ductos', i18n('Ductos con su margen de error'), i18n('DUCTOS'), i18n('Infraestructura'), 'dem', 30, i18n('Planos propios, capa oficial y OpenStreetMap'), ['osm', 'semarnat', 'propios', 'cop30']),
]
HONDURAS = ('0-5cm', '15-30cm', '60-100cm')
AVISO = i18n(' Índice orientativo con reglas generales: no sustituye el estudio de un profesional.')


class Extra:
    """Se mezcla con Generador, que aporta rejilla, relieve, color y entrega."""

    # ------------------------------------------------------------ radar
    def _radar(self, rej, base, nombre, fn, paleta, unidad, texto, rango, nota):
        self.tr.etapa(i18n('{0}: buscando tomas de radar', nombre))
        k = ('escenas_s1', rej.w, rej.h)
        if k not in self.dems:
            self.dems[k] = S1.escenas(rej, self.o)
        f, (sentido, orbita) = self.dems[k]
        guarda = self.dems.setdefault(('pila_s1', rej.w, rej.h), {})

        def pila(v):                                                 # los dos mapas de radar usan las mismas lecturas; solo se guardan si la zona es chica
            q = v.col_off, v.row_off
            if q in guarda:
                return guarda[q]
            r = S1.pila(rej, v, f)
            if rej.pixeles * len(f) < 1e8:
                guarda[q] = r
            return r
        self.tr.satelite = 'SENTINEL-1'
        self.tr.texto = i18n('{0}: leyendo {1} fechas de radar', nombre, len(f))
        s = self.continuo(nombre, rej, base, lambda v: fn(*pila(v)), paleta, unidad, 0, texto, fecha=i18n('{0} a {1}', f[0][0], f[-1][0]), rango=rango, hilos=2, nota=nota)
        s.stats[i18n('fechas usadas')] = len(f)
        s.extra.append((i18n('Órbita'), f"{ {'ascending': i18n('ascendente'), 'descending': i18n('descendente')}.get(sentido, sentido or '')} {orbita or ''}".strip()))
        return s

    def p_inundacion(self, rej, base):
        return self._radar(rej, base, i18n('Frecuencia de inundación'), S1.frecuencia_agua, 'azules', i18n('% de las fechas'), i18n('Porcentaje de fechas en que el radar vio agua abierta y lisa. No detecta el agua escondida bajo pasto alto, tule o árboles: en humedales es un mínimo.'), [0, 100],
                           i18n('Agua: VV menor que {0} dB y VH menor que {1} dB. En el sur de Veracruz detecta 92 % del agua abierta.', f'{S1.VV_AGUA:g}', f'{S1.VH_AGUA:g}'))

    def p_humedad_radar(self, rej, base):
        return self._radar(rej, base, i18n('Humedad relativa por radar'), lambda vv, vh: S1.humedad_relativa(vv), 'vegetacion', i18n('% de su rango'), i18n('Estado de la última fecha comparado con lo más seco y lo más húmedo del periodo en cada punto. No es un porcentaje de agua. La vegetación densa y los cultivos en crecimiento lo alteran.'), [0, 100],
                           i18n('Detección de cambios en la banda VV.'))

    # ------------------------------------------------------------ terreno, suelo y balance compartidos
    def _suelos(self, rej):
        k = ('suelos', rej.w, rej.h)
        if k not in self.dems:
            v = rasterio.windows.Window(0, 0, rej.w, rej.h)
            r = {}
            for n, (prop, fac) in {'arena': ('sand', 10), 'arcilla': ('clay', 10), 'cc': ('wv0033', 1000), 'pm': ('wv1500', 1000), 'da': ('bdod', 100), 'co': ('soc', 10), 'ph': ('phh2o', 10)}.items():
                self.tr.texto = self.tr.texto.split(':')[0] + i18n(': leyendo suelo ({0})', n)
                capas = []
                for h in HONDURAS:
                    self.tr.revisar()
                    capas.append(F.suelo(rej, f'{prop}_{h}_mean', fac)(rej, v))
                r[n + '_sup'], r[n + '_hondo'] = capas[0], capas[2]
                r[n] = capas[0] * .15 + capas[1] * .35 + capas[2] * .5
            falta = ~np.isfinite(np.stack([r[n] for n in ('arena', 'arcilla', 'cc', 'pm', 'da', 'co', 'ph')])).all(0)
            if falta.all():
                raise RuntimeError(i18n('SoilGrids no tiene datos de suelo en esta zona.'))
            if falta.any():                                            # sobre agua SoilGrids no da valor: se toma el suelo más cercano
                i = distance_transform_edt(falta, return_distances=False, return_indices=True)
                r = {n: a[tuple(i)] for n, a in r.items()}
            r['falta'] = 100 * float(falta.mean())
            self.dems[k] = r
        return self.dems[k]

    def _terreno(self, rej):
        k = ('terreno', rej.w, rej.h)
        if k not in self.dems:
            z, g, m = self._dem_total(rej, .05)
            p, _ = R.pendiente_orientacion(R.con_margen(z), g.dx, g.dy)
            q = slice(m, m + rej.h), slice(m, m + rej.w)
            cub = F.cobertura(rej, rasterio.windows.Window(0, 0, rej.w, rej.h))
            self.dems[k] = z[q], p[q], cub
        return self.dems[k]

    def _periodo(self):
        fin = self.o.get('hasta') or time.strftime('%Y-12-31', time.gmtime(time.time() - 365 * 86400))
        ini = self.o.get('desde')
        if not ini or (np.datetime64(fin) - np.datetime64(ini)).astype(int) < 730:
            ini = f'{int(fin[:4]) - 10}-01-01'                         # con menos de dos años el resultado depende del arranque
        return ini, fin

    def _balance(self, rej):
        k = ('balance', rej.w, rej.h)
        if k in self.dems:
            return self.dems[k]
        s = self._suelos(rej)
        z, pend, cub = self._terreno(rej)
        self.tr.etapa(self.tr.texto.split(':')[0] + i18n(': consultando el clima diario'))
        lat, lon = (rej.sur + rej.norte) / 2, (rej.oeste + rej.este) / 2
        ini, fin = self._periodo()
        c = K.diario(lat, lon, ini, fin)
        alt = float(np.nanmedian(z)) if np.isfinite(z).any() else 0.0
        dia = np.array([int((np.datetime64(f) - np.datetime64(f[:4])).astype('timedelta64[D]').astype(int)) + 1 for f in c['fecha']])
        lleno = {n: np.where(np.isfinite(c[n]), c[n], np.nanmean(c[n])) for n in ('T2M_MAX', 'T2M_MIN', 'WS2M', 'ALLSKY_SFC_SW_DWN', 'RH2M')}
        e0 = K.et0(lleno['T2M_MAX'], lleno['T2M_MIN'], lleno['WS2M'], lleno['ALLSKY_SFC_SW_DWN'], lat, dia, max(alt, 0), hr=lleno['RH2M'])
        # clases: cada combinación redondeada de cubierta, suelo y vaciado se simula una sola vez
        kb = W.vaciado(np.tan(np.radians(np.nan_to_num(pend))), np.nan_to_num(z, nan=99))
        val = np.isin(cub, list(W.CUBIERTA)) & np.isfinite(z)
        if not val.any():
            raise RuntimeError(i18n('La zona no tiene terreno firme para calcular el balance.'))
        cols = np.stack([cub.astype('f4'), np.round(s['arcilla'] / 5) * 5, np.round(s['arena'] / 5) * 5, np.round(s['cc'] / .02) * .02, np.round(s['pm'] / .02) * .02, np.round(s['da'] / .05) * .05, np.where(kb < .001, .0005, np.round(kb / .006) * .006 + .002)], -1)[val]
        u, inv = np.unique(np.round(cols, 4), axis=0, return_inverse=True)
        cu, arc, are, cc, pm, da, kbu = u.astype('f8').T
        raiz = np.array([W.CUBIERTA[int(x)][2] for x in cu]) * 1000
        por = np.clip(1 - da / 2.65, cc + .03, .85)
        taw, smax = np.maximum(cc - pm, .03) * raiz, np.maximum(por - pm, .06) * raiz
        gmax = np.maximum(por - cc, .03) * W.FONDO_M * 1000
        cn = np.array([W.CUBIERTA[int(x)][0][int(q)] for x, q in zip(cu, W.grupo(arc))], 'f8')
        self.tr.etapa(self.tr.texto.split(':')[0] + i18n(': simulando {0} días en {1} clases de terreno', len(c["fecha"]), len(u)))
        r = W.simular(c['PRECTOTCORR'], e0, cn, [W.CUBIERTA[int(x)][1] for x in cu], taw, smax, gmax, W.ksat_mm_dia(are, arc), kbu)
        q = W.resumen(r, taw, smax)
        if np.abs(q['cierre']).max() > 1:
            raise RuntimeError(i18n('El balance de agua no cerró: revisa los datos de entrada.'))
        den = self.dentro(rej, rasterio.windows.Window(0, 0, rej.w, rej.h))[val]
        w = np.bincount(inv.ravel(), weights=den if den.any() else None, minlength=len(u)).astype('f8')
        w /= w.sum()
        mapa = {}
        for n in ('escurre', 'subterranea', 'evapora', 'encharcado'):
            a = np.full(val.shape, np.nan, 'f4')
            a[val] = q[n][inv.ravel()]
            mapa[n] = a
        fechas = c['fecha'][365:]
        hum = (r['suelo'] / smax) @ w
        ref = c['GWETROOT'][365:]
        ok = np.isfinite(ref)
        meses = {}
        serie = {i18n('lluvia'): r['lluvia'], i18n('evapotranspiración'): r['evapora'] @ w, i18n('escurrimiento'): r['escurre'] @ w, i18n('salida subterránea'): r['subterranea'] @ w}
        for i, f in enumerate(fechas):
            m = meses.setdefault(f[:7], [0.0] * 4)
            for j, x in enumerate(serie.values()):
                m[j] += float(x[i])
        self.dems[k] = {'mapa': mapa, 'meses': meses, 'columnas': list(serie), 'periodo': i18n('{0} a {1}', fechas[0], fechas[-1]), 'media': {n: float(q[n] @ w) for n in ('escurre', 'subterranea', 'evapora', 'encharcado')}, 'lluvia': float(q['lluvia']), 'cierre': float(np.abs(q['cierre']).max()),
                        'r': float(np.corrcoef(hum[ok], ref[ok])[0, 1]) if ok.sum() > 30 else float('nan'), 'sesgo': float((hum[ok] - ref[ok]).mean()) if ok.any() else float('nan'), 'falta': s['falta']}
        return self.dems[k]

    def _mapa(self, rej, base, a, nombre, paleta, unidad, dec, texto, *, fecha='', rango=None, nota=''):
        self.valores = base / 'valores.tif'
        with rasterio.open(self.valores, 'w', **rej.perfil(1, 'float32', float('nan'))) as d:
            d.write(a.astype('f4'), 1)
        return self.acabar(nombre, rej, paleta, unidad, dec, texto, fecha=fecha, rango=rango, nota=nota)

    def _csv(self, ext, cab, filas):
        ruta = self.color.parent / ext.strip('_.').replace('.', '_')
        with open(ruta, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(cab)
            w.writerows(filas)
        self.anexos[ext] = ruta

    def _p_balance(self, rej, base, clave, nombre, paleta, unidad, texto):
        b = self._balance(rej)
        s = self._mapa(rej, base, b['mapa'][clave], nombre, paleta, unidad, 0, texto + i18n(' Modelo sin calibrar con pozos ni aforos; no incluye desbordes de ríos ni mareas.'), fecha=b['periodo'], nota=i18n('Clima NASA POWER de unos 50 km; suelo SoilGrids de 250 m.'))
        s.stats |= {i18n('lluvia (mm/año)'): round(b['lluvia']), i18n('evapotranspiración (mm/año)'): round(b['media']['evapora']), i18n('escurrimiento (mm/año)'): round(b['media']['escurre']), i18n('salida subterránea (mm/año)'): round(b['media']['subterranea']), i18n('días encharcados al año'): round(b['media']['encharcado']),
                    i18n('error de cierre (mm)'): round(b['cierre'], 3), i18n('correlación con humedad MERRA-2'): round(b['r'], 2), i18n('sesgo contra MERRA-2'): round(b['sesgo'], 2), i18n('suelo sin dato, rellenado (%)'): round(b['falta'], 1)}
        self._csv('_monthly.csv', [i18n('mes'), *(f'{x} (mm)' for x in b['columnas'])], [[m, *(round(x, 1) for x in q)] for m, q in sorted(b['meses'].items())])
        return s

    def p_recarga(self, rej, base):
        return self._p_balance(rej, base, 'subterranea', i18n('Salida por el subsuelo'), 'azules', i18n('mm/año'), i18n('Agua que deja el terreno por abajo o de lado, hacia ríos y acuífero.'))

    def p_escurre(self, rej, base):
        return self._p_balance(rej, base, 'escurre', i18n('Escurrimiento'), 'azules', i18n('mm/año'), i18n('Lluvia que no entra al suelo o que ya no cabe en él.'))

    def p_encharca(self, rej, base):
        return self._p_balance(rej, base, 'encharcado', i18n('Días encharcados'), 'azules', i18n('días/año'), i18n('Días con la zona de raíces casi saturada por la lluvia.'))

    # ------------------------------------------------------------ aptitud y riesgo
    def _insumos(self, rej):
        s, b = self._suelos(rej), self._balance(rej)
        z, pend, _ = self._terreno(rej)
        k = ('chelsa', rej.w, rej.h)
        if k not in self.dems:
            v = rasterio.windows.Window(0, 0, rej.w, rej.h)
            self.dems[k] = F.chelsa(rej, v, 'bio12'), F.chelsa(rej, v, 'bio1')
        ll, t = self.dems[k]
        enc = b['mapa']['encharcado']
        return dict(ph=s['ph_sup'], lluvia=ll, temp=t, pend=100 * np.tan(np.radians(pend)), encharcado=enc, carbono=s['co_sup'], arcilla=s['arcilla'], arena=s['arena']), b['periodo']

    def _media(self, rej, a):
        d = self.dentro(rej, rasterio.windows.Window(0, 0, rej.w, rej.h)) & np.isfinite(a)
        return float(a[d].mean()) if d.any() else float('nan')

    def p_apt_cultivo(self, rej, base):
        x, per = self._insumos(rej)
        filas, mapas = [], {}
        for n, req in T.CULTIVOS.items():
            f = T.factores(req, **x)
            mapas[n] = T.puntaje(f)
            medias = {q: self._media(rej, a) for q, a in f.items()}
            filas.append([n, round(self._media(rej, mapas[n]), 1), _peor(medias), *(round(100 * v) for v in medias.values())])
        filas.sort(key=lambda q: -q[1] if q[1] == q[1] else 1)
        cual = self.o.get('cultivo')
        cual = cual if cual in mapas else filas[0][0]
        s = self._mapa(rej, base, mapas[cual], i18n('Aptitud para {0}', i18n(cual).lower()), 'vegetacion', i18n('de 100'), 0, i18n('Aptitud para {0}. Mejores de {1} cultivos en el área: {2}. Lo que más limita a {3}: {4}.', i18n(cual).lower(), len(filas), ', '.join(f'{i18n(q[0]).lower()} ({q[1]:.0f})' for q in filas[:4]), i18n(cual).lower(), next(q[2] for q in filas if q[0] == cual)) + AVISO, fecha=per, rango=[0, 100], nota=i18n('100 es ideal. Peor factor por media geométrica.'))
        s.titulo = i18n('Aptitud para {0}', i18n(cual).lower())
        s.stats |= {i18n('{0} (de 100)', i18n(q[0])): q[1] for q in filas}
        self._csv('_crops.csv', [i18n('cultivo'), i18n('aptitud (0 a 100)'), i18n('lo que más limita'), *T.factores(T.GANADO, **x)], [[i18n(q[0]), *q[1:]] for q in filas])
        return s

    def p_apt_ganado(self, rej, base):
        x, per = self._insumos(rej)
        f = T.factores(T.GANADO, **x)
        medias = {q: self._media(rej, a) for q, a in f.items()}
        s = self._mapa(rej, base, T.puntaje(f), i18n('Aptitud para pastoreo'), 'vegetacion', i18n('de 100'), 0, i18n('Aptitud para ganado en pastoreo. Lo que más limita: {0}. No mide el pasto disponible ni la carga animal.', _peor(medias)) + AVISO, fecha=per, rango=[0, 100], nota=i18n('100 es ideal. Peor factor por media geométrica.'))
        s.stats |= {f'{q} (%)': round(100 * v) for q, v in medias.items()}
        return s

    def p_cimentar(self, rej, base):
        s_, b = self._suelos(rej), self._balance(rej)
        z, pend, _ = self._terreno(rej)
        t, partes = T.cimentacion(s_['arcilla_hondo'], s_['co_hondo'], s_['da_hondo'], b['mapa']['encharcado'], pend, z)
        medias = {q: self._media(rej, a) for q, a in partes.items()}
        s = self._mapa(rej, base, t, i18n('Dificultad para cimentar'), 'inferno', i18n('de 100'), 0, i18n('Más alto es más difícil y caro construir. Lo que más pesa: {0}. Hace falta un estudio de mecánica de suelos antes de proyectar.', max(medias, key=medias.get)), fecha=b['periodo'], rango=[0, 100], nota=i18n('Suelo a 60-100 cm; no ve más abajo.'))
        s.stats |= {i18n('{0} (aporte)', q): round(v, 2) for q, v in medias.items()}
        return s

    def p_contamina(self, rej, base):
        from . import ductos as D
        from . import infra as I
        self.tr.etapa(i18n('Exposición a contaminación: buscando fuentes'))
        lejos = 3000.0
        geo = box(*rej.caja)
        sel = {k: [] for k in T.FOCOS}
        formas = {k: [] for k in T.FOCOS}
        for q in I.en_area(geo, {'tipos': sel}, [lejos]):
            formas[q['cat']].append(q['geom'])
        lineas, avisos = D.reunir(geo, lejos)
        formas['ductos'] = [q['geom'] for q in lineas if q['error_m'] <= 200 and q['sustancia'] != 'Agua']
        m = math.ceil(lejos / rej.res)
        g = Rejilla(rej.oeste - m * rej.px, rej.sur - m * rej.py, rej.este + m * rej.px, rej.norte + m * rej.py, rej.res, rej.w + 2 * m, rej.h + 2 * m)
        dist, cuenta = {}, {}
        paso = float(np.mean(g.dy)), float(np.mean(g.dx))
        for k, fs in formas.items():
            if fs:
                a = rasterize([(mapping(x), 1) for x in fs], (g.h, g.w), transform=g.transform, all_touched=True, dtype='u1')
                if a.any():
                    dist[k] = distance_transform_edt(a == 0, sampling=paso)[m:m + rej.h, m:m + rej.w]
                    cuenta[k] = len(fs)
        arena = self._suelos(rej)['arena']
        t = T.exposicion(dist, arena) if dist else np.zeros((rej.h, rej.w), 'f4')
        s = self._mapa(rej, base, np.broadcast_to(t, arena.shape), i18n('Exposición a contaminación'), 'inferno', i18n('de 100'), 0, i18n('Cercanía a posibles fuentes registradas, con más peso donde el suelo es arenoso. No detecta contaminación: para saberlo hay que muestrear suelo y agua. Donde falta una fuente en los registros, el mapa la ignora.') + (' ' + ' '.join(avisos) if avisos else ''), rango=[0, 100],
                       fecha=i18n('corte del {0}', I.catalogo()['corte']), nota=i18n('Fuentes a 3 km o menos.'))
        s.stats |= {i18n('fuentes: {0}', i18n(I.CATEGORIAS[k][0]).lower()): n for k, n in cuenta.items()}
        return s

    # ------------------------------------------------------------ ductos
    def p_ductos(self, rej, base):
        from . import ductos as D
        z, g, _ = self._dem_total(rej)
        self.tr.etapa(i18n('Ductos: reuniendo las tres fuentes'))
        filas, avisos = D.reunir(self.geom, 5000)
        if not filas:
            raise RuntimeError(i18n('Ninguna fuente registra ductos a 5 km o menos. Eso significa sin datos, no que no haya. ') + ' '.join(avisos))
        img, k = self._lienzo(rej, (self._sombra_total(z, g).astype('f4') * .35 + 160).astype('u1'))
        u = max(img.width, img.height) / 1800
        P = lambda co: np.c_[(np.asarray(co)[:, 0] - rej.oeste) / rej.px * k, (rej.norte - np.asarray(co)[:, 1]) / rej.py * k]
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        c = self.geom.envelope.centroid
        from .areas import proyeccion_local, transform
        _, vuelta = proyeccion_local(c.y, c.x)
        capa = Image.new('RGBA', img.size)
        dc = ImageDraw.Draw(capa)
        lineas = []
        zona = box(*rej.caja)
        vistos = [f for f in filas if f['error_m'] <= 200 and f['geom'].intersects(zona)]
        for f in sorted(vistos, key=lambda f: -f['error_m']):
            tinta = rgb(D.COLORES[f['sustancia']])
            b = transform(vuelta, f['local'].buffer(f['error_m']))
            for q in getattr(b, 'geoms', [b]):
                dc.polygon([tuple(x) for x in P(q.exterior.coords)], fill=(*tinta, 45))
            for q in getattr(f['geom'], 'geoms', [f['geom']]):
                lineas.append((P(q.coords), (3.2 if f['error_m'] <= 15 else 1.8) * u, (*tinta, 255)))
        img.paste(capa.convert('RGB'), (0, 0), capa.getchannel('A'))
        for q in getattr(self.geom, 'geoms', [self.geom]):
            lineas.append((P(q.exterior.coords), 2.2 * u, (16, 18, 16, 255)))
        trazar(img, lineas)
        self._guardar_dibujo(rej, img)
        self.anexos['_pipelines.csv'] = base / 'd.csv'
        D.a_csv(self.anexos['_pipelines.csv'], filas)
        self._geojson('_pipelines.geojson', [(mapping(f['geom']), {q: f.get(q) for q in D.COLUMNAS}) for f in filas])
        dentro = [f for f in filas if f['largo_dentro_m']]
        usados = sorted({f['sustancia'] for f in vistos})
        texto = i18n('{0} trazos cruzan el área y {1} están a 5 km o menos. La franja es el error de cada fuente. El mismo ducto puede aparecer una vez por fuente. Sirve para ubicar, no para excavar: antes de cualquier obra hay que pedir la localización al operador.', len(dentro), len(filas))
        if any(f['error_m'] > 200 for f in filas):
            texto += i18n(' Los trazos esquemáticos, con error de kilómetros, solo están en la tabla.')
        s = Salida_(texto=' '.join([texto, *avisos]), leyenda=[{'tipo': 'simbolos', 'items': [*((rgb(D.COLORES[q]), i18n(q), 'linea') for q in usados), ((16, 18, 16), i18n('Límite del área'), 'linea')]}], fecha=i18n('según la fuente'))
        s.stats = {i18n('trazos dentro'): len(dentro), i18n('trazos a 5 km'): len(filas), **{i18n('{0} (m dentro)', i18n(n)): round(sum(f['largo_dentro_m'] for f in dentro if f['sustancia'] == n), 1) for n in sorted({f['sustancia'] for f in dentro})}}
        return s


def _peor(medias):
    k = min(medias, key=medias.get)
    return k if medias[k] < .95 else i18n('ninguno de los factores revisados')


def Salida_(**k):
    from .productos import Salida
    return Salida(**k)
