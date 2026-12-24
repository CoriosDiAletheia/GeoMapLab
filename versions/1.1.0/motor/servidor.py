"""Servidor local de la aplicación. Solo escucha en esta computadora."""
from __future__ import annotations
import http.server
import json
import mimetypes
import os
import re
import shutil
import threading
import time
import traceback
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from . import VERSION, claves as llavero, idioma, sistema
from .idioma import i18n
from .opentopo import DATOS as OT, probar
from . import areas as A
from . import infra as I
from .dibujo import PALETAS
from .nucleo import CACHE, COLA, DATOS, WEB, Trabajo, carpeta_resultados, config, guardar_config, sesion
from .aptitud import CULTIVOS
from .productos import CATALOGO, POR_CLAVE, PROFUNDIDADES, Generador, indice_resultados, plan
from . import ductos
from .geologia import unidades
from .reporte import generar

PUERTO = 46120
ultimo_latido = time.time()
# Servicios que no permiten consulta directa desde una página. La misma lista que la app del teléfono.
PROXY = {'copernicus-dem-30m.s3.amazonaws.com', 'esa-worldcover.s3.eu-central-1.amazonaws.com', 'webservices.volcano.si.edu', 'gaia.inegi.org.mx'}
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('font/ttf', '.ttf')
MAX_CUERPO = 400 * 1048576


def dentro_de(base: Path, rel: str) -> Path:
    p = (base / rel.lstrip('/')).resolve()
    if p != base.resolve() and base.resolve() not in p.parents:
        raise PermissionError(i18n('Ruta no permitida.'))
    return p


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
    return COLA.lanzar(Trabajo(tipo, titulo, m and m['centro'], m and m['caja']), fn).json()


def visible_infra(c):
    return {**c, 'categorias': [{**x, 'nombre': i18n(x['nombre'])} for x in c.get('categorias') or []]}


def idioma_js() -> bytes:
    """El diccionario que usa la página. Se sirve como guion para que esté antes que lo demás."""
    d = {'idioma': idioma.actual(), 'dic': idioma.diccionario(), 'version': VERSION}
    return ('const I18N = ' + json.dumps(d, ensure_ascii=False).replace('<', '\\u003c') + ';\n').encode() + (WEB / 'js' / 'idioma.js').read_bytes()


def api_get(ruta, q):
    global ultimo_latido
    if ruta == 'estado':
        return {'app': 'GeoMapLab', 'version': VERSION, 'config': config(), 'idiomas': idioma.IDIOMAS, 'claves': llavero.estado(), 'relieves': [[k, v[0], v[1]] for k, v in OT.items()], 'resultados': str(carpeta_resultados()), 'catalogo': CATALOGO, 'cultivos': [[c, i18n(c)] for c in CULTIVOS], 'profundidades': PROFUNDIDADES, 'paletas': PALETAS,
                'libre_gb': round(shutil.disk_usage(carpeta_resultados()).free / 1e9), 'infra': visible_infra(I.catalogo()), 'colores': A.COLORES}
    if ruta == 'latido':
        ultimo_latido = time.time()
        return {'ok': True}
    if ruta == 'trabajo':
        return COLA.actual.json() if COLA.actual else None
    if ruta == 'areas':
        return A.listar()
    if ruta == 'resultados':
        return indice_resultados()
    if ruta == 'lugares':
        return I.lugares(q.get('q', ''))
    if ruta == 'infra/ficha':
        return I.ficha(int(q['id']))
    if ruta == 'geologia':
        return unidades(float(q['lat']), float(q['lon']))
    if ruta == 'claves':
        return llavero.estado()
    if ruta == 'ductos':
        return ductos.listar()
    if ruta == 'inegi':
        return capas_inegi()
    raise FileNotFoundError(ruta)


def api_post(ruta, d):
    if ruta == 'areas':
        return A.guardar(d)
    if ruta == 'areas/vista':                                         # para ver la figura antes de guardarla
        g = A.construir(d)
        return {'geometria': A.mapping(g), 'medidas': A.medir(g)}
    if ruta == 'areas/borrar':
        A.borrar(str(d['id']))
        return {'ok': True}
    if ruta == 'areas/importar':
        return A.importar(str(d['nombre']), str(d['texto']))
    if ruta in ('estimar', 'generar'):
        a, claves = A.buscar(d['area']), [k for k in d['claves'] if k in POR_CLAVE]
        if not claves:
            raise ValueError(i18n('Elige al menos un producto.'))
        o = d.get('opciones') or {}
        if ruta == 'estimar':
            return plan(a, claves, o)
        g = Generador(None, a, claves, o)                             # valida antes de encolar, para avisar de inmediato

        def correr(tr):
            g.tr = tr
            return g.correr()
        return _trabajo('generar', a['nombre'], a, correr)
    if ruta == 'reporte':
        a = A.buscar(d['area'])
        return _trabajo('reporte', a['nombre'], a, lambda tr: generar(tr, a, d.get('opciones') or {}))
    if ruta == 'cancelar':
        if COLA.actual:
            COLA.actual.cancelar()
        return {'ok': True}
    if ruta == 'infra/ver':
        return I.ver_mapa(d['filtros'], [float(x) for x in d['caja']], float(d.get('tolerancia') or 0))
    if ruta == 'infra/crear':
        if d.get('actualizar'):
            I.PBF.unlink(missing_ok=True)
        return COLA.lanzar(Trabajo('infra', i18n('Base de infraestructura de México')), I.construir).json()
    if ruta == 'infra/exportar':
        a = A.buscar(d['area'])
        f = I.en_area(A.shape(a['geometria']), d['filtros'], [float(x) for x in d.get('distancias_m') or [] if float(x) > 0])
        if not f:
            raise ValueError(i18n('No hay elementos con esos filtros en el área.'))
        dd = carpeta_resultados() / A.nombre_carpeta(a['nombre']) / '3_data'
        dd.mkdir(parents=True, exist_ok=True)
        b = f"infrastructure_{time.strftime('%Y-%m-%d_%H%M%S')}"
        I.a_csv(dd / f'{b}.csv', f)
        I.a_geojson(dd / f'{b}.geojson', f)
        return {'elementos': len(f), 'ruta': f'{A.nombre_carpeta(a["nombre"])}/3_data/{b}.csv'}
    if ruta == 'ductos/importar':
        return {'nuevos': len(ductos.importar(str(d['nombre']), str(d['texto']), str(d.get('fuente') or ''), d.get('error_m')))}
    if ruta == 'ductos/borrar':
        ductos.borrar(str(d['id']))
        return {'ok': True}
    if ruta == 'claves/guardar':
        return llavero.guardar(d.get('proveedor'), d.get('valor'))
    if ruta == 'claves/borrar':
        return llavero.borrar(d.get('proveedor'))
    if ruta == 'claves/probar':
        return probar()
    if ruta == 'config':
        guardar_config(d)
        return api_get('estado', {})
    if ruta == 'abrir':                                               # solo carpetas y archivos de resultados
        p = dentro_de(carpeta_resultados(), str(d.get('ruta') or ''))
        if not p.exists():
            raise ValueError(i18n('Ese archivo ya no está en la carpeta.'))
        if p.is_file() and p.suffix.lower() not in ('.png', '.pdf', '.html', '.csv', '.txt', '.kml', '.stl', '.geojson'):
            p = p.parent
        sistema.abrir(p)
        return {'ok': True}
    raise FileNotFoundError(ruta)


class Manejador(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'GeoMapLab'

    def log_message(self, *a):
        pass

    def _permitido(self):
        # otra página abierta en el navegador no puede hablar con este servidor
        h = (self.headers.get('Host') or '').rsplit(':', 1)[0]
        o = self.headers.get('Origin')
        return h in ('127.0.0.1', 'localhost') and (not o or urllib.parse.urlsplit(o).hostname in ('127.0.0.1', 'localhost') and urllib.parse.urlsplit(o).port == self.server.server_port)

    def _json(self, v, codigo=200):
        b = json.dumps(v, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _error(self, e):
        if isinstance(e, (ValueError, RuntimeError, KeyError, TypeError)):
            m = i18n('Falta el dato {0}.', e) if isinstance(e, KeyError) else llavero.ocultar(e)
            return self._json({'error': m}, 400)
        if isinstance(e, PermissionError):
            return self._json({'error': i18n('No permitido.')}, 403)
        if isinstance(e, FileNotFoundError):
            return self._json({'error': i18n('No encontrado.')}, 404)
        with open(DATOS / 'errores.log', 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + self.path + '\n' + llavero.ocultar(traceback.format_exc()) + '\n')
        self._json({'error': llavero.ocultar(e) or type(e).__name__}, 500)

    def _archivo(self, p: Path):
        if not p.is_file():
            return self._json({'error': i18n('No encontrado.')}, 404)
        n = p.stat().st_size
        self.send_response(200)
        self.send_header('Content-Type', (mimetypes.guess_type(p.name)[0] or 'application/octet-stream') + ('; charset=utf-8' if p.suffix in ('.html', '.js', '.css', '.csv') else ''))
        self.send_header('Content-Length', str(n))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        with open(p, 'rb') as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def do_GET(self):
        try:
            if not self._permitido():
                return self._json({'error': i18n('No permitido.')}, 403)
            u = urllib.parse.urlsplit(self.path)
            if u.path == '/proxy':
                return self._proxy(u.query)
            if u.path == '/idioma.js':
                b = idioma_js()
                self.send_response(200)
                self.send_header('Content-Type', 'text/javascript; charset=utf-8')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                return self.wfile.write(b)
            if u.path.startswith('/api/'):
                return self._json(api_get(u.path[5:], dict(urllib.parse.parse_qsl(u.query))))
            ruta = urllib.parse.unquote(u.path)
            if ruta.startswith('/resultados/'):
                return self._archivo(dentro_de(carpeta_resultados(), ruta[12:]))
            self._archivo(dentro_de(WEB, 'index.html' if ruta == '/' else ruta))
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            self._error(e)

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if not self._permitido() or self.headers.get('X-GeoMapLab') != '1' or n > MAX_CUERPO:
                self.close_connection = True
                return self._json({'error': i18n('No permitido.')}, 403)
            ruta = urllib.parse.urlsplit(self.path).path
            if ruta == '/api/guardar':                                # archivos que arma la propia página (libreta, fotos)
                nombre = A.nombre_carpeta(urllib.parse.unquote(self.headers.get('X-Nombre') or 'archivo'))
                sub = A.nombre_carpeta(urllib.parse.unquote(self.headers.get('X-Carpeta') or i18n('Sitio')))
                if Path(nombre).suffix.lower() not in ('.png', '.csv', '.geojson', '.kml', '.kmz', '.zip', '.stl', '.txt'):
                    raise ValueError(i18n('Tipo de archivo no permitido.'))
                d = dentro_de(carpeta_resultados(), sub)
                g = self.headers.get('X-Grupo')
                if g in ('1_graphics', '2_sheets', '3_data'):
                    d = d / g
                d.mkdir(parents=True, exist_ok=True)
                (d / nombre).write_bytes(self.rfile.read(n))
                return self._json({'ruta': (d / nombre).relative_to(carpeta_resultados()).as_posix()})
            self._json(api_post(ruta.removeprefix('/api/'), json.loads(self.rfile.read(n) or b'{}')))
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            self._error(e)

    def _proxy(self, q):
        rango = None
        if q.startswith('r='):
            rango, q = q[2:].split('&', 1)
            rango = urllib.parse.unquote(rango)
        url = urllib.parse.unquote(q[2:])                             # el mapa añade la caja del WMS al final, sin codificar
        p = urllib.parse.urlsplit(url)
        if p.scheme != 'https' or p.hostname not in PROXY or p.port not in (None, 443):
            return self._json({'error': i18n('Sitio no permitido.')}, 403)
        r = sesion().get(url, headers={'Range': rango} if rango else {}, timeout=60, allow_redirects=False)
        if r.status_code not in (200, 206):
            return self._json({'error': i18n('El servicio respondió {0}', r.status_code)}, 502)
        self.send_response(200)
        self.send_header('Content-Type', r.headers.get('Content-Type', 'application/octet-stream'))
        if r.headers.get('Content-Range'):
            self.send_header('X-Content-Range', r.headers['Content-Range'])
        self.send_header('Content-Length', str(len(r.content)))
        self.send_header('Cache-Control', 'max-age=86400')
        self.end_headers()
        self.wfile.write(r.content)


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != 'nt'                             # en Windows dejaría abrir dos veces el mismo puerto; en los demás evita esperar un minuto al reabrir


def podar_cache(tope=4e9):
    """La imagen guardada no crece sin límite: al arrancar se borra lo más viejo por encima de 4 GB."""
    try:
        f = [(p.stat().st_mtime, p.stat().st_size, p) for p in (CACHE / 'esri').rglob('*.jpg')]
        total = sum(x[1] for x in f)
        for _, n, p in sorted(f, key=lambda x: x[0]):
            if total <= tope:
                break
            p.unlink(missing_ok=True)
            total -= n
    except OSError:
        pass


def arrancar(puerto=PUERTO):
    s = Servidor(('127.0.0.1', puerto), Manejador)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    threading.Thread(target=podar_cache, daemon=True).start()
    return s
