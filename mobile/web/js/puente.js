'use strict';
/* Reemplaza al servidor de escritorio: lo que la página pedía por /api/ lo contesta el motor, que vive en dos obreros.
   «ligero» está siempre abierto y atiende la interfaz; «taller» hace los mapas y se cierra cuando deja de usarse para devolver la memoria. */
const Motor = (() => {
  const REPOSO = 150000;
  const abiertos = {};
  let trabajo = null, reloj = 0;
  function abrir(papel) {
    if (abiertos[papel]) return abiertos[papel];
    const w = new Worker('js/obrero.js?papel=' + papel, { type: 'module', name: papel }), pend = new Map(); let n = 0;
    const m = abiertos[papel] = { w, listo: null, vivo: true,
      pedir(metodo, ruta, cuerpo, extra) { return new Promise((ok, mal) => { if (!m.vivo) return mal(new Error(i18n('El motor de cálculo se cerró de golpe, quizá por falta de memoria. Inténtalo de nuevo con un píxel mayor.'))); pend.set(++n, [ok, mal]); w.postMessage({ id: n, metodo, ruta, cuerpo, ...extra }); }); } };
    const morir = motivo => {
      if (!m.vivo) return; m.vivo = false; w.terminate(); if (abiertos[papel] === m) delete abiertos[papel];
      console.error('motor', papel, motivo);
      const e = new Error(i18n('El motor de cálculo se cerró de golpe, quizá por falta de memoria. Prueba con un píxel mayor o menos mapas a la vez.'));
      pend.forEach(p => p[1](e)); pend.clear();
      if (papel === 'taller' && trabajo?.estado === 'activo') terminar({ ...trabajo, estado: 'error', error: e.message });
    };
    m.listo = new Promise((ok, mal) => {
      w.onerror = e => { mal(new Error(e.message)); morir(e.message); };
      w.onmessage = ({ data: d }) => {
        if (d.t === 'escribir') return Nativo.escribir(d);
        if (d.t === 'progreso') { const t = JSON.parse(d.trabajo); trabajo = t.estado === 'listo' ? { ...t, estado: 'activo' } : t; return; }   // «listo» lo dice «fin», cuando ya están los archivos y el PDF
        if (d.t === 'fin') { const t = JSON.parse(d.trabajo); if (d.memoria > 9e8) m.cansado = true; return void terminar(t?.id ? t : { ...trabajo, ...t }); }
        if (d.t === 'clave') return Nativo.clave(d);
        if (d.t === 'listo') return ok();
        if (d.t === 'muerto') { mal(new Error(d.error)); return morir(d.error); }
        const p = pend.get(d.id); if (!p) return; pend.delete(d.id);
        d.cod === 200 ? p[0](d.v) : p[1](new Error(d.v?.error || i18n('Error del motor.')));
      };
    });
    m.listo.catch(() => null);
    m.morir = morir;
    return m;
  }
  function cerrar(papel) { const m = abiertos[papel]; if (m) { m.vivo = false; m.w.terminate(); delete abiertos[papel]; } }
  function descansar() { clearTimeout(reloj); reloj = setTimeout(() => { if (trabajo?.estado !== 'activo') cerrar('taller'); }, REPOSO); }
  async function terminar(t) {
    // el PDF del reporte lo imprime el teléfono; el trabajo no se da por terminado hasta que está
    if (t.estado === 'listo' && t.tipo === 'reporte' && !t.resultado.pdf) {
      trabajo = { ...t, estado: 'activo', texto: i18n('Guardando el PDF') };
      const pdf = t.resultado.html.replace(/\.html$/, '.pdf');
      try { if (await Nativo.llamar('pdf', t.resultado.html, pdf)) t.resultado.pdf = pdf; } catch (e) { console.warn('pdf', e); }
    }
    trabajo = t; Nativo.llamar('servicio', false, '');
    if (document.hidden && t.estado !== 'cancelado') Nativo.llamar('aviso', t.titulo || 'GeoMapLab', t.estado === 'listo' ? i18n('Listo. Toca para verlo.') : t.error || i18n('No se pudo terminar'));
    if (abiertos.taller?.cansado) cerrar('taller'); else descansar();
  }
  async function lanzar(ruta, cuerpo) {
    if (trabajo?.estado === 'activo') throw new Error(i18n('Ya hay un trabajo en marcha. Espera a que termine o cancélalo.'));
    clearTimeout(reloj); await Nativo.llamar('cancelar', false);
    const m = abrir('taller'); await m.listo.catch(() => { throw new Error(i18n('El motor de cálculo no pudo abrir. Cierra otras aplicaciones y vuelve a intentarlo.')); });
    trabajo = null;
    const t = await m.pedir('POST', ruta, cuerpo, { refresca: true, corre: true });
    Nativo.llamar('servicio', true, t.titulo || 'GeoMapLab');
    return trabajo ||= t;
  }
  return {
    get trabajo() { return trabajo; }, get ocupado() { return trabajo?.estado === 'activo'; },
    lanzar, cerrar, abrir,
    calentar() { if (this.ocupado) return; const m = abrir('taller'); m.listo.then(() => m.pedir('POST', 'precargar', {})).catch(() => null); descansar(); },
    async taller(ruta, cuerpo) { clearTimeout(reloj); const m = abrir('taller'); await m.listo; try { return await m.pedir('POST', ruta, cuerpo, { refresca: true }); } finally { descansar(); } },
    async ligero(metodo, ruta, cuerpo, refresca = false) { const m = abrir('ligero'); await m.listo; return m.pedir(metodo, ruta, cuerpo, { refresca }); },
  };
})();

/* Lo que la página necesita para abrir se contesta sin esperar al motor: el catálogo viene hecho y las áreas son un archivo. */
let motorListo = false;
const estadoRapido = async () => {
  const [e, libre] = await Promise.all([fetch(`estado.${IDIOMA}.json`).then(r => r.json()), Nativo.traer('libre').then(r => r.json()).catch(() => 0)]);
  return { ...e, claves: guardado.leer('claves-puestas', e.claves), libre_gb: Math.round(libre / 1e9) };
};
async function api(ruta, cuerpo) {
  const [r, q] = ruta.split('?'), metodo = cuerpo === undefined ? 'GET' : 'POST', datos = cuerpo ?? Object.fromEntries(new URLSearchParams(q || ''));
  if (r === 'trabajo') return Motor.trabajo;
  if (r === 'latido') return { ok: true };
  if (r === 'cancelar') { await Nativo.llamar('cancelar', true); return { ok: true }; }
  if (r === 'calentar') { Motor.calentar(); return { ok: true }; }
  if (r === 'abrir') return Movil.abrirRuta(datos.ruta || '');
  if (r === 'estado' && !motorListo) return estadoRapido();
  if (r === 'areas' && metodo === 'GET' && !motorListo) { try { return await (await Nativo.traer('leer', { raiz: 'datos', ruta: 'areas.json' })).json(); } catch { return []; } }
  if (r === 'generar' || r === 'reporte') return Motor.lanzar(r, datos);
  if (r === 'miniaturas') return { nuevas: 0 };                        // en el teléfono siempre se hacen con el mapa
  if (r === 'claves/probar') return Motor.taller(r, datos);
  if (r === 'config' && datos.idioma) { localStorage.setItem('idioma', datos.idioma); await Nativo.llamar('idioma', datos.idioma); return {}; }
  const v = await Motor.ligero(metodo, r, datos, r === 'resultados');
  if (r === 'estado') guardado.poner('claves-puestas', v.claves);
  return v;
}
/* Archivos que arma la propia página: libreta, fotos, láminas del sitio. */
async function guardarArchivo(nombre, datos, mime, { carpeta = i18n('Sitio'), grupo = '', callado = false } = {}) {
  const limpio = s => s.normalize('NFC').replace(/[<>:"/\\|?*\x00-\x1f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80);
  const ruta = [limpio(carpeta), grupo, limpio(nombre)].filter(Boolean).join('/'), b = new Uint8Array(await (datos instanceof Blob ? datos : new Blob([datos], { type: mime })).arrayBuffer()), P = 3 << 20;
  for (let i = 0; i === 0 || i < b.length; i += P) Nativo.escribir({ papel: 'pagina', n: 0, raiz: 'resultados', ruta, inicio: i === 0, fin: i + P >= b.length, b64: aBase64(b.subarray(i, i + P)) });
  if (callado) return ruta;
  const v = await dialogo(i18n('Guardado'), `<p><b>${esc(nombre)}</b><br>${i18n('está en la carpeta {0}.', esc(carpeta))}</p>`, [[i18n('Cerrar'), 'no'], [i18n('Compartir'), 'si', 'primario']]);
  if (v === 'si') Nativo.llamar('compartir', [ruta]).catch(e => avisar(e.message));
  return ruta;
}
