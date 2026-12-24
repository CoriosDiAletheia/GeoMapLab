"""Abre GeoMapLab: arranca el motor local y muestra la ventana. Al cerrar la ventana se detiene todo."""
import json
import subprocess
import sys
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
(RAIZ / 'datos').mkdir(exist_ok=True)
sys.path.insert(0, str(RAIZ))
sys.stdout = sys.stdout or open(RAIZ / 'datos' / 'salida.log', 'w', encoding='utf-8')
sys.stderr = sys.stderr or sys.stdout


# La ventana es solo para esta app: se apaga lo que Edge trae de más. La protección de navegación se queda como está.
LIGERO = ['--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-component-extensions-with-background-pages', '--disable-background-networking', '--disable-sync', '--disable-default-apps',
          '--no-pings', '--renderer-process-limit=1', '--disk-cache-size=157286400',
          '--disable-features=msEdgeSidebarV2,Translate,SpareRendererForSitePerProcess,OptimizationHints,MediaRouter,msEdgeShoppingUI,msEntityExtraction,EdgeCollections,AutofillServerCommunication,BackForwardCache']


def ya_abierto(puerto):
    """¿Ese puerto es de esta misma versión? Si es de otra (la 1.1, por ejemplo), se busca otro puerto y conviven."""
    from motor import VERSION
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{puerto}/api/estado', timeout=20) as r:
            return r.headers.get('Server', '').startswith('GeoMapLab') and json.load(r).get('version') == VERSION
    except (OSError, ValueError):
        return False


def main():
    from motor import portero as S
    from motor.idioma import i18n
    from motor.nucleo import DATOS
    from motor.sistema import navegador, perfil
    propio, puerto = None, S.PUERTO
    for puerto in range(S.PUERTO, S.PUERTO + 10):
        try:
            propio = S.arrancar(puerto)
            break
        except OSError:
            if ya_abierto(puerto):
                break                                                 # ya hay una ventana: se abre otra sobre el mismo motor
    else:
        raise RuntimeError(i18n('No encontré un puerto libre para GeoMapLab.'))
    url = f'http://127.0.0.1:{puerto}/'
    if '--sin-ventana' in sys.argv:
        print(url, flush=True)
        while True:
            time.sleep(3600)
    nav = navegador()
    if nav:
        v = subprocess.Popen([str(nav), f'--app={url}', f'--user-data-dir={perfil(nav, DATOS)}', '--start-maximized', *LIGERO])
        if propio:
            while v.poll() is None and (sys.platform != 'darwin' or S.TALLER.activo or time.time() - S.ultimo_latido < 150):
                time.sleep(1)                                         # en macOS el navegador sigue abierto sin ventanas: manda el latido de la página
            if v.poll() is None:
                v.terminate()
            while S.TALLER.activo:     # cerrar la ventana no tira un mapa a medias
                time.sleep(2)
            # si el navegador soltó el proceso inicial, la página sigue latiendo
            while time.time() - S.ultimo_latido < 45:
                time.sleep(5)
    else:
        webbrowser.open(url)
        while propio and time.time() - S.ultimo_latido < 180:
            time.sleep(10)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        (RAIZ / 'datos').mkdir(exist_ok=True)
        (RAIZ / 'datos' / 'arranque.log').write_text(traceback.format_exc(), encoding='utf-8')
        try:
            from motor.idioma import i18n
            from motor.sistema import aviso
        except Exception:
            raise SystemExit(traceback.format_exc()) from None
        aviso(i18n('GeoMapLab no pudo abrir.') + '\n\n' + traceback.format_exc(limit=1)[-600:] + '\n\n' + i18n('Si acabas de copiar la carpeta a otra computadora, ejecuta primero «Instalar GeoMapLab.cmd».'))
