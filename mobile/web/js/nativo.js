'use strict';
/* Lo que hace el teléfono y no la página: archivos, compartir, ubicación, PDF, avisos. Una sola cara para Android, iOS y el servidor de prueba. */
const Nativo = (() => {
  const and = window.GMLAndroid, ios = window.webkit?.messageHandlers?.gml, espera = new Map(); let n = 0;
  const post = (ruta, v) => fetch('/_n/' + ruta, { method: 'POST', body: JSON.stringify(v) });
  const PRUEBA = {
    ubicacion: () => new Promise((ok, mal) => navigator.geolocation.getCurrentPosition(p => ok({ lat: p.coords.latitude, lon: p.coords.longitude, alt: p.coords.altitude, precision: p.coords.accuracy }), e => mal(new Error(e.message)))),
    abrir: r => window.open('/resultados/' + r.split('/').map(encodeURIComponent).join('/')), web: u => window.open(u), imprimir: () => window.print(), cancelar: si => post('cancelar', { si }), clave: (k, v) => post('clave', { k, v }),
  };
  function llamar(metodo, ...args) {
    if (!and && !ios) return Promise.resolve(PRUEBA[metodo]?.(...args));
    return new Promise((ok, mal) => {
      espera.set(++n, [ok, mal]);
      if (and) and.llamar(n, metodo, JSON.stringify(args)); else ios.postMessage({ id: n, metodo, args });
    });
  }
  let cola = Promise.resolve();
  return {
    plataforma: and ? 'android' : ios ? 'ios' : 'prueba', llamar,
    /* La parte nativa contesta aquí. */
    _r(id, bien, valor) { const p = espera.get(id); if (!p) return; espera.delete(id); bien ? p[0](valor) : p[1](new Error(valor || 'nativo')); },
    /* Un pedazo de archivo que escribió el motor. Van en orden y nadie espera: el motor pregunta cuando le hace falta. */
    escribir(d) {
      if (and) and.escribir(d.papel, d.n, d.raiz, d.ruta, d.inicio, d.fin, d.b64);
      else if (ios) ios.postMessage({ metodo: 'escribir', args: [d.papel, d.n, d.raiz, d.ruta, d.inicio, d.fin, d.b64] });
      else cola = cola.then(() => post('escribir', d)).catch(e => console.error(e));
    },
    clave(d) { if (and) and.clave(d.papel, d.n, d.k, d.v); else if (ios) ios.postMessage({ metodo: 'clave', args: [d.papel, d.n, d.k, d.v] }); else post('clave', d); },
    async traer(que, params = {}) { const r = await fetch('/_n/' + que + '?' + new URLSearchParams(params), { headers: { 'X-GeoMapLab': '1' } }); if (!r.ok) throw new Error(que + ' ' + r.status); return r; },
  };
})();
/* La forma en que el resto de la página ya conocía al teléfono. */
window.AndroidBridge = { mantenerEncendido: si => Nativo.llamar('despierto', !!si), abrirWeb: u => Nativo.llamar('web', u), imprimir: nombre => Nativo.llamar('imprimir', nombre) };
