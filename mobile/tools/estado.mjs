/* El primer estado de la página (catálogo, colores, resumen de infraestructura) se deja hecho: la app abre sin esperar al motor.
   node tools/estado.mjs CARPETA_PYODIDE MOTOR.zip CARPETA_WWW */
import fs from 'fs';
import path from 'path';
import { pathToFileURL } from 'url';
const [piezas, motor, www] = process.argv.slice(2).map(p => path.resolve(p));
const { loadPyodide } = await import(pathToFileURL(path.join(piezas, 'pyodide.mjs')).href);
const py = await loadPyodide({ indexURL: piezas + path.sep });
py.unpackArchive(new Uint8Array(fs.readFileSync(motor)), 'zip', { extractDir: '/' });
const infra = path.join(www, 'infra.bin');
let indice = new Uint8Array(0);
if (fs.existsSync(infra) && fs.statSync(infra).size) {
  const b = fs.readFileSync(infra), o = Number(b.readBigUInt64LE(4)), n = b.readUInt32LE(12);
  indice = new Uint8Array(b.subarray(o, o + n));
}
py.registerJsModule('gml_js', { info: () => '{}', libre: () => 0, cancelado: () => false, clave: () => '', progreso: () => null, espera: () => null });
py.globals.set('INDICE', py.toPy(indice));
for (const idioma of ['en', 'es']) {
  const e = py.runPython(`
import json, os, sys, zlib
os.environ['GML_IDIOMA'] = '${idioma}'
if '/gml' not in sys.path:
    sys.path.insert(0, '/gml')
from motor import entrada, idioma as _i
_i.fijar('${idioma}')
_c = json.loads(zlib.decompress(bytes(INDICE)))['catalogo'] if len(INDICE) else {'lista': False, 'categorias': []}
entrada.P.infra_catalogo = lambda: _c
json.dumps(entrada.estado(), ensure_ascii=False, separators=(',', ':'))
`);
  fs.writeFileSync(path.join(www, `estado.${idioma}.json`), e);
}
