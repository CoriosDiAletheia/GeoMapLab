import { abrir } from './navegador.mjs';
const n = await abrir('http://127.0.0.1:46200/', { ancho: 360, alto: 740 }); const ya = ms => new Promise(r => setTimeout(r, ms));
n.alAviso(t => { if (!/^(log|info|debug)/.test(t)) console.log('|', t.slice(0, 300)); });
await ya(6000);
const q = `JSON.stringify({ el: [3, 60, 90].map(y => { const e = document.elementFromPoint(20, y); return e?.tagName + '#' + e?.id + '.' + e?.className; }), map: $('#map').getBoundingClientRect().toJSON(), lienzo: map.getCanvas().getBoundingClientRect().toJSON(), c: [map.getCanvas().width, map.getCanvas().height], barra: $('#barra').getBoundingClientRect().height, sc: [scrollY, $('#app').scrollTop, document.body.scrollTop], bg: getComputedStyle($('#map')).backgroundColor })`;
for (const p of ['areas', 'generar', 'infra']) { await n.correr(`mostrarIzq('${p}')`); await ya(1800); console.log(p, await n.correr(q)); await n.foto(`build/fr_${p}.jpg`); }
await n.cerrar();
