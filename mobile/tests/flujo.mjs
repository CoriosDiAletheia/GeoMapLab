/* Genera mapas y un reporte desde la interfaz, como lo haría una persona.   node tests/flujo.mjs mapas|reporte */
import { abrir } from './navegador.mjs';
const n = await abrir('http://127.0.0.1:46200/'), t0 = Date.now(), T = () => ((Date.now() - t0) / 1000).toFixed(1) + ' s', ya = ms => new Promise(r => setTimeout(r, ms));
n.alAviso(t => { if (!/^(log|info|debug)/.test(t)) console.log(T(), '|', t.slice(0, 300)); });
const foto = k => n.foto(`build/fl_${k}.jpg`), que = process.argv[2] || 'mapas';
await ya(3000);
await n.correr(`(async () => { while (!motorListo) await new Promise(r => setTimeout(r, 200)); })()`); console.log(T(), 'motor');
const fin = `(async () => { while (Motor.trabajo?.estado === 'activo' || !Motor.trabajo) await new Promise(r => setTimeout(r, 200)); const t = Motor.trabajo; return JSON.stringify([t.estado, t.error, t.segundos, t.resultado?.fallos, t.resultado?.pdf]); })()`;
if (que === 'mapas') {
  await n.correr(`G.sel = new Set(['sombra', 'cobertura', 'mosaico']); G.o.res_todas = null; mostrarIzq('generar')`); await ya(1500); await foto('1_plan');
  console.log(T(), await n.correr(`$('#g-total').textContent + ' ' + $$('#g-planes .plan').map(p => p.innerText.replace(/\\s+/g, ' ')).join(' / ')`));
  await n.correr(`$('#g-ir').click()`); await ya(3500); await foto('2_captura'); await ya(9000); await foto('3_captura');
  await n.correr(`$('#busy-fondo').click()`); await ya(700); await foto('4_mini');
  console.log(T(), await n.correr(fin)); await ya(2500); await foto('5_resultados');
  await n.correr(`$('#r-lista [data-v]').click()`); await ya(2500); await foto('6_lamina'); await n.correr('cerrarVisor()');
  await n.correr(`Movil.abrirRuta('')`); await ya(500); await n.correr(`$('#archivos .a-ir').click()`); await ya(600); await n.correr(`$$('#archivos .a-ir')[1].click()`); await ya(900); await foto('7_archivos');
} else {
  await n.correr(`void arrancar('reporte', { area: E.areas[0].id, opciones: { distancias_m: [1000, 5000], filtros: {}, mapas: true, relieve: '' } })`); await ya(6000); await foto('8_reporte');
  console.log(T(), await n.correr(fin)); await ya(1000); await foto('9_listo');
  console.log(await n.correr(`JSON.stringify([Motor.trabajo.resultado?.elementos, Motor.trabajo.resultado?.html])`));
}
await n.cerrar();
