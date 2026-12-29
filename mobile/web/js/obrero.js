/* El motor: Python completo dentro de un Worker. Todo lo que pide es síncrono, como en escritorio; mientras calcula, la página sigue libre. */
import { nucleos } from './nucleos.js';
import { montar } from './natfs.js';

const papel = new URL(self.location).searchParams.get('papel');
const sello = papel + '-' + Math.random().toString(36).slice(2, 8);        // que lo escrito por un motor anterior no se confunda con lo de este
let prueba = false, py, entrada, refrescar = [], escritos = 0, confirmados = 0, sinRed = 0;

/* ------------------------------------------------------------ puente síncrono con la parte nativa */
function nat(que, params = {}, tipo = 'arraybuffer') {
  const x = new XMLHttpRequest();
  x.open('GET', '/_n/' + que + '?' + new URLSearchParams(params), false);
  x.setRequestHeader('X-GeoMapLab', '1');
  if (tipo) x.responseType = tipo;
  x.send();
  if (x.status !== 200) throw new Error(x.status === 404 ? 'no existe' : `puente ${que}: ${x.status}`);
  return x;
}
const bytes = (que, params) => new Uint8Array(nat(que, params).response || new ArrayBuffer(0));
const json = (que, params) => JSON.parse(nat(que, params, 'text').responseText || 'null');
function sincronizar() {
  if (confirmados === escritos) return;
  const r = json('sincronizar', { papel: sello, n: escritos }); confirmados = escritos;
  if (r?.error) throw new Error(r.error);
}
const base64 = b => { if (b.toBase64) return b.toBase64(); let s = ''; for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000)); return btoa(s); };
const PARTE = 3 << 20;                                                 // múltiplo de 3: cada parte es base64 completa
function escribir(raiz, ruta, b) {
  for (let i = 0; i === 0 || i < b.length; i += PARTE) postMessage({ t: 'escribir', papel: sello, raiz, ruta, inicio: i === 0, fin: i + PARTE >= b.length, n: ++escritos, b64: base64(b.subarray(i, i + PARTE)) });
  if (escritos - confirmados > 12) sincronizar();                      // que no se junten en memoria
}
const disco = {
  lista: raiz => { sincronizar(); return json('lista', { raiz }); },
  leer: (raiz, ruta) => { sincronizar(); return bytes('leer', { raiz, ruta }); },
  escribir, orden: (raiz, que, ruta, a = '') => { sincronizar(); nat('orden', { raiz, que, ruta, a }, null); },
};

const marcas = [], marca = que => marcas.push([que, Math.round(performance.now())]);
async function abrir() {
  const { loadPyodide } = await import('../py/pyodide.mjs');
  const pedir = async u => { const r = await fetch(u); if (!r.ok) throw new Error(u + ' ' + r.status); return r.arrayBuffer(); };
  // el motor completo se arma mientras bajan sus piezas
  const [p, motor, base, calculo] = await Promise.all([
    loadPyodide({ indexURL: new URL('../py/', self.location).href, env: { HOME: '/home/pyodide', PYTHONDONTWRITEBYTECODE: '1', TZ: Intl.DateTimeFormat().resolvedOptions().timeZone }, stdout: t => console.log(t), stderr: t => console.warn(t) }),
    pedir('../py/motor.zip'), pedir('../py/base.zip'), papel === 'taller' ? pedir('../py/calculo.zip') : null,
  ]);
  py = p; marca('descargado y pyodide listo');
  for (const z of [base, motor]) py.unpackArchive(z, 'zip', { extractDir: '/' });
  if (calculo) {
    py.unpackArchive(calculo, 'zip', { extractDir: '/' });
    const L = '/lib/python3.14/site-packages/';                        // copias idénticas que no viajan (tools/compilar.mjs)
    for (const [a, b] of [['rasterio/proj_data/proj.db', 'pyproj/proj_dir/share/proj/proj.db'], ['rasterio.libs/libproj.so', 'pyproj.libs/libproj.so'], ['rasterio.libs/libgeos.so', 'shapely.libs/libgeos.so'], ['rasterio.libs/libgeos_c.so', 'shapely.libs/libgeos_c.so']]) py.FS.symlink(L + b, L + a);
  }
  marca('desempacado');
  const info = json('info', { papel }); prueba = info.plataforma === 'prueba';
  refrescar = [montar(py._module, { raiz: 'datos', punto: '/gml/datos', ...disco }), montar(py._module, { raiz: 'resultados', punto: '/home/pyodide/GeoMapLab', ...disco })];
  let visto = 0, cancelado = false;
  marca('disco');
  py.registerJsModule('gml_js', {
    info: () => JSON.stringify(info),
    espera: ms => { while (ms > 0) { nat('espera', { ms: Math.min(ms, 1000) }, null); ms -= 1000; if (json('cancelado')) return; } },
    libre: () => json('libre'),
    clave: (que, k, v) => { if (que === 'guardar') { postMessage({ t: 'clave', k, v, n: ++escritos, papel: sello }); sincronizar(); return true; } return json('clave', { que, k }); },
    cancelado: () => { const n = performance.now(); if (n - visto > 250) { visto = n; cancelado = papel === 'taller' && json('cancelado'); } return cancelado; },
    progreso: s => postMessage({ t: 'progreso', trabajo: s }),
    pedir: d => { const x = nat('red', { q: d }), h = k => x.getResponseHeader(k); return { estado: +h('X-Estado'), tipo: h('X-Tipo'), rango: h('X-Rango'), cuerpo: new Uint8Array(x.response) }; },
    lote: d => bytes('lote', { q: d }),
    paquete: (a, b) => bytes('paquete', { a, b }),
    ...nucleos(py._module),
  });
  py.runPython(`import sys, os\nsys.path.insert(0, '/gml')\nos.chdir('/gml')\nos.environ['GML_IDIOMA'] = ${JSON.stringify(info.idioma || 'en')}\nfrom motor import entrada`);
  entrada = py.pyimport('motor.entrada'); marca('entrada');
}
const listo = abrir().then(() => postMessage({ t: 'listo', marcas }), e => { console.error(e); postMessage({ t: 'muerto', error: String(e?.message || e).slice(0, 2000) }); throw e; });

let turno = listo;
onmessage = ({ data: d }) => { turno = turno.then(() => atender(d)).catch(e => {
  console.error(e);
  const error = String(e?.message || e).slice(-1500);
  if (d.contestado) postMessage({ t: 'fin', trabajo: JSON.stringify({ estado: 'error', error }) }); else postMessage({ id: d.id, cod: 500, v: { error } });
  if (/memory|abort|fatal|unreachable/i.test(String(e))) postMessage({ t: 'muerto', error: error.slice(0, 500) });
}); };
function atender(d) {
  const { id, metodo, ruta, cuerpo, refresca, corre } = d;
  if (refresca) refrescar.forEach(f => f());
  if (ruta === 'py' && prueba) { const v = py.runPython(cuerpo); postMessage({ id, cod: 200, v: v?.toJs ? String(v) : v ?? null }); return; }
  if (ruta === 'precargar') { entrada.precargar(); postMessage({ id, cod: 200, v: {} }); return; }
  const [cod, v] = JSON.parse(entrada.atender(metodo, ruta, JSON.stringify(cuerpo ?? {})));
  sincronizar();
  postMessage({ id, cod, v }); d.contestado = true;
  if (corre && cod === 200) {
    const t = entrada.correr();
    sincronizar();
    postMessage({ t: 'fin', trabajo: t, memoria: py._module.HEAPU8.length });
  }
}
