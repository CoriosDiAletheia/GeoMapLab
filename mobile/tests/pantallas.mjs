/* Recorre la app como la vería un teléfono y guarda fotos.   node tests/pantallas.mjs [carpeta] */
import fs from 'fs';
import { abrir } from './navegador.mjs';
const d = process.argv[2] || 'build/fotos'; fs.mkdirSync(d, { recursive: true });
const n = await abrir('http://127.0.0.1:46200/'); const t0 = Date.now(), T = () => ((Date.now() - t0) / 1000).toFixed(1) + ' s';
n.alAviso(t => { if (!/^(log|info|debug)/.test(t)) console.log(T(), '|', t.slice(0, 300)); });
const ya = ms => new Promise(r => setTimeout(r, ms)), foto = k => n.foto(`${d}/${k}.jpg`);
try {
  await ya(3500); await foto('01_inicio'); console.log(T(), 'mapas en el catálogo:', await n.correr('EST.catalogo.length'));
  await n.correr(`(async () => { while (!motorListo) await new Promise(r => setTimeout(r, 200)); })()`); console.log(T(), 'motor listo');
  await n.correr(`(async () => { if (!(await api('areas')).length) await api('areas', { tipo: 'circulo', centro: [19.5126, -103.6174], radio_m: 2500, nombre: 'Volcán de Colima' }); await cargarAreas(); if (izq.classList.contains('cerrado')) abrirIzq('areas'); else vistaAreas(); })()`); await ya(1500); await foto('02_areas');
  for (const [i, p] of ['generar', 'infra', 'capas', 'resultados', 'ajustes'].entries()) { await n.correr(`abrirIzq('${p}')`); await ya(p === 'infra' ? 6000 : 1800); await foto(`0${i + 3}_${p}`); }
  await n.correr(`$('#izq').dataset.alto='alto'; dispatchEvent(new Event('resize')); abrirIzq('generar')`); await ya(900); await foto('08_generar_alto');
  await n.correr(`Movil.encoger(); $('#m-sitio').click()`); await ya(5000); await foto('09_sitio');
  await n.correr(`cerrarDer(); empezarDibujo('poligono')`); await ya(700); await n.toque(120, 300); await n.toque(300, 320); await n.toque(220, 480); await ya(500); await foto('10_dibujo');
  await n.correr(`terminarDibujo(); ponerTema('noche'); abrirIzq('areas')`); await ya(900); await foto('11_noche');
  console.log(T(), 'desborde horizontal:', await n.correr(`JSON.stringify($$('#izq .hoja:not([hidden]) *').filter(e => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 5).map(e => e.outerHTML.slice(0, 90)))`));
} catch (e) { console.log('FALLÓ', e.message.slice(0, 600)); await foto('99_fallo').catch(() => null); }
await n.cerrar();
