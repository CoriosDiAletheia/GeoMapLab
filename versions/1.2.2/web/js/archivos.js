'use strict';
/* Coordenadas pegadas, nombres de archivo y metadatos dentro de los PNG. Sin acceso al DOM: se prueba en Node. */

/* ============================================================ coordenadas */
const HEMI = { N: 1, S: -1, E: 1, W: -1, O: -1 };
const ENLACE_GOOGLE = [
  /!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)/,                         // lugar exacto de un enlace largo
  /@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/,                             // centro del mapa
  /[?&](?:q|ll|query|center|destination|daddr|saddr)=\+?(-?\d+(?:\.\d+)?)\s*,\s*\+?(-?\d+(?:\.\d+)?)/i,
];
function _rango(lat, lon) {
  if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180) return { lat: +lat.toFixed(6), lon: +lon.toFixed(6) };
  if (Math.abs(lon) <= 90 && Math.abs(lat) <= 180) return { error: i18n('Parece que latitud y longitud están al revés: la latitud va primero y no pasa de 90.') };
  return { error: i18n('Esas coordenadas no existen: la latitud va de -90 a 90 y la longitud de -180 a 180.') };
}
/* Devuelve {lat, lon}, {error} si se reconoce algo imposible, o null si no hay coordenadas. */
function leerCoordenadas(entrada) {
  let t = String(entrada ?? '').trim();
  if (!t) return null;
  try { if (/%[0-9a-f]{2}/i.test(t)) t = decodeURIComponent(t.replace(/\+/g, ' ')); } catch { /* se deja tal cual */ }
  for (const re of ENLACE_GOOGLE) { const m = t.match(re); if (m) return _rango(+m[1], +m[2]); }
  if (/^https?:\/\/\S+$/i.test(t)) return { error: i18n('Ese enlace no trae coordenadas (los enlaces cortos no se pueden abrir sin red). En Google Maps toca el punto y copia el par de números.') };
  t = t.replace(/[−–—]/g, '-');                         // menos tipográfico
  const decimalComa = !t.includes('.') && /^\s*-?\d+,\d+\s*[;\s]\s*-?\d+,\d+\s*$/.test(t);
  // Cada término numérico: grados [° minutos ' [segundos "]]. Los hemisferios (N, S, E, W, O) se asignan aparte.
  const termino = /(-?\d{1,3}(?:[.,]\d+)?)\s*(?:[°º]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*['′’]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:["″”]|'')\s*)?)?)?/g;
  const lim = decimalComa ? t.replace(/(\d),(\d)/g, '$1.$2') : t;
  const num = s => parseFloat(String(s).replace(',', '.'));
  const nums = [];
  for (const m of lim.matchAll(termino)) {
    const grados = num(m[1]), min = m[2] ? num(m[2]) : 0, seg = m[3] ? num(m[3]) : 0;
    if (min >= 60 || seg >= 60) return { error: i18n('Los minutos y segundos van de 0 a 59.') };
    const v = Math.abs(grados) + min / 60 + seg / 3600;
    nums.push({ v: m[1].startsWith('-') ? -v : v, ini: m.index, fin: m.index + m[0].length, hem: '' });
  }
  if (nums.length !== 2) return null;
  // Letras sueltas: con dos, "N 19.4 W 103.6" las pone antes y "19.4 N 103.6 W" después; con una, junto al número que toca.
  const letras = [...lim.matchAll(/(?<![A-Za-z])[NSEWOnsewo](?![A-Za-z])/g)].map(m => ({ c: m[0].toUpperCase(), i: m.index }));
  if (letras.length > 2) return null;
  if (letras.length === 2) {
    const antes = letras[0].i < nums[0].ini;
    nums[0].hem = letras[0].c; nums[1].hem = letras[1].c;
    if (!antes && letras[1].i < nums[1].fin) return null;           // orden raro: no se adivina
  } else if (letras.length === 1) nums[letras[0].i > nums[1].ini - 1 ? 1 : 0].hem = letras[0].c;
  for (const n of nums) if (n.hem) n.v = Math.abs(n.v) * HEMI[n.hem];
  let [a, b] = nums;
  if (/[EWO]/.test(a.hem) && /[NS]/.test(b.hem)) [a, b] = [b, a];
  else if (/[NS]/.test(a.hem) && /[NS]/.test(b.hem)) return { error: i18n('Las dos coordenadas son latitudes (N/S).') };
  else if (/[EWO]/.test(a.hem) && /[EWO]/.test(b.hem)) return { error: i18n('Las dos coordenadas son longitudes (E/O).') };
  return _rango(a.v, b.v);
}

/* ============================================================ nombres */
const CODIGOS = {
  ndvi: 'NDVI', ndwi: 'NDWI', oxidos: i18n('OXIDOS'), arcillas: i18n('ARCILLAS'), ferrosos: i18n('FERROSOS'), temp: i18n('TEMPERATURA'), cobertura: i18n('COBERTURA'),
  sombra: i18n('RELIEVE'), pendiente: i18n('PENDIENTE'), curvas: i18n('CURVAS'), drenaje: i18n('DRENAJE'), lineas: i18n('LINEAMIENTOS'), perfil: i18n('PERFIL'),
  volumen: i18n('VOLUMEN'), stl: i18n('MODELO3D'), mosaico: i18n('MOSAICO'), foto_esri: 'FOTO_ALTA', foto_s2: 'FOTO_S2',
};
const kmTexto = km => String(+(+km).toFixed(2));
/* GeoMapLab_19.41001_-103.65335_3km_NDVI_2026-12-16.png */
function nombreArchivo({ lat, lon, ladoKm, clave, fecha, ext, sufijo = '' }) {
  const fun = CODIGOS[clave] || String(clave).normalize('NFD').replace(/[^\w]+/g, '').toUpperCase();
  return `GeoMapLab_${(+lat).toFixed(5)}_${(+lon).toFixed(5)}_${kmTexto(ladoKm)}km_${fun}_${fecha}${sufijo}.${ext}`;
}
/* Si la fuente publica el día de la toma ese es el del nombre; si no (relieve, cobertura 2021), el día en que se generó. */
const esDia = f => /^\d{4}-\d{2}-\d{2}$/.test(String(f || ''));
const fechaDeNombre = l => esDia(l.fechaToma) ? l.fechaToma : l.fechaGen;
function nombreLamina(l, ext, sufijo = '') {
  const c = l.centro || { lat: 0, lon: 0 };
  return nombreArchivo({ lat: c.lat, lon: c.lon, ladoKm: l.ladoKm, clave: l.clave, fecha: fechaDeNombre(l), ext, sufijo });
}
/* En un lote cada archivo es único aunque se repita la función. */
function nombresUnicos(nombres) {
  const visto = new Map();
  return nombres.map(n => {
    const k = visto.get(n) || 0; visto.set(n, k + 1);
    return k ? n.replace(/(\.[^.]+)$/, `_${k + 1}$1`) : n;
  });
}

/* ============================================================ metadatos del PNG */
const _utf8 = new TextEncoder();
const _unir = partes => { const t = partes.reduce((s, p) => s + p.length, 0), o = new Uint8Array(t); let i = 0; for (const p of partes) { o.set(p, i); i += p.length; } return o; };
const _u32 = n => Uint8Array.of(n >>> 24, (n >>> 16) & 255, (n >>> 8) & 255, n & 255);
function _chunk(tipo, datos) {
  const cuerpo = _unir([_utf8.encode(tipo), datos]);
  return _unir([_u32(datos.length), cuerpo, _u32(crc32(cuerpo))]);
}
const _iTXt = (clave, valor) => _chunk('iTXt', _unir([_utf8.encode(clave), Uint8Array.of(0, 0, 0, 0, 0), _utf8.encode(String(valor))]));
const _ascii = s => String(s).normalize('NFD').replace(/[^\x20-\x7e]/g, '');

/* EXIF mínimo: descripción, programa y posición GPS (WGS 84). Lo leen exiftool, Pillow, QGIS y la mayoría de visores. */
function construirEXIF({ descripcion, programa, lat, lon, fechaGPS }) {
  const asc = s => Uint8Array.of(..._utf8.encode(_ascii(s)), 0);
  const racional = v => {
    const total = Math.round(Math.abs(v) * 3600 * 10000), g = Math.floor(total / 36e6), resto = total - g * 36e6, m = Math.floor(resto / 6e5);
    return [g, 1, m, 1, resto - m * 6e5, 10000];
  };
  const u32s = ns => { const o = new Uint8Array(ns.length * 4); ns.forEach((n, i) => o.set(Uint8Array.of(n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255), i * 4)); return o; };
  const TAM = { 1: 1, 2: 1, 3: 2, 4: 4, 5: 8 };
  // entrada: [etiqueta, tipo, bytes] o [etiqueta, 4, null, 'puntero'] (LONG cuyo valor se fija después)
  const escribir = (entradas, inicio, punteros = {}) => {
    const cab = 2 + entradas.length * 12 + 4, datos = [];
    let fin = inicio + cab;
    const tabla = new Uint8Array(cab);
    const dv = new DataView(tabla.buffer);
    dv.setUint16(0, entradas.length, true);
    entradas.forEach(([tag, tipo, bytes, ptr], i) => {
      const o = 2 + i * 12;
      dv.setUint16(o, tag, true); dv.setUint16(o + 2, tipo, true);
      if (ptr) { dv.setUint32(o + 4, 1, true); dv.setUint32(o + 8, punteros[ptr], true); return; }
      dv.setUint32(o + 4, bytes.length / TAM[tipo], true);
      if (bytes.length <= 4) tabla.set(bytes, o + 8);
      else {
        if (fin % 2) { datos.push(Uint8Array.of(0)); fin++; }
        dv.setUint32(o + 8, fin, true); datos.push(bytes); fin += bytes.length;
      }
    });
    return { bytes: _unir([tabla, ...datos]), fin };
  };
  const hem = (v, pos, neg) => asc(v >= 0 ? pos : neg);
  const ifd0 = [[0x010E, 2, asc(descripcion)], [0x0131, 2, asc(programa)], [0x8825, 4, null, 'gps']];
  const gps = [[0, 1, Uint8Array.of(2, 3, 0, 0)], [1, 2, hem(lat, 'N', 'S')], [2, 5, u32s(racional(lat))], [3, 2, hem(lon, 'E', 'W')], [4, 5, u32s(racional(lon))], [0x12, 2, asc('WGS-84')]];
  if (fechaGPS) gps.push([0x1D, 2, asc(fechaGPS.replace(/-/g, ':'))]);
  const prueba = escribir(ifd0, 8, { gps: 0 });
  const ifdGps = escribir(gps, prueba.fin + (prueba.fin % 2), {});
  const real = escribir(ifd0, 8, { gps: prueba.fin + (prueba.fin % 2) });
  const relleno = new Uint8Array(real.fin % 2);
  return _unir([Uint8Array.of(0x49, 0x49, 0x2A, 0, 8, 0, 0, 0), real.bytes, relleno, ifdGps.bytes]);
}

/* Descripción corta y legible para visores de imágenes. */
function descripcionLamina(l) {
  const c = l.centro;
  return i18n('{0}. {1}, {2}. Zona de {3} km', l.titulo, c.lat.toFixed(5), c.lon.toFixed(5), kmTexto(l.ladoKm)) + (l.resolucion ? i18n(', {0} m por píxel', (+l.resolucion).toFixed(+l.resolucion < 10 ? 2 : 1)) : '') + i18n('. Toma: {0}.', l.fechaToma || i18n('sin fecha de toma'));
}

/* Inserta los metadatos en un PNG ya codificado (Blob o bytes). Devuelve un Blob. */
async function pngConMetadatos(png, l) {
  const b = png instanceof Blob ? new Uint8Array(await png.arrayBuffer()) : png;
  if (b[0] !== 0x89 || b[1] !== 0x50) return new Blob([b], { type: 'image/png' });
  const finIHDR = 8 + 12 + ((b[8] << 24) | (b[9] << 16) | (b[10] << 8) | b[11]);
  const c = l.centro, box = l.r;
  const campos = [
    ['Title', l.titulo], ['Description', descripcionLamina(l)], ['Software', `GeoMapLab ${VERSION_APP}`], ['Source', (l.fuentes || []).map(k => FUENTES[k]?.[0] ?? k).join('; ')],
    ['Latitude', c.lat.toFixed(6)], ['Longitude', c.lon.toFixed(6)], ['ZoneKm', kmTexto(l.ladoKm)], ['Function', l.titulo], ['FunctionCode', CODIGOS[l.clave] || l.clave],
    ['CaptureDate', l.fechaToma || ''], ['GenerationDate', l.fechaGen], ['ResolutionMetersPerPixel', l.resolucion ? (+l.resolucion).toFixed(3) : ''],
    ...(box ? [['BBox', [box.oeste, box.sur, box.este, box.norte].map(v => (+v).toFixed(6)).join(',')]] : []),
  ].filter(([, v]) => v !== '');
  const exif = _chunk('eXIf', construirEXIF({
    descripcion: descripcionLamina(l), programa: `GeoMapLab ${VERSION_APP}`, lat: c.lat, lon: c.lon, fechaGPS: esDia(l.fechaToma) ? l.fechaToma : null,
  }));
  const texto = _unir(campos.map(([k, v]) => _iTXt(k, v)));
  return new Blob([b.subarray(0, finIHDR), exif, texto, b.subarray(finIHDR)], { type: 'image/png' });
}
