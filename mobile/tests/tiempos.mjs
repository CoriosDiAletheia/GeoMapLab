/* Cuánto tarda cada parte de abrir el motor de cálculo.   node tests/tiempos.mjs */
import { abrir, MOTOR } from './navegador.mjs';
const n = await abrir('http://127.0.0.1:46200/qr.png');
await n.correr(MOTOR);
const PY = `
import time, sys, builtins, json
_t, _pila, _suma = time.perf_counter, [], {}
_imp = builtins.__import__
def _mide(nombre, *a, **k):
    if nombre in sys.modules or not nombre.split('.')[0] in ('scipy','rasterio','PIL','contourpy','numpy','shapely','pyproj','attr','click','affine','concurrent','unittest','inspect','typing','importlib','email','http','xml','decimal','ctypes','sqlite3','html','csv','logging'):
        return _imp(nombre, *a, **k)
    t = _t(); _pila.append(0.0)
    try:
        return _imp(nombre, *a, **k)
    finally:
        d = _t() - t; h = _pila.pop()
        if _pila: _pila[-1] += d
        _suma[nombre] = _suma.get(nombre, 0) + d - h
builtins.__import__ = _mide
`;
console.log(await n.correr(async py => {
  const t0 = performance.now(), m = await motor('taller'), a = performance.now() - t0;
  await m.pedir('POST', 'py', py); const t1 = performance.now(); await m.pedir('POST', 'precargar', {}); const b = performance.now() - t1;
  const s = JSON.parse(await m.pedir('POST', 'py', 'builtins.__import__ = _imp\njson.dumps(sorted(((round(v, 3), k) for k, v in _suma.items()), reverse=True)[:22])'));
  return JSON.stringify({ abrir: Math.round(a), importar: Math.round(b), marcas: m.marcas, s });
}, PY));
await n.cerrar();
