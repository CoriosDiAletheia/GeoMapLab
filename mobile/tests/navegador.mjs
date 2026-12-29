/* Abre Edge o Chrome sin ventana y corre código en la página servida por tools/servidor.py. Lo usan las demás pruebas. */
import { spawn } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';
const CAND = ['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'];
export async function abrir(url, { ancho = 412, alto = 915, dpr = 2.6, movil = true, puerto = 9300 + Math.floor(Math.random() * 600) } = {}) {
  const perfil = fs.mkdtempSync(path.join(os.tmpdir(), 'gmlnav-'));
  const p = spawn(CAND.find(fs.existsSync), ['--headless=new', `--remote-debugging-port=${puerto}`, `--user-data-dir=${perfil}`, '--no-first-run', '--no-default-browser-check', '--use-angle=swiftshader-webgl', '--enable-unsafe-swiftshader', `--window-size=${ancho},${alto}`, 'about:blank'], { stdio: 'ignore' });
  let lista; for (let i = 0; i < 60 && !lista; i++) { await new Promise(r => setTimeout(r, 200)); lista = await fetch(`http://127.0.0.1:${puerto}/json`).then(r => r.json()).catch(() => null); }
  const ws = new WebSocket(lista.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => { ws.onopen = r; });
  let n = 0; const espera = new Map(), registro = [], avisar = [];
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data);
    if (m.id) { const e = espera.get(m.id); espera.delete(m.id); m.error ? e[1](new Error(m.error.message)) : e[0](m.result); return; }
    if (m.method === 'Runtime.consoleAPICalled') { const t = m.params.type + ': ' + m.params.args.map(a => a.value ?? a.description ?? a.unserializableValue ?? '').join(' '); registro.push(t); avisar.forEach(f => f(t)); }
    if (m.method === 'Runtime.exceptionThrown') { const t = 'excepción: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); registro.push(t); avisar.forEach(f => f(t)); }
  };
  const cdp = (method, params = {}) => new Promise((ok, mal) => { espera.set(++n, [ok, mal]); ws.send(JSON.stringify({ id: n, method, params })); });
  await cdp('Runtime.enable'); await cdp('Page.enable');
  if (movil) { await cdp('Emulation.setDeviceMetricsOverride', { width: ancho, height: alto, deviceScaleFactor: dpr, mobile: true }); await cdp('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 }); }
  const cargada = new Promise(r => { const f = ws.onmessage; ws.onmessage = e => { f(e); if (JSON.parse(e.data).method === 'Page.loadEventFired') r(); }; });
  await cdp('Page.navigate', { url }); await cargada;
  const correr = async (codigo, arg) => {
    const r = await cdp('Runtime.evaluate', { expression: typeof codigo === 'function' ? `(${codigo})(${JSON.stringify(arg ?? null)})` : codigo, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const foto = async (ruta, extra = {}) => fs.writeFileSync(ruta, Buffer.from((await cdp('Page.captureScreenshot', { format: 'jpeg', quality: 80, ...extra })).data, 'base64'));
  const toque = async (x, y) => { await cdp('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] }); await cdp('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); };
  let tope;
  const cerrar = async () => { clearTimeout(tope); await cdp('Browser.close').catch(() => null); p.kill(); await new Promise(r => setTimeout(r, 400)); try { fs.rmSync(perfil, { recursive: true, force: true, maxRetries: 5 }); } catch { /* lo borra el sistema */ } };
  tope = setTimeout(async () => { console.log('TIEMPO AGOTADO', await correr('document.title').catch(() => '')); registro.slice(-6).forEach(t => console.log('  |', t.slice(0, 400))); await foto('build/agotado.jpg').catch(() => null); await cerrar(); process.exit(1); }, +(process.env.GML_LIMITE || 80) * 1000); tope.unref?.();
  return { cdp, correr, foto, toque, cerrar, registro, alAviso: f => avisar.push(f) };
}
/* Un obrero del motor manejado desde la prueba, con el mismo protocolo que js/puente.js. */
export const MOTOR = `
window.motor = papel => new Promise((ok, mal) => {
  const w = new Worker('/js/obrero.js?papel=' + papel, { type: 'module', name: papel }), pend = new Map(); let n = 0;
  const m = { w, avances: [], fin: null, pedir: (metodo, ruta, cuerpo, extra = {}) => new Promise((a, b) => { pend.set(++n, [a, b]); w.postMessage({ id: n, metodo, ruta, cuerpo, ...extra }); }),
    trabajo: (ruta, cuerpo) => new Promise((a, b) => { m.fin = a; m.pedir('POST', ruta, cuerpo, { corre: true, refresca: true }).catch(b); }) };
  w.onerror = e => mal(new Error('obrero: ' + e.message));
  w.onmessage = async ({ data: d }) => {
    if (d.t === 'listo') { m.marcas = d.marcas; return ok(m); }
    if (d.t === 'muerto') { console.error('muerto', d.error); mal(new Error(d.error)); m.fin?.({ estado: 'error', error: d.error }); return; }
    if (d.t === 'escribir') return void (m.cola = (m.cola || Promise.resolve()).then(() => fetch('/_n/escribir', { method: 'POST', body: JSON.stringify(d) })));
    if (d.t === 'clave') return void fetch('/_n/clave', { method: 'POST', body: JSON.stringify(d) });
    if (d.t === 'progreso') { m.avances.push(d.trabajo); m.ultimo = d.trabajo; return; }
    if (d.t === 'fin') { m.memoria = d.memoria; m.fin?.(JSON.parse(d.trabajo)); return; }
    const p = pend.get(d.id); pend.delete(d.id); d.cod === 200 ? p[0](d.v) : p[1](new Error(d.cod + ' ' + d.v?.error));
  };
});`;
