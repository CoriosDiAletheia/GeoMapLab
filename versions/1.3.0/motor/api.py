"""Lo que necesita librerías científicas. Corre en el taller, un proceso aparte que se cierra cuando no hay trabajo."""
from __future__ import annotations
import json
import re
import time
import xml.etree.ElementTree as ET

from .idioma import i18n
from .nucleo import CACHE, COLA, Trabajo, carpeta_resultados, nombre_carpeta, sesion


def capas_inegi():
    r = CACHE / 'inegi_capas.json'
    if r.exists() and time.time() - r.stat().st_mtime < 30 * 86400:
        return json.loads(r.read_text(encoding='utf-8'))
    q = sesion().get('https://gaia.inegi.org.mx/NLB/tunnel/wms/wms61', params={'SERVICE': 'WMS', 'REQUEST': 'GetCapabilities', 'VERSION': '1.1.1'}, timeout=60)
    t = re.sub(rb'<!DOCTYPE.*?\]>', b'', q.content, count=1, flags=re.S)
    if b'<!ENTITY' in t:
        raise RuntimeError(i18n('El INEGI respondió algo inesperado.'))
    capas = []
    for l in ET.fromstring(t).iter('Layer'):
        n, ti = l.findtext('Name'), l.findtext('Title')
        if n and ti and l.find('Layer') is None:
            if 'Ã' in ti:                                            # el servicio declara una codificación y manda otra
                try:
                    ti = ti.encode('latin-1').decode('utf-8')
                except UnicodeError:
                    pass
            capas.append({'nombre': n, 'titulo': re.sub(r'\s+', ' ', ti).strip()})
    r.write_text(json.dumps(capas, ensure_ascii=False), encoding='utf-8')
    return capas


def _trabajo(tipo, titulo, area, fn):
    m = area['medidas'] if area else None
    t = Trabajo(tipo, titulo, m and m['centro'], m and m['caja'])
    t.area = area['id'] if area else None
    return COLA.lanzar(t, fn).json()


def obtener(ruta, q):
    if ruta == 'trabajo':
        return COLA.actual.json() if COLA.actual else None
    if ruta == 'calentar':
        from . import productos, reporte                              # noqa: F401  solo para tenerlos listos
        return {'ok': True}
    if ruta == 'geologia':
        from .geologia import unidades
        return unidades(float(q['lat']), float(q['lon']))
    if ruta == 'inegi':
        return capas_inegi()
    if ruta == 'ductos':
        from . import ductos
        return ductos.listar()
    from . import infra as I
    if ruta == 'infra/catalogo':
        return I.catalogo()
    if ruta == 'lugares':
        return I.lugares(q.get('q', ''))
    if ruta == 'infra/ficha':
        return I.ficha(int(q['id']))
    raise FileNotFoundError(ruta)


def hacer(ruta, d):
    if ruta == 'claves/probar':
        from .opentopo import probar
        return probar()
    if ruta == 'cancelar':
        if COLA.actual:
            COLA.actual.cancelar()
        return {'ok': True}
    if ruta == 'pausar':
        if COLA.actual:
            COLA.actual.pausar(bool(d.get('si')))
        return {'ok': True}
    if ruta == 'miniaturas':                                          # resultados de versiones anteriores: se crean las que falten
        from .productos import miniatura
        n = 0
        for v in carpeta_resultados().glob('*/3_data/previews/*.png'):
            if not (v.parent / 'mini' / f'{v.stem}.webp').exists():
                try:
                    miniatura(v)
                    n += 1
                except OSError:
                    continue
        return {'nuevas': n}
    if ruta.startswith('ductos/'):
        from . import ductos
        if ruta == 'ductos/importar':
            return {'nuevos': len(ductos.importar(str(d['nombre']), str(d['texto']), str(d.get('fuente') or ''), d.get('error_m')))}
        if ruta == 'ductos/borrar':
            ductos.borrar(str(d['id']))
            return {'ok': True}
    if ruta == 'infra/ver':
        from . import infra as I
        return I.ver_mapa(d['filtros'], [float(x) for x in d['caja']], float(d.get('tolerancia') or 0))
    if ruta == 'infra/crear':
        from . import infra as I

        def crear(tr):
            if d.get('actualizar'):
                I.PBF.unlink(missing_ok=True)
            return I.construir(tr)
        return COLA.lanzar(Trabajo('infra', i18n('Base de infraestructura de México')), crear).json()
    from . import areas as A
    if ruta == 'areas':
        t = COLA.actual
        if d.get('id') and 'nombre' in d and t and t.estado == 'activo' and getattr(t, 'area', None) == d['id'] and A.nombre_carpeta(str(d.get('nombre') or '')) != A.nombre_carpeta(A.buscar(d['id'])['nombre']):
            raise ValueError(i18n('Esta área tiene un trabajo en marcha. Cámbiale el nombre cuando termine.'))
        return A.guardar(d)
    if ruta == 'areas/vista':                                         # para ver la figura antes de guardarla
        g = A.construir(d)
        return {'geometria': A.mapping(g), 'medidas': A.medir(g)}
    if ruta == 'areas/borrar':
        A.borrar(str(d['id']))
        return {'ok': True}
    if ruta == 'areas/importar':
        return A.importar(str(d['nombre']), str(d['texto']))
    if ruta == 'infra/exportar':
        from . import infra as I
        a = A.buscar(d['area'])
        f = I.en_area(A.shape(a['geometria']), d['filtros'], [float(x) for x in d.get('distancias_m') or [] if float(x) > 0])
        if not f:
            raise ValueError(i18n('No hay elementos con esos filtros en el área.'))
        dd = carpeta_resultados() / nombre_carpeta(a['nombre']) / '3_data'
        dd.mkdir(parents=True, exist_ok=True)
        b = f"infrastructure_{time.strftime('%Y-%m-%d_%H%M%S')}"
        I.a_csv(dd / f'{b}.csv', f)
        I.a_geojson(dd / f'{b}.geojson', f)
        return {'elementos': len(f), 'ruta': f'{nombre_carpeta(a["nombre"])}/3_data/{b}.csv'}
    if ruta == 'generar':
        from .catalogo import POR_CLAVE
        from .productos import Generador
        a, claves = A.buscar(d['area']), [k for k in d['claves'] if k in POR_CLAVE]
        if not claves:
            raise ValueError(i18n('Elige al menos un producto.'))
        g = Generador(None, a, claves, d.get('opciones') or {})       # valida antes de encolar, para avisar de inmediato

        def correr(tr):
            g.tr = tr
            return g.correr()
        return _trabajo('generar', a['nombre'], a, correr)
    if ruta == 'reporte':
        from .reporte import generar
        a = A.buscar(d['area'])
        return _trabajo('reporte', a['nombre'], a, lambda tr: generar(tr, a, d.get('opciones') or {}))
    raise FileNotFoundError(ruta)
