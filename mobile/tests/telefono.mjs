/* Maneja la app instalada en un teléfono o emulador (APK de depuración) y hace mapas de verdad.   node tests/telefono.mjs paso [args] */
import { execFileSync } from 'child_process';
import fs from 'fs';
const ADB = process.env.ADB || 'adb', PK = 'io.github.coriosdialetheia.geomaplab';
const adb = (...a) => execFileSync(ADB, a, { maxBuffer: 1 << 28 });
const pid = adb('shell', 'pidof', PK).toString().trim().split(' ')[0];
adb('forward', 'tcp:9555', 'localabstract:webview_devtools_remote_' + pid);
const paginas = await (await fetch('http://127.0.0.1:9555/json')).json(), ws = new WebSocket(paginas.find(p => p.url.includes('index.html')).webSocketDebuggerUrl);
await new Promise(r => { ws.onopen = r; });
let n = 0; const espera = new Map();
ws.onmessage = ({ data }) => { const m = JSON.parse(data); if (m.id) { espera.get(m.id)(m); espera.delete(m.id); } else if (m.method === 'Runtime.exceptionThrown') console.log('| excepción', m.params.exceptionDetails.exception?.description?.slice(0, 300)); else if (m.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(m.params.type)) console.log('|', m.params.args.map(a => a.value ?? a.description).join(' ').slice(0, 300)); };
const cdp = (method, params = {}) => new Promise(ok => { espera.set(++n, ok); ws.send(JSON.stringify({ id: n, method, params })); });
await cdp('Runtime.enable');
export const correr = async c => { const r = (await cdp('Runtime.evaluate', { expression: c, awaitPromise: true, returnByValue: true })).result; if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
const foto = k => fs.writeFileSync(`build/tel_${k}.png`, adb('exec-out', 'screencap', '-p')), ya = ms => new Promise(r => setTimeout(r, ms));
const t0 = Date.now(), T = () => ((Date.now() - t0) / 1000).toFixed(1) + ' s';
const paso = process.argv[2], TOPE = +(process.env.GML_LIMITE || 85) * 1000;
setTimeout(() => { console.log('TIEMPO AGOTADO'); foto('agotado'); process.exit(1); }, TOPE);
const fin = `(async () => { while (Motor.trabajo?.estado === 'activo' || !Motor.trabajo) await new Promise(r => setTimeout(r, 200)); const t = Motor.trabajo; return JSON.stringify([t.estado, t.error, t.segundos, t.resultado?.fallos, t.resultado?.hechos?.map(h => [h.clave, h.px]), t.resultado?.pdf]); })()`;
await correr(`(async () => { while (typeof motorListo === 'undefined' || !motorListo) await new Promise(r => setTimeout(r, 200)); })()`); console.log(T(), 'motor listo; memoria', await correr('EST.movil.memoria_mb'), 'MB; tope', await correr('EST.tope_px / 1e6'), 'Mpx');
if (paso === 'area') { console.log(await correr(`(async () => { if (!(await api('areas')).length) await api('areas', { tipo: 'circulo', centro: [19.5126, -103.6174], radio_m: 2500, nombre: 'Volcán de Colima' }); await cargarAreas(); elegirArea(E.areas[0].id); return E.areas.length; })()`)); await ya(3000); foto('area'); }
if (paso === 'calculo') {                                             // sin la animación del satélite: un emulador sin tarjeta gráfica no la aguanta
  const [que, ...k] = process.argv.slice(3);
  await correr(que === 'generar' ? `G.sel = new Set(${JSON.stringify(k)}); G.o.res_todas = null; Motor.lanzar('generar', { area: E.area, claves: ${JSON.stringify(k)}, opciones: opciones() }).then(() => 1)`
    : `Motor.lanzar('reporte', { area: E.areas[0].id, opciones: { distancias_m: [1000, 5000], filtros: {}, mapas: true, relieve: '' } }).then(() => 1)`);
  console.log(T(), await correr(fin));
}
if (paso === 'mapas') {
  const k = process.argv.slice(3); await correr(`G.sel = new Set(${JSON.stringify(k)}); G.o.res_todas = null; mostrarIzq('generar')`); await ya(1200); foto('plan');
  await correr(`$('#g-ir').click()`); await ya(12000); foto('captura'); console.log(T(), 'mitad', await correr(`Motor.trabajo?.texto`));
  console.log(T(), await correr(fin)); await ya(3000); foto('resultados');
}
if (paso === 'reporte') { await correr(`void arrancar('reporte', { area: E.areas[0].id, opciones: { distancias_m: [1000, 5000], filtros: {}, mapas: true, relieve: '' } })`); console.log(T(), await correr(fin)); await ya(800); foto('reporte'); }
if (paso === 'js') console.log(await correr(process.argv[3]));
if (paso === 'foto') foto(process.argv[3]);
ws.close(); process.exit(0);
