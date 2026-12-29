"""Servidor de la ventana. Ligero a propósito: solo biblioteca estándar. Lo pesado lo pide al taller, que abre y cierra según haga falta."""
from __future__ import annotations
import http.client
import http.server
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

from . import claves as llavero, idioma, lote, orbitas, sistema
from .idioma import i18n
from . import VERSION
from . import catalogo as C
from .nucleo import DATOS, RAIZ, WEB, a_json, area_sana, carpeta_resultados, config, dentro_de, escribir_json, guardar_config, indice_resultados, nombre_carpeta
from .taller import respuesta_de_error
from .temporal import limpiar

PUERTO = 46120
REPOSO = 150                                                          # segundos sin pedidos antes de cerrar el taller
ultimo_latido = time.time()
# Servicios que no permiten consulta directa desde una página. La misma lista que la app del teléfono.
PROXY = {'copernicus-dem-30m.s3.amazonaws.com', 'esa-worldcover.s3.eu-central-1.amazonaws.com', 'webservices.volcano.si.edu', 'gaia.inegi.org.mx'}
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('font/ttf', '.ttf')
mimetypes.add_type('image/webp', '.webp')
MAX_CUERPO = 400 * 1048576


class Taller:
    """Abre, usa y cierra el proceso de cálculo."""

    def __init__(self):
        self.p, self.puerto, self.clave = None, 0, ''
        self.cerrojo = threading.Lock()
        self.en_vuelo, self.ultimo = 0, time.time()
        self.trabajo: dict | None = None
        threading.Thread(target=self._vigilar, daemon=True).start()

    @property
    def vivo(self):
        return self.p is not None and self.p.poll() is None

    @property
    def activo(self):
        return bool(self.trabajo and self.trabajo['estado'] == 'activo')

    def _abrir(self):
        if self.vivo:
            return
        self.clave = secrets.token_urlsafe(24)
        reg = open(DATOS / 'taller.log', 'w', encoding='utf-8', errors='replace')
        self.p = sistema.lanzar('motor.taller', RAIZ, {'GML_CLAVE': self.clave, 'GML_PADRE': str(os.getpid()), 'GML_IDIOMA': idioma.actual()}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=reg, text=True)
        reg.close()
        linea = self.p.stdout.readline().strip()
        if not linea.isdigit():
            self.p.kill()
            raise RuntimeError(i18n('El motor de cálculo no pudo abrir. Vuelve a ejecutar «Instalar GeoMapLab.cmd».'))
        self.puerto = int(linea)

    def cerrar(self):
        if self.p:
            self.p.kill()
            self.p.wait()
            self.p.stdout.close()
            self.p = None

    def _vigilar(self):
        while True:
            time.sleep(5)
            try:
                if self.activo:
                    self.estado_trabajo()                              # el final queda guardado aunque nadie esté mirando
                with self.cerrojo:
                    if self.vivo and not self.activo and not self.en_vuelo and time.time() - self.ultimo > REPOSO:
                        self.cerrar()
            except Exception:                                        # el vigilante no se muere por un tropiezo de red local
                continue

    def pedir(self, metodo, ruta, cuerpo=None):
        """Devuelve (código, bytes JSON) tal como los dio el taller."""
        with self.cerrojo:
            self._abrir()
            self.en_vuelo += 1
        try:
            h = http.client.HTTPConnection('127.0.0.1', self.puerto, timeout=1800)
            h.request(metodo, '/' + ruta, cuerpo, {'X-Clave': self.clave})
            r = h.getresponse()
            b = r.read()
            h.close()
            return r.status, b
        except (OSError, http.client.HTTPException) as e:
            raise RuntimeError(i18n('El motor de cálculo se cerró de golpe, quizá por falta de memoria. Inténtalo de nuevo con un píxel mayor.')) from e
        finally:
            with self.cerrojo:
                self.en_vuelo -= 1
                self.ultimo = time.time()

    def json(self, metodo, ruta, cuerpo=None):
        cod, b = self.pedir(metodo, ruta, None if cuerpo is None else json.dumps(cuerpo).encode())
        v = json.loads(b)
        if cod != 200:
            raise RuntimeError(v.get('error') or i18n('Error del motor.'))
        return v

    def lanzar(self, ruta, cuerpo):
        if self.activo and self.estado_trabajo()['estado'] == 'activo':
            raise RuntimeError(i18n('Ya hay un trabajo en marcha. Espera a que termine o cancélalo.'))
        self.trabajo = self.json('POST', ruta, cuerpo)
        return self.trabajo

    def _avisar(self, t):
        """Notificación del sistema cuando termina algo que tardó: quien lo dejó corriendo puede estar en otra cosa."""
        if t['estado'] == 'cancelado' or t.get('segundos', 0) < 45 or config()['avisar'] == 'no':
            return
        r = t.get('resultado') or {}
        n, mal = len(r.get('hechos') or []), len(r.get('fallos') or [])
        texto = t.get('error') if t['estado'] == 'error' else (i18n('{0} mapas listos y {1} con problemas.', n, mal) if mal else i18n('{0} mapas listos.', n)) if n or mal else i18n('Trabajo terminado.')
        threading.Thread(target=sistema.notificar, args=(f"GeoMapLab · {t['titulo']}", texto or ''), daemon=True).start()

    def estado_trabajo(self):
        if self.activo:
            if self.vivo:
                try:
                    t = self.json('GET', 'trabajo')
                    if t and t['id'] == self.trabajo['id']:
                        acaba = t['estado'] != 'activo' and self.activo
                        self.trabajo = t
                        if acaba:
                            self._avisar(t)
                    return self.trabajo
                except RuntimeError:
                    if self.vivo:
                        return self.trabajo
            threading.Thread(target=limpiar, args=((2, 10, 40),), daemon=True).start()      # la corrida que murió no borró lo suyo
            self.trabajo = {**self.trabajo, 'estado': 'error', 'pendiente': bool(lote.pendiente()), 'error': i18n('El motor de cálculo se cerró de golpe, quizá por falta de memoria. Prueba con un píxel mayor o menos mapas a la vez.')}
        return self.trabajo


TALLER = Taller()
_infra_lock = threading.Lock()


def infra_catalogo():
    """Resumen de la base de infraestructura. Se calcula una vez por base y queda en disco."""
    base, ruta = DATOS / 'infraestructura.sqlite', DATOS / 'infra_catalogo.json'
    if not base.exists():
        return {'lista': False, 'categorias': []}
    e = base.stat()
    sello = [VERSION, e.st_size, int(e.st_mtime)]
    with _infra_lock:
        try:
            d = json.loads(ruta.read_text(encoding='utf-8'))
            if d['sello'] == sello:
                return d['catalogo']
        except (OSError, ValueError, KeyError):
            pass
        c = TALLER.json('GET', 'infra/catalogo')
        escribir_json(ruta, {'sello': sello, 'catalogo': c})
        return c


def visible_infra(c):
    return {**c, 'categorias': [{**x, 'nombre': i18n(x['nombre'])} for x in c.get('categorias') or []]}


def idioma_js() -> bytes:
    """El diccionario que usa la página. Se sirve como guion para que esté antes que lo demás."""
    d = {'idioma': idioma.actual(), 'dic': idioma.diccionario(), 'version': VERSION}
    return ('const I18N = ' + json.dumps(d, ensure_ascii=False).replace('<', '\\u003c') + ';\n').encode() + (WEB / 'js' / 'idioma.js').read_bytes()


def areas():
    try:
        return [a for a in json.loads((DATOS / 'areas.json').read_text(encoding='utf-8')) if area_sana(a)]      # una dañada no debe esconder a las demás
    except (OSError, ValueError):
        return []


def libre_mb():
    return shutil.disk_usage(carpeta_resultados()).free / 1e6


def obtener(ruta, q):
    global ultimo_latido
    if ruta == 'latido':
        ultimo_latido = time.time()
        return {'ok': True}
    if ruta == 'trabajo':
        t = TALLER.estado_trabajo()
        return {**t, 'equipo': sistema.recursos(DATOS)} if t and t['estado'] == 'activo' else t
    if ruta == 'lote':                                                # lo que quedó a medias si la app se cerró de golpe
        p = None if TALLER.activo else lote.pendiente()
        return {'pendiente': p if p and any(a['id'] == p['area'] for a in areas()) else None}
    if ruta == 'calentar':                                            # el ratón se acerca a «Generar»: el taller va abriendo
        threading.Thread(target=lambda: TALLER.pedir('GET', ruta), daemon=True).start()
        return {'ok': True}
    if ruta == 'areas':
        return areas()
    if ruta == 'claves':
        return llavero.estado()
    if ruta == 'resultados':
        return indice_resultados()
    if ruta == 'estado':
        aviso = ''
        try:
            donde, libre = str(carpeta_resultados()), round(libre_mb() / 1e3)
        except (OSError, RuntimeError) as e:                          # el disco externo no está: la app abre y lo dice
            donde, libre, aviso = config()['resultados'], 0, str(e)
        return {'app': 'GeoMapLab', 'version': VERSION, 'aviso': aviso, 'config': config(), 'resultados': donde, 'idiomas': idioma.IDIOMAS, 'claves': llavero.estado(), 'relieves': [[k, v[0], v[1]] for k, v in C.RELIEVES_OT.items()], 'catalogo': [C.visible(c) for c in C.CATALOGO], 'cultivos': [[c, i18n(c)] for c in C.CULTIVOS], 'profundidades': C.PROFUNDIDADES,
                'paletas': C.PALETAS, 'libre_gb': libre, 'infra': visible_infra(infra_catalogo()), 'colores': C.COLORES}
    return None


def hacer(ruta, d):
    if ruta == 'estimar':
        a = next((x for x in areas() if x['id'] == d['area']), None)
        claves = [k for k in d['claves'] if k in C.POR_CLAVE]
        if not a:
            raise ValueError(i18n('Esa área ya no existe.'))
        if not claves:
            raise ValueError(i18n('Elige al menos un producto.'))
        return C.plan(a, claves, d.get('opciones') or {}, libre_mb(), sistema.memoria_libre_mb())
    if ruta in ('generar', 'reporte', 'infra/crear'):
        return TALLER.lanzar(ruta, d)
    if ruta == 'lote/olvidar':
        if not TALLER.activo:
            lote.olvidar()
        return {'ok': True}
    if ruta in ('cancelar', 'pausar'):
        if TALLER.activo:
            TALLER.json('POST', ruta, d)
        return {'ok': True}
    if ruta == 'config':
        antes = idioma.actual()
        if idioma.fijar(guardar_config(d)['idioma']) != antes and not TALLER.activo:
            TALLER.cerrar()                                           # se vuelve a abrir en el otro idioma
        return obtener('estado', {})
    if ruta in ('claves/guardar', 'claves/borrar'):
        r = llavero.guardar(d.get('proveedor'), d.get('valor')) if ruta == 'claves/guardar' else llavero.borrar(d.get('proveedor'))
        if not TALLER.activo:
            TALLER.cerrar()                                           # el taller hereda el entorno al abrir
        return r
    if ruta == 'abrir':                                               # solo carpetas y archivos de resultados
        p = dentro_de(carpeta_resultados(), str(d.get('ruta') or ''))
        if not p.exists():
            raise ValueError(i18n('Ese archivo ya no está en la carpeta.'))
        if p.is_file() and p.suffix.lower() not in ('.png', '.pdf', '.html', '.csv', '.txt', '.kml', '.stl', '.geojson'):
            p = p.parent
        sistema.abrir(p)
        return {'ok': True}
    return None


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
        b = a_json(v)
        self.send_response(codigo)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _texto(self, b, tipo_='text/javascript; charset=utf-8'):
        self.send_response(200)
        self.send_header('Content-Type', tipo_)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _error(self, e):
        cod, m = respuesta_de_error(e, self.path)
        self._json({'error': m}, cod)

    def _taller(self, metodo, ruta, cuerpo=None):
        cod, b = TALLER.pedir(metodo, ruta, cuerpo)
        self.send_response(cod)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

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
            if u.path.startswith('/api/'):
                r = u.path[5:]
                if r == 'orbitas':
                    return self._archivo(orbitas.ruta())
                v = obtener(r, dict(urllib.parse.parse_qsl(u.query)))
                return self._json(v) if v is not None or r == 'trabajo' else self._taller('GET', r + ('?' + u.query if u.query else ''))
            if u.path == '/idioma.js':
                return self._texto(idioma_js())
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
                nombre = nombre_carpeta(urllib.parse.unquote(self.headers.get('X-Nombre') or 'archivo'))
                sub = nombre_carpeta(urllib.parse.unquote(self.headers.get('X-Carpeta') or i18n('Sitio')))
                if Path(nombre).suffix.lower() not in ('.png', '.csv', '.geojson', '.kml', '.kmz', '.zip', '.stl', '.txt'):
                    raise ValueError(i18n('Tipo de archivo no permitido.'))
                d = dentro_de(carpeta_resultados(), sub)
                g = self.headers.get('X-Grupo')
                if g in ('1_graphics', '2_sheets', '3_data'):
                    d = d / g
                d.mkdir(parents=True, exist_ok=True)
                (d / nombre).write_bytes(self.rfile.read(n))
                return self._json({'ruta': (d / nombre).relative_to(carpeta_resultados()).as_posix()})
            ruta, cuerpo = ruta.removeprefix('/api/'), self.rfile.read(n) or b'{}'
            v = hacer(ruta, json.loads(cuerpo))
            self._json(v) if v is not None else self._taller('POST', ruta, cuerpo)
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
        from urllib import error, request                             # se carga solo si se usa; «import urllib.request» aquí taparía a urllib en toda la función

        class SinSaltos(request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            with request.build_opener(SinSaltos).open(request.Request(url, headers={'User-Agent': f'GeoMapLab/{VERSION}', **({'Range': rango} if rango else {})}), timeout=60) as r:
                b, h, cod = r.read(), r.headers, r.status
        except error.HTTPError as e:
            return self._json({'error': i18n('El servicio respondió {0}', e.code)}, 404 if e.code == 404 else 502)
        except OSError:
            return self._json({'error': i18n('{0} no respondió. Revisa la conexión.', p.hostname)}, 502)
        if cod not in (200, 206):
            return self._json({'error': i18n('El servicio respondió {0}', cod)}, 502)
        self.send_response(200)
        self.send_header('Content-Type', h.get('Content-Type', 'application/octet-stream'))
        if h.get('Content-Range'):
            self.send_header('X-Content-Range', h['Content-Range'])
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'max-age=86400')
        self.end_headers()
        self.wfile.write(b)


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128                                          # con 5, lo normal en Python, la computadora ocupada rechazaba archivos y la ventana abría incompleta
    allow_reuse_address = os.name != 'nt'                             # en Windows dejaría abrir dos veces el mismo puerto; en los demás evita esperar un minuto al reabrir


def arrancar(puerto=PUERTO):
    s = Servidor(('127.0.0.1', puerto), Manejador)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    threading.Thread(target=limpiar, daemon=True).start()
    return s
