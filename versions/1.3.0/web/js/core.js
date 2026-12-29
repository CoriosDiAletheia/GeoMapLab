'use strict';
/* Utilidades comunes: red, puente con Android, archivos, avisos. */
const VERSION = I18N.version;
const VERSION_APP = I18N.version;
const WEB = 'https://coriosdialetheia.github.io/integrity-research-program/';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const nativo = window.AndroidBridge || null;
const LOGO = 'M129 570.9L114.8 569.9L101.7 567.8L91.6 564.9L83 560.9L73.8 554.9L66.5 548.1L60.3 539.9L55.2 530L52 521.6L49.3 512L46.9 501.4L44.8 488.7L41.8 462.1L36 396.4L33.5 376.7L30.5 359.4L26.9 342.9L22.6 328.2L18.6 316.9L11 300.2L10 296.9L10.4 295.8L11.3 295.2L15.7 295.1L26.4 296.6L41.5 299.7L64.4 305.6L76 309.5L86.1 313.6L100.4 320.8L106.4 324.6L111.4 328.6L115 331.9L117.6 335.4L120.7 340.3L123.3 345.7L126 353L128.3 361.2L130.3 370.8L131.9 381.5L134.3 408.7L135.8 444.9L136.5 498.9L135.9 530.5L134.8 544L133.3 555.7L131.2 565.1L129 570.9ZM25.8 10L40 11L53.1 13.1L63.2 16L71.8 20L80.9 26L88.2 32.8L94.4 41L99.6 50.8L102.8 59.3L105.5 68.9L107.9 79.6L110 92.2L113 118.5L118.8 184.6L121.3 204.2L124.3 221.6L127.9 238L132.2 252.8L136.2 264L143.8 280.8L144.8 284.1L144.4 285.1L143.5 285.8L139 285.9L128.4 284.3L113.1 281.2L90.4 275.3L78.8 271.4L68.7 267.4L61.2 263.8L54.3 260.1L48.4 256.3L43.4 252.4L39.8 249L37.2 245.6L34.1 240.6L31.5 235.2L28.8 228L26.5 219.7L24.5 210.4L22.9 199.6L20.5 172.5L19 136.6L18.3 81.8L18.9 50.5L20 37L21.5 25.3L23.6 15.9L25.8 10Z';

/* Servicios sin CORS: pasan por el puente nativo (o por serve.py al probar en la computadora). */
const prox = url => '/proxy?u=' + encodeURIComponent(url);

async function api(ruta, cuerpo) {
  const r = await fetch('/api/' + ruta, cuerpo === undefined ? {} : { method: 'POST', headers: { 'X-GeoMapLab': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  const d = await r.json().catch(() => null);
  if (!r.ok) throw new Error(d?.error || i18n('El motor respondió {0}', r.status));
  return d;
}

async function pedir(url, opciones = {}, segundos = 45) {
  const corte = new AbortController();
  const t = setTimeout(() => corte.abort(), segundos * 1000);
  try {
    const r = await fetch(url, { ...opciones, signal: corte.signal });
    if (!r.ok) throw new Error(i18n('El servicio respondió {0}', r.status));
    return r;
  } catch (e) {
    throw new Error(e.name === 'AbortError' ? i18n('El servicio tardó demasiado') : e.message);
  } finally { clearTimeout(t); }
}
const pedirJSON = async (url, opciones, segundos) => (await pedir(url, opciones, segundos)).json();
const consulta = (base, params) => base + '?' + new URLSearchParams(params);
/* Las búsquedas de escenas se repiten idénticas cuando se encadenan funciones: se guardan diez minutos. */
const _stac = new Map();
async function buscarSTAC(cuerpo, url = 'https://earth-search.aws.element84.com/v1/search') {
  const clave = url + JSON.stringify(cuerpo).replace(/(\d{4}-\d\d-\d\d)T[\d:.]+Z/g, '$1'), viejo = _stac.get(clave);
  if (viejo && Date.now() - viejo.t < 600000) return viejo.v;
  const v = (await pedirJSON(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) })).features || [];
  _stac.set(clave, { t: Date.now(), v });
  return v;
}

const guardado = {
  leer: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  poner: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { avisar(i18n('No queda espacio para guardar. Exporta y borra puntos con foto.')); return false; } },
};

let avisoT;
function avisar(texto) {
  const t = $('#toast');
  t.textContent = texto; t.hidden = false;
  clearTimeout(avisoT); avisoT = setTimeout(() => { t.hidden = true; }, 4200);
}
/* ---------------------------------------------------------------- progreso de descarga */
class Cancelado extends Error { constructor() { super(i18n('Cancelado.')); this.name = i18n('Cancelado'); } }
const mb = n => (n / 1048576).toLocaleString(LOC, { minimumFractionDigits: n < 10485760 ? 1 : 0, maximumFractionDigits: n < 10485760 ? 1 : 0 });
const Descarga = {
  activa: false, cancelado: false, ctl: null, lote: null, satelite: '',
  teselas: 0, teselasTotal: 0, bytes: 0, bytesTotal: 0, nota: '', _marco: 0, _previstos: 0,
  iniciar() { this.activa = true; this.cancelado = false; this.ctl = new AbortController(); this.lote = null; this.reiniciar(); },
  reiniciar() { this.teselas = this.teselasTotal = this.bytes = this.bytesTotal = this._previstos = 0; this.nota = ''; this.satelite = ''; this.dibujar(); },
  terminar() { this.activa = false; this.ctl = null; this.lote = null; },
  cancelar() { if (!this.activa) return; this.cancelado = true; this.ctl?.abort(); this.dibujar(); },
  revisar() { if (this.cancelado) throw new Cancelado(); },
  get senal() { return this.ctl?.signal; },
  /* Suma lo que viene a continuación. Lo que ya se leyó sin estar previsto (las cabeceras de los archivos) cuenta como parte del total. */
  prever(teselas, bytes) {
    if (!this.activa) return;
    this.teselasTotal += teselas; this.bytesTotal += bytes + (this.bytes - this._previstos); this._previstos = this.bytes;
    this.dibujar();
  },
  tesela(n = 1) { if (!this.activa) return; this.teselas += n; this.dibujar(); },
  leido(n) { if (!this.activa) return; this.bytes += n; this.dibujar(); },
  completa() { if (!this.activa) return; this.teselas = this.teselasTotal = Math.max(this.teselas, this.teselasTotal); this.bytes = this.bytesTotal = Math.max(this.bytes, this.bytesTotal); this.dibujar(); },
  fraccion() {
    const bt = Math.max(this.bytesTotal, this.bytes), tt = Math.max(this.teselasTotal, this.teselas);
    if (bt > 0) return Math.min(1, this.bytes / bt);
    return tt > 0 ? Math.min(1, this.teselas / tt) : 0;
  },
  texto() {
    const tt = Math.max(this.teselasTotal, this.teselas), bt = Math.max(this.bytesTotal, this.bytes);
    if (this.remoto) return tt > 1 ? i18n('{0} de {1} bloques', this.teselas.toLocaleString(LOC), tt.toLocaleString(LOC)) : this.nota;
    if (!tt && !bt) return this.nota;
    return i18n('{0} de {1} teselas · {2} de {3} MB', this.teselas, tt, mb(this.bytes), mb(bt));
  },
  dibujar() {
    if (this._marco) return;
    this._marco = requestAnimationFrame(() => {
      this._marco = 0;
      const hay = this.activa && (this.teselasTotal || this.bytesTotal || this.bytes || this.nota);
      $('#busy-prog').hidden = !hay;
      if (hay) {
        const f = this.nota && !this.bytesTotal ? 1 : this.fraccion(), pct = Math.round(f * 100);
        $('#barra-i').style.width = pct + '%';
        $('#prog-texto').textContent = this.texto();
        $('#prog-pct').textContent = pct + ' %';
        $('#busy-barra').setAttribute('aria-valuenow', pct);
      }
      const lote = $('#busy-lote');
      lote.hidden = !this.lote;
      const clave = JSON.stringify([this.lote, Object.keys(this.listos || {})]);
      if (this.lote && clave !== this._clave) {                       // solo si cambió: así no se pierde el foco ni el lugar de la lista
        this._clave = clave;
        lote.innerHTML = this.lote.map(([nombre, est], i) => `<li class="${est}"><i></i>${this.listos?.[i]?.vista ? `<button type="button" data-listo="${i}" title="${i18n('Ver este mapa')}">${esc(nombre)}</button>` : esc(nombre)}</li>`).join('');
      }
      $('#busy-cancel').disabled = this.cancelado;
      $('#busy-cancel').textContent = this.cancelado ? i18n('Cancelando…') : i18n('Cancelar');
    });
  },
};
const cuadro = () => { Descarga.revisar(); return new Promise(r => requestAnimationFrame(() => setTimeout(r, 30))).then(() => Descarga.revisar()); };
let ocupados = 0;
async function ocupado(texto, trabajo, { cancelable = false } = {}) {
  if (ocupados++ === 0) Descarga.iniciar();
  $('#busy-text').textContent = texto; $('#busy').hidden = false;
  $('#busy-cancel').hidden = !cancelable;
  if (nativo) nativo.mantenerEncendido(true);
  await new Promise(r => requestAnimationFrame(() => setTimeout(r, 30)));
  try { return await trabajo(t => { $('#busy-text').textContent = t; }); }
  catch (e) {
    if (e instanceof Cancelado || Descarga.cancelado) avisar(i18n('Cancelado.'));
    else { console.error(e); avisar(e.message || String(e)); }
  }
  finally {
    if (--ocupados === 0) { if (typeof Orbita !== 'undefined') Orbita.detener(); Descarga.terminar(); $('#busy').hidden = true; $('#busy-prog').hidden = true; $('#busy-lote').hidden = true; if (nativo) nativo.mantenerEncendido(false); }
  }
}

function dialogo(titulo, html, botones) {
  const d = $('#dialog');
  $('h2', d).textContent = titulo;
  $('.body', d).innerHTML = html;
  $('menu', d).innerHTML = botones.map(([t, v, c]) => `<button class="btn ${c || ''}" value="${v}">${t}</button>`).join('');
  d.returnValue = '';
  d.showModal();
  return new Promise(r => d.addEventListener('close', () => r(d.returnValue), { once: true }));
}
const avisoPesado = async texto => (await dialogo(i18n('Esto puede ser pesado'),
  `<p>${texto}</p><p class="nota">${i18n('Podría tardar varios minutos, gastar datos móviles y calentar el teléfono. Si la memoria no alcanza, la app podría cerrarse.')}</p>`,
  [[i18n('Cancelar'), 'no'], [i18n('Continuar de todos modos'), 'si', 'primario']])) === 'si';

/* ---------------------------------------------------------------- archivos */
function aBase64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
/* En el escritorio los archivos van a la carpeta de resultados, no a Descargas. */
async function guardarArchivo(nombre, datos, mime, { carpeta = i18n('Sitio'), grupo = '', callado = false } = {}) {
  const r = await fetch('/api/guardar', { method: 'POST', headers: { 'X-GeoMapLab': '1', 'X-Nombre': encodeURIComponent(nombre), 'X-Carpeta': encodeURIComponent(carpeta), 'X-Grupo': grupo }, body: datos instanceof Blob ? datos : new Blob([datos], { type: mime }) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error);
  if (callado) return d.ruta;
  if (await dialogo(i18n('Guardado'), `<p><b>${esc(nombre)}</b><br>${i18n('está en la carpeta {0}.', esc(carpeta))}</p>`, [[i18n('Cerrar'), 'no'], [i18n('Abrir carpeta'), 'si', 'primario']]) === 'si') await api('abrir', { ruta: d.ruta.replace(/\/[^/]+$/, '') });
  return d.ruta;
}

/* ZIP sin compresión, suficiente para KMZ */
const CRC = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
function crc32(b) { let c = ~0; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return ~c >>> 0; }
/* Como zip(), pero acepta Blobs y los lee de uno en uno: no junta en memoria todas las imágenes grandes. */
async function zipGrande(entradas, mime = 'application/zip') {
  const listas = [];
  for (const [nombre, contenido] of entradas) {
    if (!(contenido instanceof Blob)) { listas.push([nombre, contenido]); continue; }
    const bytes = new Uint8Array(await contenido.arrayBuffer());
    listas.push([nombre, { blob: contenido, largo: bytes.length, crc: crc32(bytes) }]);
  }
  return zip(listas, mime);
}
function zip(entradas, mime = 'application/vnd.google-earth.kmz') {
  const partes = [], indice = [];
  let pos = 0;
  const ahora = new Date(), horaDos = (ahora.getHours() << 11) | (ahora.getMinutes() << 5) | (ahora.getSeconds() >> 1);
  const fechaDos = ((ahora.getFullYear() - 1980) << 9) | ((ahora.getMonth() + 1) << 5) | ahora.getDate();
  const bytes = x => typeof x === 'string' ? new TextEncoder().encode(x) : x;
  for (const [nombre, contenido] of entradas) {
    const n = bytes(nombre), pre = contenido && contenido.blob, d = pre ? contenido.blob : bytes(contenido), crc = pre ? contenido.crc : crc32(d), largo = pre ? contenido.largo : d.length;
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true); local.setUint16(4, 20, true); local.setUint16(6, 0x800, true);
    local.setUint16(10, horaDos, true); local.setUint16(12, fechaDos, true); local.setUint32(14, crc, true); local.setUint32(18, largo, true); local.setUint32(22, largo, true); local.setUint16(26, n.length, true);
    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0, 0x02014b50, true); central.setUint16(4, 20, true); central.setUint16(6, 20, true); central.setUint16(8, 0x800, true);
    central.setUint16(12, horaDos, true); central.setUint16(14, fechaDos, true); central.setUint32(16, crc, true); central.setUint32(20, largo, true); central.setUint32(24, largo, true); central.setUint16(28, n.length, true); central.setUint32(42, pos, true);
    partes.push(local.buffer, n, d); indice.push(central.buffer, n);
    pos += 30 + n.length + largo;
  }
  const largo = indice.reduce((s, p) => s + p.byteLength, 0);
  const fin = new DataView(new ArrayBuffer(22));
  fin.setUint32(0, 0x06054b50, true); fin.setUint16(8, entradas.length, true); fin.setUint16(10, entradas.length, true);
  fin.setUint32(12, largo, true); fin.setUint32(16, pos, true);
  return new Blob([...partes, ...indice, fin.buffer], { type: mime });
}
const canvasBlob = (c, tipo = 'image/png', q = .92) => new Promise((ok, mal) => c.toBlob(b => b ? ok(b) : mal(new Error(i18n('La imagen es demasiado grande para la memoria'))), tipo, q));
const slug = s => (s || 'sitio').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^\w]+/g, '_').replace(/^_|_$/g, '').toLowerCase() || 'sitio';
/* Fecha local (no UTC): a las 8 de la noche en México ya es "mañana" en UTC. */
const hoy = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
