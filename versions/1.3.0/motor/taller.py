"""Proceso de cálculo. Lo abre el portero cuando hace falta y termina con él (o antes, si no hay nada que hacer)."""
from __future__ import annotations
from .idioma import i18n
import http.server
import json
import os
import threading
import time
import traceback
import urllib.parse

CLAVE = os.environ.pop('GML_CLAVE', '')
PADRE = int(os.environ.pop('GML_PADRE', '0'))                         # también lo usa el descargador (temporal.py)


def respuesta_de_error(e, ruta):
    """(código, mensaje) y registro en disco de lo inesperado."""
    if isinstance(e, KeyError):
        return 400, i18n('Falta el dato {0}.', e)
    if isinstance(e, PermissionError):
        return 403, i18n('No permitido.')
    if isinstance(e, FileNotFoundError):
        return 404, i18n('No encontrado.')
    if isinstance(e, (ValueError, RuntimeError, TypeError)):
        from .claves import ocultar
        return 400, ocultar(e)
    from .claves import ocultar
    from .nucleo import DATOS
    with open(DATOS / 'errores.log', 'a', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + ruta + '\n' + ocultar(''.join(traceback.format_exception(e))) + '\n')
    return 500, ocultar(e) or type(e).__name__


class Manejador(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _atender(self, fn):
        try:
            if not CLAVE or self.headers.get('X-Clave') != CLAVE:
                cod, v = 403, {'error': i18n('No permitido.')}
            else:
                cod, v = 200, fn()
        except Exception as e:
            cod, m = respuesta_de_error(e, self.path)
            v = {'error': m}
        from .nucleo import a_json
        b = a_json(v)
        try:
            self.send_response(cod)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        except OSError:
            self.close_connection = True

    def do_GET(self):
        from . import api
        u = urllib.parse.urlsplit(self.path)
        self._atender(lambda: api.obtener(u.path[1:], dict(urllib.parse.parse_qsl(u.query))))

    def do_POST(self):
        from . import api
        c = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self._atender(lambda: api.hacer(self.path[1:], json.loads(c or b'{}')))


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def esperar_al_padre():
    """Vuelve cuando el portero termina. No se usa la entrada estándar: en Windows, leerla bloquea la carga de otras librerías."""
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, PADRE)
        if h:
            k.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
        return
    while os.getppid() == PADRE:                                      # al morir el portero, el sistema le asigna otro padre
        time.sleep(2)


def main():
    from . import catalogo, sistema
    sistema.version_de_windows()
    catalogo.traducir()
    s = Servidor(('127.0.0.1', 0), Manejador)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    print(s.server_port, flush=True)
    esperar_al_padre()
    sistema.terminar()


if __name__ == '__main__':
    main()
