import { abrir, MOTOR } from './navegador.mjs';
const n = await abrir('http://127.0.0.1:46200/qr.png'); n.alAviso(t => console.log('  |', t.slice(0, 700)));
try {
  await n.correr(MOTOR);
  console.log(await n.correr(async () => {
    const t0 = performance.now(), m = await motor('ligero'), r = { abrir: Math.round(performance.now() - t0) }; window.L = m;
    const e = await m.pedir('GET', 'estado', {}); r.estado = Math.round(performance.now() - t0); r.version = e.version; r.mapas = e.catalogo.length; r.infra = e.infra.total;
    const a = await m.pedir('POST', 'areas', { tipo: 'circulo', centro: [19.5126, -103.6174], radio_m: 2500, nombre: 'Volcán de Colima' }); r.area = a.medidas.area_m2; r.id = a.id; r.areaMs = Math.round(performance.now() - t0);
    r.lista = (await m.pedir('GET', 'areas', {})).length;
    r.plan = (await m.pedir('POST', 'estimar', { area: a.id, claves: ['mosaico', 'sombra', 'ndvi', 'drenaje'], opciones: {} })).map(p => [p.clave, p.p, p.w, p.p_min, p.descarga_mb]);
    return JSON.stringify(r, null, 1);
  }));
} catch (e) { console.log('FALLÓ', e.message.slice(0, 1500)); }
await n.cerrar();
