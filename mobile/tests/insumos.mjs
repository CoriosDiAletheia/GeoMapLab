import fs from 'fs'; import { abrir, MOTOR } from './navegador.mjs';
const esc = JSON.parse(fs.readFileSync('tests/escena.json')), n = await abrir('http://127.0.0.1:46204/qr.png');
await n.correr(MOTOR);
const b = await n.correr(async ({ esc, py }) => {
  const m = await motor('taller'); await m.pedir('POST', 'precargar', {}); const a = (await m.pedir('GET', 'areas', {}))[0];
  await m.pedir('POST', 'py', "DONDE='/tmp/i.npz'\n" + py); await m.trabajo('generar', { area: a.id, claves: ['recarga'], opciones: esc.opciones });
  return m.pedir('POST', 'py', "import base64; base64.b64encode(open('/tmp/i.npz','rb').read()).decode()");
}, { esc, py: fs.readFileSync('tests/insumos.py', 'utf8') });
fs.writeFileSync('build/i_movil.npz', Buffer.from(b, 'base64')); await n.cerrar();
