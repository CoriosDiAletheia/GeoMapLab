"""Reporte de un área: qué hay dentro y qué hay alrededor, en los perímetros que se pidan."""
from __future__ import annotations
import base64
import html
import json
import math
import shutil
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from shapely.geometry import Point, mapping, shape

from .sistema import DIRECTO, navegador
from .idioma import actual, i18n, tipo
from . import VERSION, opentopo
from . import areas as A
from . import fuentes as F
from . import inegi
from . import infra as I
from . import relieve as R
from .lamina import LOGO, SITIO, metros
from .clima import diario
from .geologia import unidades
from .nucleo import WEB, Trabajo, carpeta_resultados, pedir_json
from .productos import COBERTURA, SUELO, Generador
from .rejilla import Rejilla

e = lambda v: html.escape(str(v if v is not None else ''))
num = lambda v, d=0: f'{v:,.{d}f}'


def sup(m2):
    return f'{num(m2 / 1e6, 2)} km²' if m2 >= 1e6 else f'{num(m2 / 1e4, 2)} ha' if m2 >= 1e4 else f'{num(m2)} m²'


def tabla(cab, filas, der=()):
    return '<table><thead><tr>' + ''.join(f'<th{" class=d" if i in der else ""}>{e(c)}</th>' for i, c in enumerate(cab)) + '</tr></thead><tbody>' + ''.join(
        '<tr>' + ''.join(f'<td{" class=d" if i in der else ""}>{e(c)}</td>' for i, c in enumerate(f)) + '</tr>' for f in filas) + '</tbody></table>'


def _malla(g, n=5):
    o, s, x, t = g.bounds
    pts = [Point(o + (x - o) * (i + .5) / n, s + (t - s) * (j + .5) / n) for i in range(n) for j in range(n)]
    d = [p for p in pts if g.contains(p)]
    return d or [g.representative_point()]


def generar(tr: Trabajo, area: dict, o: dict) -> dict:
    g = shape(area['geometria'])
    m = area['medidas']
    dist = sorted({round(float(d), 1) for d in o.get('distancias_m') or [] if float(d) > 0})
    if len(dist) > 12:
        raise ValueError(i18n('Usa hasta 12 perímetros por reporte.'))
    lat, lon = m['centro']
    dir_ = carpeta_resultados() / A.nombre_carpeta(area['nombre']) / '4_reports' / time.strftime('%Y-%m-%d_%H%M%S')
    dir_.mkdir(parents=True)
    tr.mision = 'sombra'
    secc, fuentes, res = [], [], {}
    S = lambda t, cuerpo: secc.append(f'<section><h2>{e(t)}</h2>{cuerpo}</section>')
    falla = lambda t, x: S(t, i18n('<p class=aviso>No disponible en este reporte: {0}</p>', e(x)))

    def parte(t, texto, fn, fuente=None):
        tr.etapa(texto)
        try:
            S(t, fn())
            if fuente:
                fuentes.extend(fuente)
        except (RuntimeError, ValueError, OSError, KeyError, TypeError) as x:
            falla(t, x)

    # --------------------------------------------------------- terreno
    cinco = o.get('relieve') == 'inegi5'
    ot = opentopo.codigo(o.get('relieve'))
    p = max(5 if cinco else opentopo.DATOS[ot][1] if ot else 30, math.sqrt(m['ancho_m'] * m['alto_m'] / 2.5e6))
    rej = Rejilla(*g.bounds, p)
    gen = object.__new__(Generador)
    gen.geom = g

    def leer_todo(fn, dtype='f4'):
        a = np.zeros((rej.h, rej.w), dtype)
        bl = list(rej.bloques())
        with ThreadPoolExecutor(6) as ex:
            for v, b in zip(bl, ex.map(fn, bl)):
                a[v.row_off:v.row_off + v.height, v.col_off:v.col_off + v.width] = b
                tr.revisar()
        return a
    dentro = gen.dentro(rej, rasterio.windows.Window(0, 0, rej.w, rej.h))
    if not dentro.any():
        dentro[:] = True
    peso = np.repeat(rej.dx * rej.dy, rej.w).reshape(dentro.shape)

    def terreno():
        z = leer_todo(opentopo.lector(o.get('relieve'), rej, tr))
        ok = dentro & np.isfinite(z)
        if not ok.any():
            raise RuntimeError(i18n('no hay elevación aquí'))
        pend, ori = R.pendiente_orientacion(R.con_margen(np.nan_to_num(z, nan=0)), rej.dx, rej.dy)
        q, s = z[ok], pend[ok]
        w = peso[ok]
        res['elevacion'] = [float(q.min()), float(np.average(q, weights=w)), float(q.max())]
        clases = [(i18n('Plano (0 a 3°)'), 0, 3), (i18n('Suave (3 a 8°)'), 3, 8), (i18n('Moderado (8 a 15°)'), 8, 15), (i18n('Fuerte (15 a 30°)'), 15, 30), (i18n('Escarpado (más de 30°)'), 30, 91)]
        return tabla([i18n('Medida'), i18n('Valor')], [[i18n('Altura mínima'), f'{num(q.min())} m'], [i18n('Altura media'), f'{num(np.average(q, weights=w))} m'], [i18n('Altura máxima'), f'{num(q.max())} m'], [i18n('Desnivel'), f'{num(q.max() - q.min())} m'], [i18n('Pendiente media'), f'{np.average(s, weights=w):.1f}°']], (1,)) \
            + tabla([i18n('Clase de pendiente'), i18n('Superficie'), i18n('Parte')], [[n, sup(w[(s >= a) & (s < b)].sum()), f'{100 * w[(s >= a) & (s < b)].sum() / w.sum():.1f} %'] for n, a, b in clases], (1, 2)) + i18n('<p class=nota>Leído cada {0}. {1}</p>', metros(rej.res), i18n('INEGI, 5 m: altura del terreno, sin árboles ni edificios.') if cinco else i18n(opentopo.DATOS[ot][4]) if ot else i18n('Incluye la altura de árboles y edificios.'))
    parte(i18n('Terreno'), i18n('Leyendo el relieve'), terreno, ['inegi5' if cinco else 'ot_' + ot if ot else 'cop30'])

    def cobertura():
        tr.mision = 'cobertura'
        a = leer_todo(lambda v: F.cobertura(rej, v), 'u1')
        c = np.bincount(a[dentro], weights=peso[dentro], minlength=256)
        t = c[1:].sum()
        if not t:
            raise RuntimeError(i18n('sin datos de cobertura'))
        res['cobertura'] = {COBERTURA[k][0]: round(100 * c[k] / t, 2) for k in np.argsort(-c) if k in COBERTURA and c[k]}
        barras = ''.join(f'<i style="width:{100 * c[k] / t:.2f}%;background:rgb{COBERTURA[k][1]}"></i>' for k in np.argsort(-c) if k in COBERTURA and c[k])
        return f'<div class=barra>{barras}</div>' + tabla([i18n('Cubierta'), i18n('Superficie'), i18n('Parte')], [[COBERTURA[k][0], sup(c[k]), f'{100 * c[k] / t:.1f} %'] for k in np.argsort(-c) if k in COBERTURA and c[k]], (1, 2)) + i18n('<p class=nota>ESA WorldCover 2021, muestreado cada ') + metros(rej.res) + '.</p>'
    parte(i18n('Vegetación, construcción y uso'), i18n('Leyendo la cobertura del terreno'), cobertura, ['worldcover'])

    # --------------------------------------------------------- clima y suelo
    def clima():
        tr.mision = 'temp'
        rc = Rejilla(*g.buffer(.012).bounds, max(1000, p))
        v = next(iter([rasterio.windows.Window(0, 0, rc.w, rc.h)]))
        filas, aviso = [], ''
        try:
            ll, tm = F.chelsa(rc, v, 'bio12'), F.chelsa(rc, v, 'bio1')
            filas += [[i18n('Lluvia media anual, 1981 a 2010'), f'{num(np.nanmean(ll))} mm'], [i18n('Temperatura media anual, 1981 a 2010'), f'{np.nanmean(tm):.1f} °C']]
            fuentes.append('chelsa')
        except (RuntimeError, OSError) as x:                          # sin las medias, el resto del clima sigue siendo útil
            aviso = str(x)
        fin = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 6 * 86400))
        ini = time.strftime('%Y-%m-%d', time.gmtime(time.time() - 371 * 86400))
        try:
            d = diario(lat, lon, ini, fin)
            q = {k: x[np.isfinite(x)] for k, x in d.items() if k != 'fecha'}
            filas += [[i18n('Lluvia, {0} a {1}', ini, fin), f"{num(q['PRECTOTCORR'].sum())} mm"], [i18n('Día más lluvioso de ese periodo'), f"{num(q['PRECTOTCORR'].max(), 1)} mm"], [i18n('Temperaturas extremas de ese periodo'), i18n('{0} a {1}', f"{q['T2M_MIN'].min():.1f}", f"{q['T2M_MAX'].max():.1f}") + ' °C'],
                      [i18n('Humedad del suelo, 0 a 5 cm: media'), i18n('{0} % de saturación', f"{100 * q['GWETTOP'].mean():.0f}")], [i18n('Humedad del suelo: mínima y máxima diaria'), i18n('{0} a {1} % de saturación', f"{100 * q['GWETTOP'].min():.0f}", f"{100 * q['GWETTOP'].max():.0f}")], [i18n('Humedad del aire media'), f"{q['RH2M'].mean():.0f} %"]]
            fuentes.append('power')
        except (RuntimeError, OSError, KeyError, ValueError):
            pass
        if not filas:
            raise RuntimeError(aviso or i18n('sin datos de clima'))
        return tabla([i18n('Medida'), i18n('Valor')], filas, (1,)) + (f'<p class=aviso>{e(aviso)}</p>' if aviso else '') + i18n('<p class=nota>Modelos climáticos de 1 a 50 km, no una estación en el sitio. Los datos recientes son del centro del área.</p>')
    parte(i18n('Clima y humedad'), i18n('Consultando el clima'), clima)

    def suelo():
        rs = Rejilla(*g.buffer(.004).bounds, max(250, p))
        v = rasterio.windows.Window(0, 0, rs.w, rs.h)

        def una(k):
            nom, _, prop, fac, uni, _, dec = SUELO[k]
            a = F.suelo(rs, prop, fac)(rs, v)
            return [nom, f'{np.nanmean(a):.{dec}f} {uni}'.strip(), i18n('{0} a {1}', f'{np.nanmin(a):.{dec}f}', f'{np.nanmax(a):.{dec}f}')] if np.isfinite(a).any() else [nom, i18n('sin dato'), '']
        with ThreadPoolExecutor(3) as ex:
            return tabla([i18n('Propiedad, 0 a 5 cm'), i18n('Media'), i18n('Rango en el área')], list(ex.map(una, SUELO)), (1, 2)) + i18n('<p class=nota>Modelo mundial de 250 m; no sustituye un análisis de laboratorio.</p>')
    parte(i18n('Suelo'), i18n('Consultando el suelo'), suelo, ['soilgrids'])

    def geologia():
        pts = _malla(g)

        def una(p_):
            return unidades(p_.y, p_.x)
        with ThreadPoolExecutor(5) as ex:
            r = list(ex.map(una, pts))
        c = Counter()
        for us in r:
            for u in us[:1]:                                          # la primera es la cartografía de mayor detalle
                c[(u['litologia'] or i18n('sin litología'), u['nombre'], u['edad'])] += 1
        if not c:
            raise RuntimeError(i18n('sin cartografía geológica aquí'))
        return tabla([i18n('Litología'), i18n('Unidad'), i18n('Edad'), i18n('Puntos')], [[*k, i18n('{0} de {1}', n, len(pts))] for k, n in c.most_common()], (3,)) + i18n('<p class=nota>Muestreada en {0} puntos del área. Cartografía regional de Macrostrat (CC-BY 4.0): los contactos pueden estar corridos cientos de metros.</p>', len(pts))
    parte(i18n('Geología'), i18n('Consultando la geología'), geologia)

    # --------------------------------------------------------- infraestructura
    filas = []

    def infraestructura():
        nonlocal filas
        filas = I.en_area(g, o.get('filtros') or {}, dist)
        cat = I.catalogo()
        if not filas:
            return i18n('<p>OpenStreetMap no registra elementos con estos filtros dentro del área ni a {0}. Eso significa que no hay datos, no que no haya nada.</p>', metros(dist[-1]) if dist else '0 m')
        I.a_csv(dir_ / 'infrastructure.csv', filas)
        I.a_geojson(dir_ / 'infrastructure.geojson', filas)
        lim = [0, *dist]
        nombres = [i18n('Dentro del área')] + [i18n('De {0} a {1}', metros(a) if a else "0", metros(b)) for a, b in zip(lim, lim[1:])]
        t = ''
        for i, n in enumerate(nombres):
            f = [x for x in filas if x['anillo'] == i]
            t += i18n('<h3>{0}: {1} elementos</h3>', e(n), num(len(f)))
            if not f:
                t += i18n('<p class=nota>Sin elementos registrados.</p>')
                continue
            ag = defaultdict(lambda: [0, 0.0, 0.0])
            for x in f:
                q = ag[(i18n(I.CATEGORIAS[x['cat']][0]), tipo(x['cat'], x['tipo']))]
                q[0] += 1
                q[1] += (x['largo_dentro_m'] if i == 0 else x['largo_m']) or 0
                q[2] += (x['area_dentro_m2'] if i == 0 else x['area_m2']) or 0
            t += tabla([i18n('Categoría'), i18n('Tipo'), i18n('Cantidad'), i18n('Largo'), i18n('Superficie')], [[*k, num(v[0]), f'{num(v[1] / 1000, 2)} km' if v[1] else '', sup(v[2]) if v[2] else ''] for k, v in sorted(ag.items())], (2, 3, 4))
        clave = [x for x in filas if x['cat'] in ('ductos', 'petroleo', 'electricidad', 'mineria', 'industria', 'residuos', 'drenaje') and x['tipo'] not in ('Tanque sin contenido registrado',)]
        por_tipo = Counter()
        cerca = []
        for x in clave:                                               # hasta tres de cada tipo: que lo repetido no tape lo demás
            por_tipo[x['tipo']] += 1
            if por_tipo[x['tipo']] <= 3:
                cerca.append(x)
        clave = cerca
        if clave:
            t += i18n('<h3>Lo más cercano de energía, ductos, minería e industria</h3><p class=nota>Hasta tres de cada tipo; todos están en infrastructure.csv.</p>') + tabla([i18n('Distancia'), i18n('Tipo'), i18n('Nombre'), i18n('Opera'), i18n('Editado'), i18n('Calidad')], [[i18n('dentro') if not x['distancia_m'] else metros(x['distancia_m']), tipo(x['cat'], x['tipo']) + (f" ({x['sustancia'].lower()})" if x['sustancia'] and x['sustancia'].lower() not in x['tipo'].lower() else ''), x['nombre'], x['operador'], x['fecha'], x['calidad']] for x in clave[:60]], (0,))
        pob = sorted((x for x in filas if x['cat'] == 'localidades' and x['nombre']), key=lambda x: (x['distancia_m'], -(x['poblacion'] or 0)))
        if pob:
            t += '<h3>' + i18n('Localidades') + '</h3>' + tabla([i18n('Distancia'), i18n('Nombre'), i18n('Tipo'), i18n('Población')], [[i18n('dentro') if not x['distancia_m'] else metros(x['distancia_m']), x['nombre'], tipo(x['cat'], x['tipo']), num(x['poblacion']) if x['poblacion'] else i18n('sin dato')] for x in pob[:30]], (0, 3))
        res['infraestructura'] = len(filas)
        return t + i18n('<p class=nota>OpenStreetMap, corte del {0}. Lo cartografían voluntarios: hay huecos, sobre todo en ductos y drenaje. Donde no aparece nada significa «sin datos». Las posiciones son aproximadas y no sirven para excavar ni perforar. Calidad A: tiene nombre u operador y se editó en los últimos 5 años; B: cumple una; C: ninguna. Los largos y superficies de dentro están recortados al área; en los perímetros son del elemento completo. La lista completa está en infrastructure.csv.</p>', cat['corte'])
    parte(i18n('Infraestructura dentro y alrededor'), i18n('Buscando infraestructura dentro y alrededor'), infraestructura, ['osm'])

    def sismos():
        km = max(50, (dist[-1] if dist else 0) / 1000 + max(m['ancho_m'], m['alto_m']) / 2000)
        d = pedir_json('https://earthquake.usgs.gov/fdsnws/event/1/query', params={'format': 'geojson', 'latitude': lat, 'longitude': lon, 'maxradiuskm': min(km, 500), 'minmagnitude': 4, 'starttime': '1970-01-01', 'orderby': 'magnitude', 'limit': 500})['features']
        if not d:
            return i18n('<p>Sin sismos de magnitud 4 o más a {0} km desde 1970.</p>', num(km))
        return i18n('<p>{0}{1} sismos de magnitud 4 o más a {2} km del centro desde 1970. Los mayores:</p>', len(d), i18n(' o más') if len(d) == 500 else '', num(km)) + tabla([i18n('Magnitud'), i18n('Lugar'), i18n('Fecha'), i18n('Profundidad'), i18n('Distancia')], [
            [f"{x['properties']['mag']:.1f}", x['properties']['place'], time.strftime('%Y-%m-%d', time.gmtime(x['properties']['time'] / 1000)) if x['properties']['time'] >= 0 else '', f"{x['geometry']['coordinates'][2]:.0f} km", f"{A.GEOD.inv(lon, lat, *x['geometry']['coordinates'][:2])[2] / 1000:.0f} km"] for x in d[:12]], (0, 3, 4)) + i18n('<p class=nota>USGS ComCat, dominio público.</p>')
    parte(i18n('Sismos'), i18n('Consultando sismos'), sismos)

    # --------------------------------------------------------- mapas ya generados
    tr.etapa(i18n('Componiendo el reporte'))
    ind = dir_.parent.parent / '3_data' / 'index.json'
    if o.get('mapas', True) and ind.exists():
        vistos, t = set(), ''
        for r in json.loads(ind.read_text(encoding='utf-8')):
            v = dir_.parent.parent / (r.get('vista') or 'nada')
            if r['clave'] in vistos or not v.exists() or len(vistos) >= 16:
                continue
            vistos.add(r['clave'])
            t += i18n('<figure><img src="data:image/png;base64,{0}"><figcaption><b>{1}</b> {2} Lámina completa: 2_sheets/{3}.png</figcaption></figure>', base64.b64encode(v.read_bytes()).decode(), e(r['titulo']), e(r['texto']), e(r['nombre']))
            fuentes.extend(r['fuentes'])
        if t:
            S(i18n('Mapas'), f'<div class=mapas>{t}</div>')
    f_ = [F.FUENTES[k] for k in dict.fromkeys(fuentes)]
    S(i18n('Fuentes y alcance'), tabla([i18n('Fuente'), i18n('Licencia')], f_) + i18n('<p>Este reporte reúne datos públicos obtenidos a distancia. No sustituye el levantamiento en sitio, el muestreo ni el criterio de un profesional responsable.</p>'))

    (dir_ / 'area.geojson').write_text(json.dumps({'type': 'Feature', 'geometry': mapping(g), 'properties': {'nombre': area['nombre'], 'notas': area['notas']}}, ensure_ascii=False), encoding='utf-8')
    polis = ''.join('<Polygon>' + ''.join(f"<{b}><LinearRing><coordinates>{' '.join(f'{x:.7f},{y:.7f}' for x, y in a.coords)}</coordinates></LinearRing></{b}>" for b, a in [('outerBoundaryIs', q.exterior), *(('innerBoundaryIs', i) for i in q.interiors)]) + '</Polygon>'
                    for q in (g.geoms if g.geom_type == 'MultiPolygon' else [g]))
    (dir_ / 'area.kml').write_text(f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>{e(area["nombre"])}</name><MultiGeometry>{polis}</MultiGeometry></Placemark></Document></kml>', encoding='utf-8')
    letras = ''.join(f"@font-face{{font-family:{n};font-weight:{w};src:url(data:font/ttf;base64,{base64.b64encode((WEB / 'fonts' / a).read_bytes()).decode()})}}" for n, w, a in (
        ('Titulos', 600, 'big-shoulders-display-600.ttf'), ('Titulos', 800, 'big-shoulders-display-800.ttf'), ('Texto', 400, 'inter-400.ttf'), ('Texto', 600, 'inter-600.ttf'), ('Mono', 400, 'ibm-plex-mono-400.ttf')))
    marca = '<svg viewBox="0 0 154.8 580.9">' + ''.join(f'<polygon points="{x}"/>' for x in LOGO) + '</svg>'
    fig = A.proyeccion_local(lat, lon)[0]
    c = A.transform(fig, g)
    x0, y0, x1, y1 = c.bounds
    b = max(x1 - x0, y1 - y0) * .04
    camino = ' '.join('M' + ' L'.join(f'{x:.1f},{-y:.1f}' for x, y in a.coords) + 'Z' for q in (c.geoms if c.geom_type == 'MultiPolygon' else [c]) for a in (q.exterior, *q.interiors))
    silueta = f'<svg class=silueta viewBox="{x0 - b:.1f} {-y1 - b:.1f} {x1 - x0 + 2 * b:.1f} {y1 - y0 + 2 * b:.1f}"><path d="{camino}" vector-effect="non-scaling-stroke" fill-rule="evenodd"/></svg>'
    medidas = tabla([i18n('Medida'), i18n('Valor')], [[i18n('Superficie'), f"{sup(m['area_m2'])} ({num(m['area_m2'] / 1e4, 2)} ha)"], [i18n('Perímetro'), metros(m['perimetro_m'])], [i18n('Ancho y alto'), f"{metros(m['ancho_m'])} × {metros(m['alto_m'])}"], [i18n('Centro'), f'{lat:.6f}, {lon:.6f}'],
                                          [i18n('Extremos'), i18n('latitud {0} a {1}; longitud {2} a {3}', f"{m['caja'][1]:.6f}", f"{m['caja'][3]:.6f}", f"{m['caja'][0]:.6f}", f"{m['caja'][2]:.6f}")], [i18n('Perímetros revisados'), ', '.join(metros(d) for d in dist) or i18n('ninguno')]])
    doc = f'''<!doctype html><html lang="{actual()}"><meta charset="utf-8"><title>{e(i18n("{0}: reporte de área", area["nombre"]))}</title><style>{letras}
@page{{size:Letter;margin:18mm 16mm}}*{{box-sizing:border-box}}body{{margin:0 auto;max-width:900px;padding:32px 24px;background:#fff;color:#101210;font:400 10.5pt/1.5 Texto,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
header{{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #1f4b35;padding-bottom:12px}}.marca{{display:flex;gap:10px;align-items:center}}.marca svg{{height:44px;width:12px;fill:#101210}}.marca b{{display:block;font:600 19pt/1 Titulos;letter-spacing:.3em}}.marca span{{font:600 8pt Titulos;letter-spacing:.3em;color:#1f4b35}}
h1{{font:800 40pt/1 Titulos;margin:26px 0 4px;overflow-wrap:anywhere}}.sub{{font:400 10pt Mono;color:#5b6058}}.inicio{{display:grid;grid-template-columns:1.4fr 1fr;gap:28px;align-items:center;margin-top:18px}}.silueta{{width:100%;max-height:260px}}.silueta path{{fill:#e1e9e2;stroke:#1f4b35;stroke-width:2}}
h2{{font:800 20pt/1.1 Titulos;color:#1f4b35;margin:30px 0 8px;break-after:avoid}}h3{{font:600 13pt Titulos;margin:18px 0 6px;break-after:avoid}}table{{width:100%;border-collapse:collapse;margin:8px 0 12px;font-size:9pt}}th{{text-align:left;border-bottom:1.5px solid #101210;padding:4px 10px 4px 0;font-weight:600}}td{{border-bottom:1px solid #dcdcd6;padding:4px 10px 4px 0;vertical-align:top;overflow-wrap:anywhere}}tr{{break-inside:avoid}}.d{{text-align:right;font-variant-numeric:tabular-nums;padding-right:14px}}
.nota{{color:#5b6058;font-size:8.5pt}}.aviso{{border:1px solid #c9a24b;padding:8px 12px}}.barra{{display:flex;height:16px;margin:10px 0}}.barra i{{display:block}}.mapas{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px}}figure{{margin:0;break-inside:avoid}}figure img{{width:100%;max-height:250px;object-fit:contain;background:#ece9e1}}figcaption{{overflow-wrap:anywhere;font-size:8.5pt;color:#5b6058}}figcaption b{{display:block;color:#101210}}</style>
<header><div class=marca>{marca}<div><b>INTEGRITY</b><span>RESEARCH PROGRAM</span></div></div><div class=sub>GeoMapLab {VERSION}<br>{time.strftime("%Y-%m-%d %H:%M")}</div></header><h1>{e(area["nombre"])}</h1><div class=sub>{i18n("Reporte de área")} · {lat:.5f}, {lon:.5f}</div>{f"<p>{e(area['notas'])}</p>" if area["notas"] else ""}
<div class=inicio><div>{medidas}</div>{silueta}</div>{"".join(secc)}<p class=nota>Integrity Research Program · {SITIO}</p></html>'''
    ruta = dir_ / 'report.html'
    ruta.write_text(doc, encoding='utf-8')
    pdf = dir_ / 'report.pdf'
    tr.etapa(i18n('Guardando el PDF'))
    nav = navegador()
    if nav:
        perfil = Path(tempfile.mkdtemp(prefix='gml_'))
        try:
            subprocess.run([str(nav), '--headless=new', '--disable-gpu', '--no-first-run', f'--user-data-dir={perfil}', '--no-pdf-header-footer', f'--print-to-pdf={pdf}', ruta.as_uri()], timeout=120, capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **DIRECTO)
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            shutil.rmtree(perfil, ignore_errors=True)
    raiz = carpeta_resultados()
    return {'area': area['id'], 'carpeta': str(dir_), 'html': ruta.relative_to(raiz).as_posix(), 'pdf': pdf.relative_to(raiz).as_posix() if pdf.exists() else None, 'elementos': len(filas), 'resumen': res}
