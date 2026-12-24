"""Lámina científica: la imagen con retícula, leyenda, descripción, ficha técnica, escala, norte y créditos."""
from __future__ import annotations
import math
import struct
import zlib

import numpy as np
from PIL import Image, ImageDraw

from .idioma import i18n
from . import VERSION
from .catalogo import metros
from .dibujo import letra, tabla, trazar

MIN_ANCHO = 2400
MAX_PIXELES = 64e6                                                   # por encima, la lámina se reduce por un factor entero y lo dice
SITIO = 'coriosdialetheia.github.io/integrity-research-program'
TINTA, TENUE, ACENTO, LINEA = (16, 18, 16), (91, 96, 88), (31, 75, 53), (212, 213, 210)
LOGO = ('129 570.9 114.8 569.9 101.7 567.8 91.6 564.9 83 560.9 73.8 554.9 66.5 548.1 60.3 539.9 55.2 530 52 521.6 49.3 512 46.9 501.4 44.8 488.7 41.8 462.1 36 396.4 33.5 376.7 30.5 359.4 26.9 342.9 22.6 328.2 18.6 316.9 11 300.2 10 296.9 10.4 295.8 11.3 295.2 15.7 295.1 26.4 296.6 41.5 299.7 64.4 305.6 76 309.5 86.1 313.6 100.4 320.8 106.4 324.6 111.4 328.6 115 331.9 117.6 335.4 120.7 340.3 123.3 345.7 126 353 128.3 361.2 130.3 370.8 131.9 381.5 134.3 408.7 135.8 444.9 136.5 498.9 135.9 530.5 134.8 544 133.3 555.7 131.2 565.1',
        '25.8 10 40 11 53.1 13.1 63.2 16 71.8 20 80.9 26 88.2 32.8 94.4 41 99.6 50.8 102.8 59.3 105.5 68.9 107.9 79.6 110 92.2 113 118.5 118.8 184.6 121.3 204.2 124.3 221.6 127.9 238 132.2 252.8 136.2 264 143.8 280.8 144.8 284.1 144.4 285.1 143.5 285.8 139 285.9 128.4 284.3 113.1 281.2 90.4 275.3 78.8 271.4 68.7 267.4 61.2 263.8 54.3 260.1 48.4 256.3 43.4 252.4 39.8 249 37.2 245.6 34.1 240.6 31.5 235.2 28.8 228 26.5 219.7 24.5 210.4 22.9 199.6 20.5 172.5 19 136.6 18.3 81.8 18.9 50.5 20 37 21.5 25.3 23.6 15.9')


def miles(n):
    return f'{n:,.0f}'


def _grado(v, eje, dec):
    return f"{abs(v):.{dec}f}° {('N' if v >= 0 else 'S') if eje == 'lat' else ('E' if v >= 0 else i18n('O'))}"


def _paso_grados(span, maximo=5):
    for p in (.0002, .0005, .001, .002, .0025, .005, .01, .02, .025, .05, .1, .2, .25, .5, 1, 2, 5, 10, 20):
        if span / p <= maximo:
            return p
    return 30


def _dec(p):
    return max(0, math.ceil(-math.log10(p) - 1e-9) + (1 if '25' in str(p) else 0))


def _partir(f, texto, ancho):
    r = []
    for par in str(texto).split('\n'):
        linea = ''
        for pal in par.split():
            q = f'{linea} {pal}' if linea else pal
            if f.getlength(q) <= ancho:
                linea = q
                continue
            if linea:
                r.append(linea)
            while f.getlength(pal) > ancho and len(pal) > 1:
                k = len(pal)
                while k > 1 and f.getlength(pal[:k]) > ancho:
                    k -= 1
                r.append(pal[:k])
                pal = pal[k:]
            linea = pal
        r.append(linea)
    return r


def componer(img: Image.Image, m: dict) -> Image.Image:
    """m: titulo, codigo, texto, leyenda, fuentes [(nombre, licencia)], fecha_toma, fecha_gen, caja (o, s, e, n), res, ancho_m, alto_m, area, contorno, archivo, extra."""
    dw, dh = m.get('datos_px') or img.size
    f, red = 1, m.get('reducida') or 1                                # el gráfico limpio siempre va completo; la lámina de uno enorme, reducida
    if img.width < MIN_ANCHO:
        f = math.ceil(MIN_ANCHO / img.width)
        t = img.width * f, img.height * f
        if not m.get('suave'):
            img = img.resize(t, Image.Resampling.NEAREST)
        elif img.mode == 'RGBA':                                      # con la transparencia multiplicada para que el borde no se ensucie
            img = img.convert('RGBa').resize(t, Image.Resampling.BICUBIC).convert('RGBA')
        else:
            img = img.resize(t, Image.Resampling.BICUBIC)
    elif img.width * img.height > MAX_PIXELES:
        k = math.ceil(math.sqrt(img.width * img.height / MAX_PIXELES))
        img, red = img.resize((img.width // k, img.height // k), Image.Resampling.BOX), red * k
    W, H = img.size
    u = max(24, W / 140)
    geo = bool(m.get('caja'))
    ml = round((10 if geo else 4) * u)
    mt = round(16 * u)
    ancho = ml * 2 + W
    F = {'titulo': letra('titulo', 4.4 * u), 'sub': letra('txt', 1.6 * u), 'cab': letra('cab', 1.55 * u), 'txt': letra('txt', 1.28 * u), 'txtB': letra('txtB', 1.28 * u),
         'mono': letra('mono', 1.12 * u), 'chico': letra('txt', 1.05 * u)}
    gap = 3 * u
    cL, cD = W * .27, W * .35
    cF = W - cL - cD - 2 * gap
    desc = _partir(F['txt'], m.get('texto', ''), cD)
    lat, lon = m['centro']
    tam = f'{miles(dw)} × {miles(dh)} px' + (i18n(' (aquí ampliada ×{0}, {1})', f, i18n('suavizada') if m.get('suave') else i18n('sin suavizar')) if f > 1 else i18n(' (aquí reducida a 1/{0})', red) if red > 1 else '')
    ficha = [(i18n('Función'), f"{m['titulo']} ({m['codigo']})")]
    if m.get('area'):
        ficha.append((i18n('Área'), m['area']))
    ficha += [(i18n('Fuente'), '; '.join(x[0] for x in m['fuentes']) or '—'), (i18n('Licencia'), '; '.join(x[1] for x in m['fuentes']) or '—'),
              (i18n('Fecha de toma'), m.get('fecha_toma') or i18n('la fuente no la publica')), (i18n('Generado'), m['fecha_gen']), (i18n('Centro'), f'{lat:.6f}, {lon:.6f}')]
    if geo:
        ficha += [(i18n('Zona'), f"{m['ancho_m'] / 1000:.5g} × {m['alto_m'] / 1000:.5g} km"), (i18n('Resolución'), i18n('{0} m por píxel sobre el terreno', f"{m['res']:.{3 if m['res'] < 10 else 1}f}"))]
    ficha.append((i18n('Imagen de datos'), m.get('datos_txt') or tam))
    ficha += m.get('extra') or []
    if geo:
        ficha.append((i18n('Referencia'), i18n('WGS 84, latitud y longitud (EPSG:4326)')))
    ficha.append((i18n('Programa'), f'GeoMapLab {VERSION}'))
    eti = cF * .34
    fl = [(k, _partir(F['txt'], v, cF - eti - u)) for k, v in ficha]
    alto_f = 2.6 * u + sum(len(v) * 1.75 * u + .7 * u for _, v in fl)
    ley = m.get('leyenda') or []
    items = [(b, [(c, _partir(F['txt'], t, cL - 3.4 * u), q) for c, t, q in b['items']] if b['tipo'] != 'continua' else _partir(F['chico'], b.get('nota', ''), cL)) for b in ley]
    alto_l = 2.6 * u + sum((6 + 1.5 * len(x)) * u if b['tipo'] == 'continua' else sum(.6 + 1.7 * len(t) for _, t, _ in x) * u + 1.2 * u for b, x in items) + (0 if ley else 2 * u)
    yb = mt + H + (6 if geo else 3) * u
    alto_b = max(alto_f, alto_l, 2.6 * u + len(desc) * 1.8 * u)
    alto = round(yb + alto_b + (15 if geo else 11) * u)

    hoja = Image.new('RGB', (ancho, alto), (255, 255, 255))
    d = ImageDraw.Draw(hoja)
    T = lambda x, y, t, ft, col=TINTA, a='ls': d.text((x, y), t, font=F[ft] if isinstance(ft, str) else ft, fill=col, anchor=a)
    # encabezado: el título se encoge si choca con la marca
    ft, tt = F['titulo'], 4.4 * u
    while ft.getlength(m['titulo']) > W - 19 * u and tt > 1.6 * u:
        tt *= .93
        ft = letra('titulo', tt)
    T(ml, 6.6 * u, m['titulo'], ft)
    zona = i18n(' · zona de {0} km', f"{max(m['ancho_m'], m['alto_m']) / 1000:.4g}") if geo else ''
    sub = f"{_grado(lat, 'lat', 5)}, {_grado(lon, 'lon', 5)}{zona} · " + (m['fecha_toma'] if m['fecha_toma'].startswith(i18n('corte del {0}', '')) else (i18n('datos de {0}', m['fecha_toma']) if i18n('{0} a {1}', '', '') in m['fecha_toma'] or len(m['fecha_toma']) < 10 else i18n('toma del {0}', m['fecha_toma']) if m['fecha_toma'][:1].isdigit() else m['fecha_toma']) if m.get('fecha_toma') else i18n('generado el {0}', m['fecha_gen']))
    T(ml, 9.4 * u, sub, 'sub', TENUE)
    k = 7 * u / 580.9
    x0, y0 = ancho - ml - 15 * u, 2.6 * u
    g = 4
    logo = Image.new('L', (math.ceil(155 * k) * g, math.ceil(581 * k) * g), 0)
    for p in LOGO:
        n = [float(q) * k * g for q in p.split()]
        ImageDraw.Draw(logo).polygon(list(zip(n[::2], n[1::2])), fill=255)
    logo = logo.resize((logo.width // g, logo.height // g), Image.Resampling.BOX)
    hoja.paste(TINTA, (round(x0), round(y0)), logo)
    T(ancho - ml, 4.9 * u, 'INTEGRITY', letra('cab', 2.1 * u), TINTA, 'rs')
    T(ancho - ml, 6.6 * u, 'RESEARCH PROGRAM', letra('cab', 1.15 * u), ACENTO, 'rs')
    T(ancho - ml, 8.6 * u, f'GeoMapLab {VERSION}', 'mono', TENUE, 'rs')
    d.rectangle((ml, 11.2 * u, ancho - ml, 11.48 * u), fill=ACENTO)

    # imagen y marco
    if img.mode == 'RGBA':
        hoja.paste(img, (ml, mt), img.getchannel('A'))
    else:
        hoja.paste(img, (ml, mt))
    if geo:
        o, s, e, n = m['caja']
        px = lambda v: ml + (v - o) / (e - o) * W
        py = lambda v: mt + (n - v) / (n - s) * H
        if m.get('contorno'):
            pts = [np.array([(px(x) - ml, py(y) - mt) for x, y in a]) for a in m['contorno']]
            zona_i = hoja.crop((ml, mt, ml + W, mt + H))
            trazar(zona_i, [(p, .42 * u, (255, 255, 255, 220)) for p in pts] + [(p, .2 * u, (*ACENTO, 255)) for p in pts])
            hoja.paste(zona_i, (ml, mt))
        pLo, pLa = _paso_grados(e - o), _paso_grados(n - s)
        lons = [round(i * pLo, 8) for i in range(math.ceil(o / pLo - 1e-9), math.floor(e / pLo + 1e-9) + 1)]
        lats = [round(i * pLa, 8) for i in range(math.ceil(s / pLa - 1e-9), math.floor(n / pLa + 1e-9) + 1)]
        w1 = max(1, round(.12 * u))
        q = .9 * u
        for lo in lons:
            for la in lats:
                for col, w in (((60, 60, 60), max(1, round(.32 * u))), ((255, 255, 255), max(1, round(.13 * u)))):
                    d.line((px(lo) - q, py(la), px(lo) + q, py(la)), fill=col, width=w)
                    d.line((px(lo), py(la) - q, px(lo), py(la) + q), fill=col, width=w)
        dlo, dla = _dec(pLo), _dec(pLa)
        for v in lons:
            d.line((px(v), mt - u, px(v), mt), fill=TINTA, width=w1)
            d.line((px(v), mt + H, px(v), mt + H + u), fill=TINTA, width=w1)
            T(px(v), mt - 1.5 * u, _grado(v, 'lon', dlo), 'mono', TINTA, 'ms')
            T(px(v), mt + H + 2.6 * u, _grado(v, 'lon', dlo), 'mono', TINTA, 'ms')
        for v in lats:
            d.line((ml - u, py(v), ml, py(v)), fill=TINTA, width=w1)
            d.line((ml + W, py(v), ml + W + u, py(v)), fill=TINTA, width=w1)
            T(ml - 1.5 * u, py(v), _grado(v, 'lat', dla), 'mono', TINTA, 'rm')
            T(ml + W + 1.5 * u, py(v), _grado(v, 'lat', dla), 'mono', TINTA, 'lm')
    d.rectangle((ml, mt, ml + W, mt + H), outline=TINTA, width=max(1, round(.14 * u)))

    # columnas
    def cab(t, x, w):
        T(x, yb + 1.6 * u, t.upper(), 'cab', ACENTO)
        d.rectangle((x, yb + 2.3 * u, x + w, yb + 2.4 * u), fill=LINEA)
    cab(i18n('Leyenda'), ml, cL)
    y = yb + 4.4 * u
    if not ley:
        T(ml, y, m.get('sin_leyenda') or i18n('Color natural, sin escala de valores.'), 'txt', TENUE)
    for b, x in items:
        if b['tipo'] == 'continua':
            T(ml, y, b['nombre'] + (f" ({b['unidad']})" if b.get('unidad') else ''), 'txtB')
            by, bh, n = y + 1.1 * u, 1.7 * u, round(cL)
            barra = Image.fromarray(tabla(b['paleta'], n)[None].repeat(round(bh), 0).round().astype('u1'))
            hoja.paste(barra, (ml, round(by)))
            d.rectangle((ml, round(by), ml + n, round(by) + round(bh)), outline=TINTA, width=max(1, round(.08 * u)))
            for i in range(5):
                tx = ml + cL * i / 4
                v = b['rango'][0] + (b['rango'][1] - b['rango'][0]) * i / 4
                d.line((tx, by + bh, tx, by + bh + .6 * u), fill=TINTA, width=max(1, round(.08 * u)))
                T(tx, by + bh + 2 * u, f"{v:,.{b.get('decimales', 2)}f}", 'mono', TINTA, 'ls' if i == 0 else 'rs' if i == 4 else 'ms')
            for i, t in enumerate(x):
                T(ml, by + bh + 3.9 * u + i * 1.5 * u, t, 'chico', TENUE)
            y += (6 + 1.5 * len(x)) * u
        else:
            for col, ls, forma in x:
                if forma == 'linea':
                    d.line((ml, y - .45 * u, ml + 2.4 * u, y - .45 * u), fill=tuple(col), width=max(1, round(.35 * u)))
                else:
                    d.rectangle((ml, y - 1.2 * u, ml + 2.4 * u, y + .3 * u), fill=tuple(col), outline=(120, 120, 120), width=max(1, round(.06 * u)))
                for i, t in enumerate(ls):
                    T(ml + 3.2 * u, y + i * 1.7 * u, t, 'txt')
                y += (.6 + 1.7 * len(ls)) * u
            y += 1.2 * u
    x = ml + cL + gap
    cab(i18n('Descripción'), x, cD)
    for i, t in enumerate(desc):
        T(x, yb + 4.4 * u + i * 1.8 * u, t, 'txt')
    x = ml + cL + cD + 2 * gap
    cab(i18n('Ficha técnica'), x, cF)
    y = yb + 4.4 * u
    for k_, v in fl:
        T(x, y, k_, 'chico', TENUE)
        for i, t in enumerate(v):
            T(x + eti + u, y + i * 1.75 * u, t, 'txt')
        y += len(v) * 1.75 * u + .7 * u

    # escala, norte y créditos
    yp = yb + alto_b + 3 * u
    d.rectangle((ml, yp - 1.5 * u, ancho - ml, yp - 1.4 * u), fill=LINEA)
    if geo:
        paso = next((p for p in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000, 200000, 250000) if p * 4 >= m['ancho_m'] * .22), 500000)
        seg, by = paso / (m['ancho_m'] / W), yp + 1.2 * u
        w1 = max(1, round(.1 * u))
        for i in range(4):
            d.rectangle((ml + i * seg, by, ml + (i + 1) * seg, by + 1.1 * u), fill=TINTA if i % 2 == 0 else (255, 255, 255), outline=TINTA, width=w1)
        for i in (0, 2, 4):
            T(ml + i * seg, by + 3.2 * u, metros(paso * i) if i else '0', 'mono', TINTA, 'ms')
        nx, ny = ml + seg * 4 + 6 * u, yp + .2 * u
        d.polygon([(nx, ny), (nx + 1.3 * u, ny + 3.8 * u), (nx, ny + 3 * u)], fill=TINTA)
        d.line([(nx, ny), (nx - 1.3 * u, ny + 3.8 * u), (nx, ny + 3 * u), (nx, ny)], fill=TINTA, width=w1)
        T(nx, ny + 5.6 * u, 'N', letra('cab', 1.5 * u), TINTA, 'ms')
    datos = i18n('Datos: ') + ', '.join(z[0] for z in m['fuentes']) + '.'
    T(ancho - ml, yp + 1.9 * u, datos if len(datos) < 90 else i18n('Datos: ver la ficha técnica.'), 'chico', TENUE, 'rs')
    T(ancho - ml, yp + 3.7 * u, f'Integrity Research Program · {SITIO}', 'chico', TENUE, 'rs')
    T(ancho - ml, yp + 5.5 * u, m['archivo'], 'chico', TENUE, 'rs')
    return hoja


# ---------------------------------------------------------------- metadatos dentro del PNG
def _trozo(t, b):
    return struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b))


def metadatos(campos: dict, lat: float, lon: float, descripcion: str) -> bytes:
    """Trozos PNG con la posición GPS (EXIF) y los textos. Van justo después de la cabecera de la imagen."""
    ex = Image.Exif()
    ex[0x010E] = descripcion.encode('ascii', 'ignore').decode()
    ex[0x0131] = f'GeoMapLab {VERSION}'

    def dms(v):
        t = round(abs(v) * 3600 * 10000)
        return (t // 36000000, t % 36000000 // 600000, t % 600000 / 10000)
    ex.get_ifd(0x8825).update({0: b'\x02\x03\x00\x00', 1: 'N' if lat >= 0 else 'S', 2: dms(lat), 3: 'E' if lon >= 0 else 'W', 4: dms(lon), 18: 'WGS-84'})
    cuerpo = _trozo(b'eXIf', ex.tobytes().removeprefix(b'Exif\x00\x00'))
    for k, v in campos.items():
        if v not in ('', None):
            cuerpo += _trozo(b'iTXt', k.encode('latin-1') + b'\0\0\0\0\0' + str(v).encode())
    return cuerpo
