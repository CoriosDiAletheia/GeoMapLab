"""Hace los mapas de prueba con el motor de escritorio, en una copia aparte, para compararlos con los del teléfono.   python referencia.py clave…"""
import json, os, shutil, sys, time
from pathlib import Path
M = Path(__file__).resolve().parent.parent
os.environ.update(GML_SERVICIO_CLAVES='GeoMapLab-pruebas', GML_IDIOMA='es')
grupo, claves = sys.argv[1], sys.argv[2:]
D = M / 'build' / f'escritorio_{grupo}'
if not D.exists():
    shutil.copytree(M.parent / 'versions' / '1.2.2', D, ignore=shutil.ignore_patterns('datos', '__pycache__', 'Resultados'))
sys.path.insert(0, str(D))
import motor.nucleo as N
(D / 'res').mkdir(exist_ok=True)
N.guardar_config({'resultados': str(D / 'res')})
from motor import areas as A, catalogo as C, infra as I
from motor.productos import Generador
C.traducir()
I.BASE = Path(os.environ.get('GML_INFRA', 'infraestructura.sqlite'))
esc = json.loads((M / 'tests' / os.environ.get('GML_ESCENA', 'escena.json')).read_text(encoding='utf-8'))
N.escribir_json(N.DATOS / 'areas.json', [])
a = A.guardar(esc['area'])
t0 = time.time()
g = Generador(None, a, claves, esc['opciones'])
def fn(tr):
    g.tr = tr
    return g.correr()
if __name__ == '__main__':
    t = N.COLA.lanzar(N.Trabajo('generar', a['nombre'], a['medidas']['centro'], a['medidas']['caja']), fn)
    while t.estado == 'activo':
        time.sleep(.2)
    print(grupo, t.estado, t.error, [h['clave'] for h in (t.resultado or {}).get('hechos', [])], (t.resultado or {}).get('fallos'), f'{time.time() - t0:.0f} s')
