"""Estudios de la versión 1.3: cambio entre fechas, áreas quemadas, deslizamientos, erosión, sol, vista, ruta y presas."""
from __future__ import annotations
import math
import threading
import time
from datetime import date, timedelta

import numpy as np
import rasterio
from rasterio.features import shapes
from rasterio.windows import Window
from scipy.ndimage import gaussian_filter
from shapely.geometry import shape

from .idioma import i18n
from . import clima as K
from . import fuentes as F
from . import relieve as R
from . import terreno as T
from .catalogo import metros
from .dibujo import colorear, rotulo, trazar

CAMBIO = {1: ('Perdió vegetación', (196, 78, 38)), 2: ('Ganó vegetación', (44, 132, 78)), 3: ('Agua nueva', (28, 104, 190)), 4: ('Agua que ya no está', (214, 176, 92)), 5: ('Más superficie construida o suelo descubierto', (140, 70, 150)), 6: ('Sin cambio claro', (226, 224, 216))}
QUEMA = {1: ('Rebrote o reverdecimiento', (90, 160, 90)), 2: ('Sin quemar', (226, 224, 216)), 3: ('Severidad baja', (250, 214, 110)), 4: ('Severidad moderada baja', (244, 160, 60)), 5: ('Severidad moderada alta', (222, 90, 40)), 6: ('Severidad alta', (128, 20, 40))}
AVISO = i18n(' Índice orientativo con reglas generales: no sustituye el estudio de un profesional.')


def _dia(v, nombre):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        raise ValueError(i18n('La fecha «{0}» no es válida.', nombre)) from None


class Estudios:
    """Se mezcla con Generador, igual que Extra."""

    # ------------------------------------------------------------ mapas de clases
    def _clases(self, rej, base, fn, tabla, titulo, texto, extra=(), fecha='', ignorar=()):
        """Pinta y mide un mapa de categorías bloque por bloque. fn(ventana) -> clase de 0 (sin dato) a 255."""
        from .productos import Salida, por_bloques
        self.valores = base / 'valores.tif'
        por_bloques(self.tr, rej, self.valores, 1, 'uint8', 0, fn, hilos=4, mb=160)
        tab, sup, cerrojo = np.zeros((256, 4), 'u1'), np.zeros(256), threading.Lock()
        for k, (_, c) in tabla.items():
            tab[k] = (*c, 255)
        with rasterio.open(self.valores) as src:
            def pinta(v):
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
            por_bloques(self.tr, rej, self.color, 4, 'uint8', None, pinta)
        tot = sup[1:].sum()
        if not tot:
            raise RuntimeError(i18n('No quedaron píxeles útiles: todo está cubierto por nubes, vegetación o sin dato. Prueba otras fechas.'))
        ha = {k: sup[k] / 1e4 for k in tabla}
        s = Salida(titulo, texto(ha, tot / 1e4), [{'tipo': 'simbolos', 'items': [(c, f'{i18n(n)}: {ha[k]:,.1f} ha · {1e6 * ha[k] / tot:.1f} %', 'area') for k, (n, c) in tabla.items() if ha[k] > 0]}], fecha, extra)
        s.stats = {i18n('{0} (ha)', i18n(n)): round(ha[k], 2) for k, (n, _) in tabla.items() if k not in ignorar} | {i18n('sin dato (%)'): round(100 * sup[0] / max(sup.sum(), 1), 1)}
        return s

    def _dos_fechas(self, rej, antes, despues, nombre):
        """Dos juegos de tomas de Sentinel-2, cada uno con la mediana de lo despejado."""
        r = []
        for (ini, fin), cual in ((antes, i18n('antes')), (despues, i18n('después'))):
            self.tr.etapa(i18n('{0}: buscando tomas de {1}', nombre, cual))
            try:
                r.append(F.escenas_s2(rej, {**self.o, 'desde': ini.isoformat(), 'hasta': fin.isoformat(), 'metodo': 'mediana', 'nubes': self.o.get('nubes') or 40}))
            except RuntimeError as e:
                raise RuntimeError(i18n('{0} ({1} a {2}): {3}', cual.capitalize(), ini, fin, e)) from None
        self.tr.satelite = 'SENTINEL-2'
        return r

    def p_cambio(self, rej, base):
        nombre = i18n('Cambio entre fechas')
        hasta = _dia(self.o['hasta'], i18n('Hasta')) if self.o.get('hasta') else date.today()
        desde = _dia(self.o['desde'], i18n('Desde')) if self.o.get('desde') else hasta - timedelta(365)
        if self.o.get('c_desde') and self.o.get('c_hasta'):
            a, b = _dia(self.o['c_desde'], i18n('Antes, desde')), _dia(self.o['c_hasta'], i18n('Antes, hasta'))
        else:                                                         # los mismos meses, tres años antes: así no se confunde con la temporada
            a, b = desde - timedelta(1096), hasta - timedelta(1096)
        if not a < b or b > desde:
            raise ValueError(i18n('El periodo de «antes» tiene que terminar antes de que empiece el otro.'))
        if a < date(2016, 1, 1):
            raise ValueError(i18n('Sentinel-2 tiene imágenes desde 2016: elige fechas posteriores.'))
        e1, e2 = self._dos_fechas(rej, (a, b), (desde, hasta), nombre)
        self.tr.texto = i18n('{0}: comparando', nombre)
        bandas = ['green', 'red', 'nir', 'swir16']

        def fn(v):
            q = []
            for e in (e1, e2):
                d = e.bloque(rej, v, bandas, F.leer_s2, suficientes=3)
                with np.errstate(all='ignore'):
                    q.append(((d['nir'] - d['red']) / (d['nir'] + d['red']), (d['green'] - d['swir16']) / (d['green'] + d['swir16']), (d['swir16'] - d['nir']) / (d['swir16'] + d['nir']), d['nir']))
            (v1, w1, c1, o1), (v2, w2, c2, o2) = q
            r = np.full(v1.shape, 6, 'u1')
            agua1, agua2 = (w1 > .1) & (v1 < .2) & (o1 < .15), (w2 > .1) & (v2 < .2) & (o2 < .15)      # el agua absorbe el infrarrojo
            r[(v2 - v1 < -.15) & ~agua2] = 1
            r[(v2 - v1 > .15) & ~agua1] = 2
            r[(v2 - v1 < -.10) & (c2 - c1 > .12) & (v2 < .28) & (c2 > 0) & ~agua1 & ~agua2] = 5
            r[agua2 & ~agua1 & (w2 - w1 > .15)] = 3
            r[agua1 & ~agua2 & (w1 - w2 > .15)] = 4
            r[~(np.isfinite(v1) & np.isfinite(v2) & np.isfinite(w1) & np.isfinite(w2))] = 0
            return r
        s = self._clases(rej, base, fn, CAMBIO, nombre, lambda h, t: i18n('Entre {0} a {1} y {2} a {3}: perdió vegetación en {4} ha, la ganó en {5} ha y hay {6} ha con más construcción o suelo descubierto. Cada periodo es la mediana de sus tomas despejadas; la siembra y la lluvia de cada año también se notan.', a, b, desde, hasta, f'{h[1]:,.1f}', f'{h[2]:,.1f}', f'{h[5]:,.1f}'),
                         extra=[(i18n('Umbrales'), i18n('Vegetación: NDVI ±0.15. Agua: MNDWI mayor que 0.1. Construido: NDBI +0.12.'))], fecha=i18n('{0} a {1}', a, hasta), ignorar=(6,))
        if not e1.fechas or not e2.fechas:
            raise RuntimeError(i18n('Las tomas de esas fechas están cubiertas de nubes en esta zona. Amplía el periodo.'))
        s.stats |= {i18n('tomas de antes'): len(e1.fechas), i18n('tomas de después'): len(e2.fechas)}
        return s

    def p_quemadas(self, rej, base):
        nombre = i18n('Áreas quemadas')
        if not self.o.get('fecha_fuego'):
            raise ValueError(i18n('Escribe la fecha del incendio en las opciones de cálculo.'))
        f = _dia(self.o['fecha_fuego'], i18n('Fecha del incendio'))
        if f > date.today() - timedelta(6):
            raise ValueError(i18n('Hace falta al menos una imagen posterior al incendio: espera unos días.'))
        if f < date(2016, 3, 1):
            raise ValueError(i18n('Sentinel-2 tiene imágenes desde 2016: elige fechas posteriores.'))
        e1, e2 = self._dos_fechas(rej, (f - timedelta(75), f - timedelta(1)), (f + timedelta(3), min(date.today(), f + timedelta(60))), nombre)
        self.tr.texto = i18n('{0}: comparando', nombre)

        def fn(v):
            q = []
            for e in (e1, e2):
                d = e.bloque(rej, v, ['nir', 'swir22', 'green'], F.leer_s2, suficientes=2)
                with np.errstate(all='ignore'):
                    q.append(((d['nir'] - d['swir22']) / (d['nir'] + d['swir22']), (d['green'] - d['nir']) / (d['green'] + d['nir'])))
            (n1, a1), (n2, a2) = q
            x = n1 - n2
            r = np.digitize(np.nan_to_num(x), [-.1, .1, .27, .44, .66]).astype('u1') + 1
            r[(a1 > .1) | (a2 > .1)] = 2                              # el agua cambia de brillo sin que nada se queme
            r[~np.isfinite(x)] = 0
            return r
        s = self._clases(rej, base, fn, QUEMA, nombre, lambda h, t: i18n('Incendio del {0}: {1} ha con daño claro (severidad moderada o alta).', f, f'{h[4] + h[5] + h[6]:,.1f}') + (i18n(' Otras {0} ha salen con severidad baja: puede ser fuego ligero, pero la temporada seca y las cosechas dejan la misma señal.', f'{h[3]:,.1f}') if h[3] else '') + i18n(' Compara las tomas despejadas de los 75 días anteriores con las de los 60 posteriores. Confirma en campo o con imágenes de esos días.'),
                         extra=[(i18n('Método'), i18n('dNBR con las clases del USGS (Key y Benson, 2006)'))], fecha=i18n('{0} a {1}', f - timedelta(75), min(date.today(), f + timedelta(60))), ignorar=(2,))
        if not e1.fechas or not e2.fechas:
            raise RuntimeError(i18n('Las tomas de esas fechas están cubiertas de nubes en esta zona. Amplía el periodo.'))
        s.stats[i18n('con daño claro (ha)')] = round(sum(s.stats[i18n('{0} (ha)', i18n(QUEMA[c][0]))] for c in (4, 5, 6)), 2)
        return s

    # ------------------------------------------------------------ laderas y suelo
    def _parte(self, rej, a, corte):
        """Porcentaje del área que pasa de un valor."""
        d = self.dentro(rej, Window(0, 0, rej.w, rej.h)) & np.isfinite(a)
        return 100 * float((a[d] > corte).mean()) if d.any() else 0.0

    def _lluvia(self, rej):
        k = ('bio12', rej.w, rej.h)
        if k not in self.dems:
            self.tr.texto = self.tr.texto.split(':')[0] + i18n(': leyendo la lluvia anual')
            self.dems[k] = F.chelsa(rej, Window(0, 0, rej.w, rej.h), 'bio12')
        return self.dems[k]

    def p_deslave(self, rej, base):
        z, pend, cub = self._terreno(rej)
        s_ = self._suelos(rej)
        zz, g, m, rec, orden, acum = self._flujo(rej)
        p2, _ = R.pendiente_orientacion(R.con_margen(zz), g.dx, g.dy)
        twi = R.humedad_topografica(acum, p2, g.dx, g.dy)[m:m + rej.h, m:m + rej.w]
        a = T.deslizamiento(pend, twi, s_['arcilla'], self._lluvia(rej), T.por_clase(cub, T.FACTOR_LADERA))
        a[~np.isfinite(z) | (cub == 80)] = np.nan
        alto, medio = self._parte(rej, a, 60), self._parte(rej, a, 35)
        s = self._mapa(rej, base, a, i18n('Susceptibilidad a deslizamientos'), 'inferno', i18n('de 100'), 0, i18n('Qué tan propicia es cada ladera para deslizarse. {0} % del área pasa de 60 y {1} % pasa de 35. No dice cuándo ni incluye fallas, sismos, cortes de camino ni deslizamientos previos.', f'{alto:.1f}', f'{medio:.1f}') + AVISO,
                       rango=[0, 100], nota=i18n('Pendiente como factor principal; lluvia 32 %, cobertura 28 %, agua que junta el relieve 22 % y arcilla 18 % del resto.'))
        s.stats |= {i18n('área arriba de 60 (%)'): round(alto, 1), i18n('área arriba de 35 (%)'): round(medio, 1)}
        return s

    def p_erosion(self, rej, base):
        z, pend, cub = self._terreno(rej)
        s_, ll = self._suelos(rej), self._lluvia(rej)
        zz, g, m, rec, orden, acum = self._flujo(rej)
        ls = T.largo_pendiente(acum[m:m + rej.h, m:m + rej.w], pend, rej.dx, rej.dy)
        r, k, c = T.erosividad(ll), T.erodabilidad(s_['arena_sup'], s_['arcilla_sup'], s_['co_sup']), T.por_clase(cub, T.FACTOR_C)
        a = (r * k * ls * c).astype('f4')
        a[~np.isfinite(z)] = np.nan
        grave = self._parte(rej, a, 50)
        s = self._mapa(rej, base, a, i18n('Pérdida de suelo'), 'calor', i18n('t/ha al año'), 1, i18n('Suelo que la lluvia puede arrancar cada año, sin obras de conservación. {0} % del área pasa de 50 t/ha al año. Estima el arranque en ladera; no cuenta cárcavas, viento ni lo que se vuelve a depositar.', f'{grave:.1f}') + AVISO,
                       rango=[0, 50], nota=i18n('RUSLE: R de Renard y Freimund, K de Williams, LS de Moore y Burch y C por tipo de cobertura; P = 1.'))
        s.stats |= {i18n('área arriba de 50 t/ha (%)'): round(grave, 1), i18n('área arriba de 10 t/ha (%)'): round(self._parte(rej, a, 10), 1), i18n('erosividad R'): round(self._media(rej, r)), i18n('erodabilidad K'): round(self._media(rej, k), 4), i18n('factor LS'): round(self._media(rej, ls), 2), i18n('factor C'): round(self._media(rej, c), 3)}
        return s

    # ------------------------------------------------------------ sol
    def p_solar(self, rej, base):
        z, g, m = self._dem_total(rej, .12)                           # con margen: los cerros de fuera también echan sombra
        pend, ori = R.pendiente_orientacion(R.con_margen(z), g.dx, g.dy)
        self.tr.etapa(i18n('Potencial solar: consultando la radiación diaria'))
        fin = int(time.strftime('%Y')) - 1
        lat, lon = (rej.sur + rej.norte) / 2, (rej.oeste + rej.este) / 2
        c = K.diario(lat, lon, f'{fin - 9}-01-01', f'{fin}-12-31')
        mes = np.array([int(f[5:7]) for f in c['fecha']])
        ghi = [float(np.nanmean(c['ALLSKY_SFC_SW_DWN'][mes == q])) for q in range(1, 13)]
        self.tr.etapa(i18n('Potencial solar: siguiendo el sol y sus sombras, mes por mes'), 12)
        a = T.solar(z, pend, ori, g.dx, g.dy, lat, ghi, self.tr.avanza)[m:m + rej.h, m:m + rej.w]
        a[~np.isfinite(z[m:m + rej.h, m:m + rej.w])] = np.nan
        plano = sum(q * d for q, d in zip(ghi, (31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31))) / 3.6
        s = self._mapa(rej, base, a, i18n('Energía solar anual'), 'inferno', i18n('kWh/m² al año'), 0, i18n('Sol que recibe al año cada m² de terreno, según su inclinación, su orientación y la sombra de los cerros. Un terreno plano sin sombras recibe aquí {0} kWh/m². Un panel de 1 m² acostado sobre la ladera daría cerca del 16 % de lo que marca el mapa. No considera árboles ni edificios cercanos.', f'{plano:,.0f}'),
                       fecha=i18n('{0} a {1}', fin - 9, fin), nota=i18n('Radiación de NASA POWER, media de 10 años, repartida por hora según Collares-Pereira y Rabl (1979).'))
        s.stats |= {i18n('terreno plano (kWh/m² al año)'): round(plano), **{i18n('radiación de {0} (kWh/m² al día)', i18n(n)): round(q / 3.6, 2) for n, q in zip(('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'), ghi)}}
        return s

    # ------------------------------------------------------------ dibujos sobre el relieve
    def _punto(self, rej, v, que):
        try:
            la, lo = float(v[0]), float(v[1])
        except (TypeError, ValueError, IndexError):
            raise ValueError(i18n('{0}: marca un punto en el mapa o escribe sus coordenadas.', que)) from None
        f, c = rej.celda(la, lo)
        if not (0 <= f < rej.h and 0 <= c < rej.w):
            raise ValueError(i18n('{0}: el punto queda fuera del área.', que))
        return int(f), int(c), la, lo

    def _marca(self, img, xy, u, tinta, texto=''):
        from PIL import ImageDraw
        d, r = ImageDraw.Draw(img), 12 * u
        d.ellipse((xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r), fill=tinta, outline=(255, 255, 255), width=max(1, round(2.5 * u)))
        if texto:
            rotulo(img, texto, (xy[0], xy[1] - 34 * u), 30 * u, 0)

    def _guarda_valores(self, rej, base, a, tipo='float32', nada=float('nan')):
        self.valores = base / 'valores.tif'
        with rasterio.open(self.valores, 'w', **rej.perfil(1, tipo, nada)) as d:
            d.write(a.astype(tipo), 1)

    def p_visual(self, rej, base):
        from PIL import Image
        from .productos import Salida
        z, g, _ = self._dem_total(rej)
        f, c, la, lo = self._punto(rej, self.o.get('mirador'), i18n('Punto de observación'))
        ojo = float(self.o.get('ojo_m') or 1.7)
        if not 0 <= ojo <= 1000:
            raise ValueError(i18n('La altura del observador va de 0 a 1,000 m.'))
        if not np.isfinite(z[f, c]):
            raise ValueError(i18n('Ahí no hay dato de relieve. Mueve el punto.'))
        self.tr.etapa(i18n('Cuenca visual: lanzando rayos'))
        v = T.visible(z.astype('f4'), f, c, ojo, float(np.mean(rej.dx)), float(np.mean(rej.dy)))
        v[~np.isfinite(z)] = 0
        den = self.dentro(rej, Window(0, 0, rej.w, rej.h)) & np.isfinite(z)
        cel = (rej.dx * rej.dy)[:, None]
        km2, tot = float((v * den * cel).sum() / 1e6), float((den * cel).sum() / 1e6)
        ff, cc = np.nonzero(v)
        lejos = float(np.hypot((ff - f) * np.mean(rej.dy), (cc - c) * np.mean(rej.dx)).max() / 1000)
        img, k = self._lienzo(rej, self._sombra_total(z, g))
        capa = Image.fromarray((v * 120).astype('u1')).resize(img.size, Image.Resampling.BILINEAR)
        img.paste((255, 170, 40), (0, 0), capa)
        u = max(img.width, img.height) / 1800
        self._marca(img, ((c + .5) * k, (f + .5) * k), u, (190, 40, 30))
        self._guardar_dibujo(rej, img)
        self._guarda_valores(rej, base, v, 'uint8', 255)
        s = Salida(texto=i18n('Desde {0}, {1}, con los ojos a {2} m del suelo, se ven {3} km²: {4} % del área. Lo más lejano a la vista está a {5} km. Considera la curvatura de la Tierra; no considera bruma, y el relieve ya trae la altura de árboles y edificios grandes. {6} por celda.', f'{la:.5f}', f'{lo:.5f}', f'{ojo:g}', f'{km2:,.2f}', f'{100 * km2 / max(tot, 1e-9):.1f}', f'{lejos:,.1f}', metros(rej.res)),
                   leyenda=[{'tipo': 'simbolos', 'items': [((255, 190, 95), i18n('Se ve desde el punto'), 'area'), ((190, 40, 30), i18n('Punto de observación'), 'punto')]}], extra=[(i18n('Método'), i18n('Rayos a todo el borde (Franklin y Ray, 1994), refracción k = 0.13'))])
        s.stats = {i18n('área visible (km²)'): round(km2, 3), i18n('área visible (%)'): round(100 * km2 / max(tot, 1e-9), 1), i18n('altura del suelo en el punto (m)'): round(float(z[f, c]), 1), i18n('altura del observador (m)'): ojo, i18n('lo más lejano visible (km)'): round(lejos, 2)}
        return s

    def p_ruta(self, rej, base):
        from .productos import Salida
        pts = (self.area.get('parametros') or {}).get('puntos') if self.area['tipo'] == 'corredor' else None
        a = self.o.get('ruta_a') or (pts and pts[0])
        b = self.o.get('ruta_b') or (pts and pts[-1])
        fa, ca, *_ = self._punto(rej, a, i18n('Inicio de la ruta'))
        fb, cb, *_ = self._punto(rej, b, i18n('Final de la ruta'))
        if (fa, ca) == (fb, cb):
            raise ValueError(i18n('El inicio y el final de la ruta son el mismo lugar.'))
        z, g, _ = self._dem_total(rej)
        cub = F.cobertura(rej, Window(0, 0, rej.w, rej.h))
        self.tr.etapa(i18n('Ruta más fácil: probando caminos'))
        peso = T.por_clase(cub, {80: 60, 90: 5, 95: 8, 10: 1.35, 50: 1.5, 70: 6}, 1.0)
        tope = float(self.o.get('ruta_pend') or 15) / 100
        if not .01 <= tope <= 1:
            raise ValueError(i18n('La pendiente máxima de la ruta va de 1 a 100 %.'))
        r = T.ruta(gaussian_filter(np.where(np.isfinite(z), z, np.nanmin(z)), 1.2) + np.where(np.isfinite(z), 0, np.nan), peso, rej.dx, rej.dy, (fa, ca), (fb, cb), suave=tope * .4, tope=tope)
        if r is None:
            raise RuntimeError(i18n('No hay paso por tierra entre esos dos puntos dentro del área.'))
        e = z[r[:, 0], r[:, 1]]
        d = np.hypot(np.diff(r[:, 0]) * np.mean(rej.dy), np.diff(r[:, 1]) * np.mean(rej.dx))
        x = np.r_[0, np.cumsum(d)]
        paso = max(100.0, 3 * rej.res)                                # la pendiente se mide por tramos: celda a celda manda el ruido del relieve
        xs = np.linspace(0, x[-1], max(2, round(x[-1] / paso) + 1))
        es = np.interp(xs, x, e)
        gr = 100 * np.abs(np.diff(es)) / np.diff(xs)
        agua = float(d[cub[r[1:, 0], r[1:, 1]] == 80].sum())
        recta = float(np.hypot((fb - fa) * np.mean(rej.dy), (cb - ca) * np.mean(rej.dx)))
        img, k = self._lienzo(rej, self._sombra_total(z, g))
        u = max(img.width, img.height) / 1800
        xy = np.c_[(r[:, 1] + .5) * k, (r[:, 0] + .5) * k]
        trazar(img, [(xy, 7 * u, (255, 255, 255, 255)), (xy, 4 * u, (200, 60, 30, 255))])
        self._marca(img, tuple(xy[0]), u, (31, 110, 70), 'A')
        self._marca(img, tuple(xy[-1]), u, (190, 40, 30), 'B')
        self._guardar_dibujo(rej, img)
        co = [[round(rej.oeste + (c_ + .5) * rej.px, 7), round(rej.norte - (f_ + .5) * rej.py, 7)] for f_, c_ in r]
        sube, baja = float(np.clip(np.diff(es), 0, None).sum()), float(-np.clip(np.diff(es), None, 0).sum())
        self._geojson('_route.geojson', [({'type': 'LineString', 'coordinates': co}, {'largo_m': round(float(x[-1]), 1), 'sube_m': round(sube), 'baja_m': round(baja), 'pendiente_max_pct': round(float(gr.max()), 1)})])
        self._csv('_route.csv', [i18n('distancia (m)'), i18n('latitud'), i18n('longitud'), i18n('elevación (m)')], [[round(float(q), 1), p[1], p[0], round(float(w), 1)] for q, p, w in zip(x, co, e)])
        s = Salida(texto=i18n('{0} km de A a B, contra {1} km en línea recta. Sube {2} m y baja {3} m; la pendiente media es de {4} % y la mayor, de {5} % en tramos de {6}.', f'{x[-1] / 1000:,.2f}', f'{recta / 1000:,.2f}', f'{sube:,.0f}', f'{baja:,.0f}', f'{gr.mean():.1f}', f'{gr.max():.1f}', metros(paso)) + (i18n(' Cruza {0} m de agua: ahí hace falta un puente o un vado.', f'{agua:,.0f}') if agua else '') + i18n(' Es un trazo preliminar: no conoce propiedad, permisos, geología ni caminos existentes.'),
                   leyenda=[{'tipo': 'simbolos', 'items': [((200, 60, 30), i18n('Ruta de menor esfuerzo'), 'linea'), ((31, 110, 70), i18n('A, inicio'), 'punto'), ((190, 40, 30), i18n('B, final'), 'punto')]}], extra=[(i18n('Criterio'), i18n('Evita pasar de {0} % de pendiente y rodea agua, humedales y bosque', f'{100 * tope:g}'))])
        s.stats = {i18n('largo (km)'): round(float(x[-1]) / 1000, 3), i18n('línea recta (km)'): round(recta / 1000, 3), i18n('sube (m)'): round(sube), i18n('baja (m)'): round(baja), i18n('pendiente media (%)'): round(float(gr.mean()), 1), i18n('pendiente máxima (%)'): round(float(gr.max()), 1), i18n('sobre agua (m)'): round(agua)}
        return s

    def p_presas(self, rej, base):
        from PIL import Image
        from .productos import Salida
        alto = float(self.o.get('presa_alto') or 8)
        if not 2 <= alto <= 60:
            raise ValueError(i18n('La altura de la cortina va de 2 a 60 m.'))
        z, g, m, rec, orden, acum = self._flujo(rej)
        tot = rej.ancho_m * rej.alto_m / 1e6
        self.tr.etapa(i18n('Sitios para presas: probando cauces'))
        sit = T.presas(z, rec, np.where(np.isfinite(z), acum, 0), g.dx, g.dy, alto, max(.05, tot * .0005), max(50.0, tot * .25), revisar=self.tr.revisar)
        sit = [s for s in sit if 0 <= s['fila'] - m < rej.h and 0 <= s['col'] - m < rej.w]
        if not sit:
            raise RuntimeError(i18n('No encontré valles que cierren con una cortina de {0} m. Prueba otra altura o una zona con más relieve.', f'{alto:g}'))
        try:
            lluvia = float(np.nanmean(self._lluvia(rej)))
        except (RuntimeError, OSError):
            lluvia = float('nan')
        corte = slice(m, m + rej.h), slice(m, m + rej.w)
        vaso = np.zeros(z.shape, 'u1')
        for n, s in enumerate(sit, 1):
            vaso.flat[s['celdas']] = n
        img, k = self._lienzo(rej, self._sombra_total(z[corte], rej))
        u = max(img.width, img.height) / 1800
        img.paste((28, 104, 190), (0, 0), Image.fromarray(((vaso[corte] > 0) * 215).astype('u1')).resize(img.size, Image.Resampling.NEAREST))
        filas, geo = [], []
        for n, s in enumerate(sit, 1):
            f, c = s['fila'] - m, s['col'] - m
            la, lo = rej.norte - (f + .5) * rej.py, rej.oeste + (c + .5) * rej.px
            entra = s['cuenca_km2'] * 1e6 * lluvia / 1000 * .12       # escurre cerca del 12 % de la lluvia en cuencas chicas y con vegetación
            self._marca(img, ((c + .5) * k, (f + .5) * k), u, (190, 40, 30), str(n))
            filas.append([n, round(la, 6), round(lo, 6), round(s['largo_m']), round(s['area_m2'] / 1e4, 2), round(s['volumen_m3']), round(s['cuerpo_m3']), round(s['rinde'], 1), round(s['cuenca_km2'], 2), round(entra) if entra == entra else ''])
            unido = [shape(q) for q, v in shapes((vaso == n).astype('u1'), mask=vaso == n, transform=g.transform) if v]
            geo += [(q.__geo_interface__, {'sitio': n, 'volumen_m3': round(s['volumen_m3']), 'cortina_m': round(s['largo_m'])}) for q in unido]
        self._guardar_dibujo(rej, img)
        self._guarda_valores(rej, base, vaso[corte], 'uint8', 0)
        self._geojson('_dams.geojson', geo)
        self._csv('_dams.csv', [i18n(q) for q in ('sitio', 'latitud', 'longitud', 'largo de cortina (m)', 'área inundada (ha)', 'volumen (m³)', 'cuerpo de la cortina (m³)', 'agua por m³ de cortina', 'cuenca (km²)', 'agua que entra al año (m³), aproximada')], filas)
        q = filas[0]
        s = Salida(texto=i18n('Los {0} mejores sitios para una cortina de {1} m. El 1 guardaría unos {2} m³ con {3} m de cortina. Con un relieve de {4} por celda y varios metros de error vertical, los volúmenes pueden fallar por la mitad o el doble: sirve para escoger dónde ir a medir. No revisa roca, permisos, caseríos ni seguridad aguas abajo.', len(sit), f'{alto:g}', f'{q[5]:,}', q[3], metros(rej.res)),
                   leyenda=[{'tipo': 'simbolos', 'items': [((28, 104, 190), i18n('Lo que se inundaría'), 'area'), ((190, 40, 30), i18n('Sitio de la cortina, del mejor al peor'), 'punto')]}], extra=[(i18n('Orden'), i18n('Agua guardada por cada m³ de cortina'))])
        s.stats = {i18n('sitios'): len(sit), i18n('altura de la cortina (m)'): alto, **{i18n('sitio {0}: volumen (m³)', r[0]): r[5] for r in filas}}
        return s
