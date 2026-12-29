/* Qué librerías grandes no se cargaron después de usar cada familia de mapas.   node tests/sobra.mjs */
import fs from 'fs';
import { abrir, MOTOR } from './navegador.mjs';
const esc = JSON.parse(fs.readFileSync(new URL('./escena.json', import.meta.url)));
const n = await abrir('http://127.0.0.1:46200/qr.png'); await n.correr(MOTOR);
console.log(await n.correr(async esc => {
  const m = await motor('taller'); await m.pedir('POST', 'precargar', {}); const a = (await m.pedir('GET', 'areas', {}))[0];
  setInterval(() => { document.title = m.ultimo || ''; }, 500); const t = await m.trabajo('generar', { area: a.id, claves: ['humedad_suelo', 'curvas', 'lineas', 'volumen', 'recarga'], opciones: esc.opciones });
  const s = await m.pedir('POST', 'py', `
import sys, os, json
usa = {getattr(m, '__file__', None) for m in list(sys.modules.values())}
fs = []
for r, _, ns in os.walk('/lib/python3.14/site-packages'):
    for n in ns:
        p = r + '/' + n
        fs.append((os.path.getsize(p), p[31:], p in usa))
json.dumps({'total': sum(f[0] for f in fs) / 1e6, 'sin_usar': sum(f[0] for f in fs if not f[2]) / 1e6, 'grandes': [(round(a / 1e6, 1), b) for a, b, c in sorted(fs, reverse=True) if not c][:40]})`);
  return JSON.stringify([t.estado, t.resultado?.fallos]) + '\n' + JSON.parse(s).total + ' ' + JSON.parse(s).sin_usar + '\n' + JSON.parse(s).grandes.map(x => x.join(' ')).join('\n');
}, esc));
await n.cerrar();
