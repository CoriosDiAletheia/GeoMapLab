"""Mide la animación de espera: cuadros por segundo y milisegundos de gráfica por capa, en dos versiones o apagando capas.

    python banco.py salida "v=1.2.2" "v=1.3.0" "v=1.2.2&sin=hud" [--procesador]

Abre su propia ventana de Edge con un perfil temporal; no toca GeoMapLab. Con --procesador dibuja sin la gráfica (solo para ver que funcione).
"""
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path

VERSIONES = Path(__file__).resolve().parents[3]
AQUI = Path(__file__).resolve().parent
TIPOS = {'.js': 'text/javascript', '.jpg': 'image/jpeg', '.html': 'text/html; charset=utf-8', '.ttf': 'font/ttf'}
fin, salida = threading.Event(), None
resultados = []


class M(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok(self, b=b'', tipo='text/plain'):
        self.send_response(200)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        r = urllib.parse.urlsplit(self.path).path
        p = VERSIONES / '1.3.0/web/tierra/orbitas.bin' if r == '/api/orbitas' else AQUI / 'banco.html' if r == '/' else (VERSIONES / r[3:]).resolve() if r.startswith('/v/') else None
        if not p or VERSIONES.resolve() not in p.parents or not p.is_file():
            return self.send_error(404)
        self._ok(p.read_bytes(), TIPOS.get(p.suffix, 'application/octet-stream'))

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        b = self.rfile.read(int(self.headers['Content-Length']))
        if u.path == '/foto':
            (salida / (Path(urllib.parse.parse_qs(u.query)['n'][0]).name + '.png')).write_bytes(b)
        else:
            resultados.append(json.loads(b))
            fin.set()
        self._ok()


def main():
    global salida
    cpu = '--procesador' in sys.argv
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    salida = Path(a[0]).resolve()
    salida.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(AQUI.parents[1]))
    from motor.sistema import navegador
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), M)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for q in a[1:]:
        fin.clear()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
            url = f'http://127.0.0.1:{s.server_port}/?{q}'
            extra = ['--headless=new', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--window-size=960,600', url] if cpu else [f'--app={url}', '--start-maximized']
            v = subprocess.Popen([str(navegador()), f'--user-data-dir={perfil}', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync', *extra],
                                 creationflags=getattr(subprocess, 'IDLE_PRIORITY_CLASS', 0) if cpu else 0)
            bien = fin.wait(180)
            subprocess.run(['taskkill', '/PID', str(v.pid), '/T', '/F'], capture_output=True) if sys.platform == 'win32' else v.terminate()
            print(q, '' if bien else 'SE PASÓ DEL TIEMPO', flush=True)
    for r in resultados:
        print(f"\n== {r['v']} sin={r['sin']} {r['ventana']} {r['contexto']} {'SIN RELOJ DE GRÁFICA' if r['sinReloj'] else ''} {r['errores'] or ''}")
        for t in r['tramos']:
            print(f"  {t['s']:>3} s  {t['fps']:>5} fps  página {t['pagina']:>5} (peor {t['peor']} ms)  {t['tam']} q{t.get('calidad') or 0:.2f}  gráfica {t['total']} ms {t['gpu']}")
    (salida / 'resultados.json').write_text(json.dumps(resultados, indent=1), encoding='utf-8')


main()
