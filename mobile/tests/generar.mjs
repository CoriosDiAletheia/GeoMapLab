/* node tests/generar.mjs GRUPO clave…   hace los mapas con el motor móvil en el navegador */
import fs from 'fs';
import { abrir, MOTOR } from './navegador.mjs';
const [grupo, ...claves] = process.argv.slice(2), puerto = process.env.GML_PUERTO || 46200, esc = JSON.parse(fs.readFileSync(new URL('./' + (process.env.GML_ESCENA || 'escena.json'), import.meta.url)));
const n = await abrir(`http://127.0.0.1:${puerto}/qr.png`); n.alAviso(t => console.log('  |', t.slice(0, 900)));
const reloj = setTimeout(async () => { console.log('TIEMPO AGOTADO', await n.correr('window.L?.ultimo?.slice(0,600)').catch(() => '')); await n.cerrar(); process.exit(1); }, +(process.env.GML_LIMITE || 100) * 1000);
try {
  await n.correr(MOTOR);
  const r = await n.correr(async ({ esc, claves }) => {
    const t0 = performance.now(), s = () => +((performance.now() - t0) / 1000).toFixed(1), m = window.L = await motor('taller'), r = { abrir: s() };
    await m.pedir('POST', 'precargar', {}); r.precarga = s();
    for (const a of await m.pedir('GET', 'areas', {})) await m.pedir('POST', 'areas/borrar', { id: a.id });
    const a = await m.pedir('POST', 'areas', esc.area), b0 = await (await fetch('/_n/cuenta')).json();
    r.mapas = {};
    for (const k of claves) { const t1 = performance.now(), t = await m.trabajo('generar', { area: a.id, claves: [k], opciones: esc.opciones }); r.mapas[k] = [t.estado, t.error, +((performance.now() - t1) / 1000).toFixed(1) + ' s', Math.round(m.memoria / 1e6) + ' MB', t.resultado?.hechos?.[0]?.px, t.resultado?.fallos]; }
    const b1 = await (await fetch('/_n/cuenta')).json(); r.red = [(b1.bajado - b0.bajado) / 1e6, b1.peticiones - b0.peticiones];
    return r;
  }, { esc, claves });
  console.log(grupo, JSON.stringify(r, null, 1));
} catch (e) { console.log('FALLÓ', e.message.slice(0, 1500)); }
clearTimeout(reloj); await n.cerrar();
