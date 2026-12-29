'use strict';
/* Geometría y análisis del relieve. Las rejillas van en lat/lon con la fila 0 al norte. */
const KM_GRADO = 111.32;
const rad = g => g * Math.PI / 180;

function region(lat, lon, ancho_km, alto_km = ancho_km) {
  const dlat = alto_km / KM_GRADO / 2, dlon = ancho_km / (KM_GRADO * Math.max(Math.cos(rad(lat)), .1)) / 2;
  return { lat, lon, ancho_km, alto_km, sur: lat - dlat, norte: lat + dlat, oeste: lon - dlon, este: lon + dlon };
}
const celdaM = (r, w, h) => [r.ancho_km * 1000 / w, r.alto_km * 1000 / h];
const aCelda = (r, w, h, lat, lon) => [
  Math.min(Math.max(Math.floor((r.norte - lat) / (r.norte - r.sur) * h), 0), h - 1),
  Math.min(Math.max(Math.floor((lon - r.oeste) / (r.este - r.oeste) * w), 0), w - 1)];
const aLatLon = (r, w, h, f, c) => [r.norte - (f + .5) / h * (r.norte - r.sur), r.oeste + (c + .5) / w * (r.este - r.oeste)];
function distanciaKm(a, b) {
  const x = Math.sin(rad(b[0] - a[0]) / 2) ** 2 + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(rad(b[1] - a[1]) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
}

/* ------------------------------------------------------------ elevación */
const urlCop30 = (la, lo) => {
  const n = `Copernicus_DSM_COG_10_${la >= 0 ? 'N' : 'S'}${String(Math.abs(la)).padStart(2, '0')}_00_${lo >= 0 ? 'E' : 'W'}${String(Math.abs(lo)).padStart(3, '0')}_00_DEM`;
  return `https://copernicus-dem-30m.s3.amazonaws.com/${n}/${n}.tif`;
};
/* ------------------------------------------------------------ lectura de COG */
const M_POR_GRADO = 111319.49;
/* geotiff.js no avisa cada tesela que decodifica: se cuenta aquí para la barra de progreso. */
(() => {
  const P = GeoTIFF.GeoTIFFImage.prototype, original = P.getTileOrStrip;
  P.getTileOrStrip = async function (...a) { const t = await original.apply(this, a); Descarga.tesela(); return t; };
})();

/* Cliente de red propio: cuenta los bytes, obedece "Cancelar" y manda por el puente nativo los servicios sin CORS.
   El rango de bytes viaja en la URL del puente: el WebView de Android recorta mal las respuestas
   interceptadas cuando la petición lleva la cabecera Range. */
function clienteCOG(url) {
  const puente = url.startsWith('/proxy?');
  return {
    url,
    async request({ headers = {} } = {}) {
      Descarga.revisar();
      const rango = headers.Range || headers.range;
      const destino = puente && rango ? url.replace('/proxy?', `/proxy?r=${encodeURIComponent(rango)}&`) : url;
      let r, buf;
      try {
        r = await fetch(destino, { signal: Descarga.senal, headers: !puente && rango ? { Range: rango } : undefined });
        buf = await r.arrayBuffer();
      } catch (e) { Descarga.revisar(); throw e; }
      Descarga.leido(buf.byteLength);
      const contenido = puente ? r.headers.get('X-Content-Range') : null;
      return {
        ok: r.ok, status: puente && rango && r.ok && contenido ? 206 : r.status,
        getHeader: n => puente && n.toLowerCase() === 'content-range' ? contenido : r.headers.get(n),
        getData: async () => buf,
      };
    },
  };
}

const cogs = new Map();
/* Abre un COG (GeoTIFF por teselas con versiones reducidas) y guarda su geometría. */
function abrirCOG(url) {
  if (!cogs.has(url)) cogs.set(url, (async () => {
    const tiff = await GeoTIFF.fromCustomClient(clienteCOG(url));
    const n = await tiff.getImageCount(), imgs = [];
    for (let i = 0; i < n; i++) imgs.push(await tiff.getImage(i));
    const im0 = imgs[0], [ox, oy] = im0.getOrigin(), [rx, ry] = im0.getResolution();
    return {
      url, imgs, ox, oy, rx, ry: Math.abs(ry), escalas: imgs.map(im => im0.getWidth() / im.getWidth()),
      niveles: imgs.map(im => ({ W: im.getWidth(), H: im.getHeight(), tw: im.getTileWidth(), th: im.getTileHeight(), cuentas: im.fileDirectory.TileByteCounts })),
    };
  })().catch(e => { cogs.delete(url); throw e; }));
  return cogs.get(url);
}
/* Nivel más grueso que no pase del tamaño de píxel pedido (en las unidades del CRS del archivo). */
function nivelPara(cog, objetivo) {
  let k = 0;
  cog.escalas.forEach((e, i) => { if (cog.rx * e <= objetivo * 1.02) k = i; });
  return k;
}
/* Las teselas de una fila van seguidas en el archivo y se piden en bloques de 64 KB: lo que viaja es algo más que las teselas. */
const BLOQUE = 65536;
const bytesPedidos = fila => fila < 2 * BLOQUE ? Math.ceil(fila / BLOQUE) * BLOQUE + BLOQUE : fila + BLOQUE / 2;
/* Ventana (en píxeles del nivel) que cubre la caja [minX, minY, maxX, maxY] del CRS del archivo, y lo que cuesta leerla. */
function ventanaCOG(cog, nivel, [minX, minY, maxX, maxY]) {
  const s = cog.escalas[nivel], px = cog.rx * s, py = cog.ry * s, { W, H, tw, th, cuentas, bpp } = cog.niveles[nivel];
  const lim = (v, m) => Math.min(Math.max(v, 0), m);
  const a = lim(Math.floor((minX - cog.ox) / px) - 1, W), c = lim(Math.ceil((maxX - cog.ox) / px) + 1, W);
  const b = lim(Math.floor((cog.oy - maxY) / py) - 1, H), d = lim(Math.ceil((cog.oy - minY) / py) + 1, H);
  if (c <= a || d <= b) return null;
  const columnas = Math.ceil(W / tw);
  let teselas = 0, bytes = 0;
  for (let ty = Math.floor(b / th); ty <= Math.floor((d - 1) / th); ty++) {
    let fila = 0;
    for (let tx = Math.floor(a / tw); tx <= Math.floor((c - 1) / tw); tx++) {
      teselas++;
      fila += cuentas?.[ty * columnas + tx] ?? Math.min(tw, W - tx * tw) * Math.min(th, H - ty * th) * (bpp || 1);
    }
    bytes += bytesPedidos(fila);
  }
  return { nivel, win: [a, b, c, d], w: c - a, h: d - b, px, py, x0: cog.ox + a * px, y0: cog.oy - b * py, teselas, bytes };
}

const ventanas = new Map();
let bytesVentanas = 0;
/* Lee la ventana tal cual está en el archivo (sin remuestrear); guarda las últimas para no bajar dos veces lo mismo. */
async function leerVentana(cog, plan) {
  const clave = `${cog.url}|${plan.nivel}|${plan.win}`;
  if (ventanas.has(clave)) {
    const v = ventanas.get(clave); ventanas.delete(clave); ventanas.set(clave, v);
    Descarga.tesela(plan.teselas); Descarga.leido(plan.bytes);
    return v;
  }
  Descarga.revisar();
  const [datos] = await cog.imgs[plan.nivel].readRasters({ window: plan.win, samples: [0], signal: Descarga.senal });
  ventanas.set(clave, datos); bytesVentanas += datos.byteLength;
  while (bytesVentanas > 160e6 && ventanas.size > 1) { const k = ventanas.keys().next().value; bytesVentanas -= ventanas.get(k).byteLength; ventanas.delete(k); }
  return datos;
}
/* Valor en (u, v), coordenadas continuas de la ventana (el borde izquierdo es 0). Solo cuentan los valores > umbral. */
function muestra(d, W, H, u, v, bilineal, umbral) {
  if (!(u >= 0 && v >= 0 && u < W && v < H)) return NaN;
  if (bilineal) {
    const x = u - .5, y = v - .5, i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j;
    const i0 = i < 0 ? 0 : i, i1 = i + 1 < W ? i + 1 : W - 1, j0 = j < 0 ? 0 : j, j1 = j + 1 < H ? j + 1 : H - 1;
    const a = d[j0 * W + i0], b = d[j0 * W + i1], c = d[j1 * W + i0], e = d[j1 * W + i1];
    if (a > umbral && b > umbral && c > umbral && e > umbral) return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + e * fx) * fy;
  }
  const n = d[Math.floor(v) * W + Math.floor(u)];
  return n > umbral ? n : NaN;
}
/* Rellena (solo donde todavía no hay dato) la rejilla lat/lon de la región con una ventana de un archivo en grados. */
function volcarGeo(destino, w, h, r, plan, datos, bilineal, umbral) {
  const dlat = (r.norte - r.sur) / h, dlon = (r.este - r.oeste) / w;
  for (let f = 0; f < h; f++) {
    const v = (plan.y0 - (r.norte - (f + .5) * dlat)) / plan.py;
    if (v < 0 || v >= plan.h) continue;
    for (let c = 0; c < w; c++) {
      const i = f * w + c;
      if (destino[i] === destino[i]) continue;
      const val = muestra(datos, plan.w, plan.h, (r.oeste + (c + .5) * dlon - plan.x0) / plan.px, v, bilineal, umbral);
      if (val === val) destino[i] = val;
    }
  }
}

/* Rejilla elevación Copernicus GLO-30. Elige la versión reducida del archivo que corresponde al tamaño de píxel pedido. */
const demsGuardados = new Map();
async function demDe(r, maximo = 320, { w: wPedido, h: hPedido } = {}) {
  const ancho = wPedido ?? Math.max(32, Math.min(maximo, Math.round(r.ancho_km * 1000 / 30)));
  const alto = hPedido ?? Math.max(32, Math.min(maximo, Math.round(r.alto_km * 1000 / 30)));
  const clave = [r.sur, r.oeste, r.norte, r.este, ancho, alto].map(v => +v.toFixed(7)).join('|');
  if (demsGuardados.has(clave)) { Descarga.nota = i18n('La elevación ya estaba descargada'); return demsGuardados.get(clave); }
  const p = r.ancho_km * 1000 / ancho;          // metros reales por píxel
  const z = new Float32Array(ancho * alto).fill(NaN);
  let fallos = null;
  const trabajos = [];
  for (let la = Math.floor(r.sur); la <= Math.floor(r.norte); la++)
    for (let lo = Math.floor(r.oeste); lo <= Math.floor(r.este); lo++) {
      try {
        const cog = await abrirCOG(prox(urlCop30(la, lo)));
        const plan = ventanaCOG(cog, nivelPara(cog, p / M_POR_GRADO), [r.oeste, r.sur, r.este, r.norte]);
        if (plan) trabajos.push({ cog, plan });
      } catch (e) { Descarga.revisar(); fallos = e; } // las teselas de puro mar no existen
    }
  Descarga.prever(trabajos.reduce((s, t) => s + t.plan.teselas, 0), trabajos.reduce((s, t) => s + t.plan.bytes, 0));
  for (const { cog, plan } of trabajos) {
    try { volcarGeo(z, ancho, alto, r, plan, await leerVentana(cog, plan), true, -1000); }
    catch (e) { Descarga.revisar(); fallos = e; }
  }
  Descarga.completa();
  if (!z.some(Number.isFinite)) throw new Error(i18n('No hay elevación para esta zona') + (fallos ? ` (${fallos.message})` : ''));
  const dem = { z, w: ancho, h: alto, r, p };
  [dem.dx, dem.dy] = celdaM(r, ancho, alto);
  demsGuardados.set(clave, dem);
  if (demsGuardados.size > 2) demsGuardados.delete(demsGuardados.keys().next().value);
  return dem;
}

/* ------------------------------------------------------------ terreno */
function horn({ z, w, h, dx, dy }) {
  const pend = new Float32Array(w * h), ori = new Float32Array(w * h);
  const v = (f, c) => z[Math.min(Math.max(f, 0), h - 1) * w + Math.min(Math.max(c, 0), w - 1)];
  for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) {
    const e = (v(f - 1, c + 1) + 2 * v(f, c + 1) + v(f + 1, c + 1) - v(f - 1, c - 1) - 2 * v(f, c - 1) - v(f + 1, c - 1)) / (8 * dx);
    const s = (v(f + 1, c - 1) + 2 * v(f + 1, c) + v(f + 1, c + 1) - v(f - 1, c - 1) - 2 * v(f - 1, c) - v(f - 1, c + 1)) / (8 * dy);
    pend[f * w + c] = Math.atan(Math.hypot(e, s)) * 180 / Math.PI;
    ori[f * w + c] = (Math.atan2(-e, s) * 180 / Math.PI + 360) % 360;
  }
  return { pend, ori };
}
function sombreado(dem, azimut = 315, altura = 45) {
  const { pend, ori } = horn(dem), s = new Float32Array(pend.length);
  const sa = Math.sin(rad(altura)), ca = Math.cos(rad(altura));
  for (let i = 0; i < s.length; i++) {
    const p = rad(pend[i]);
    s[i] = Math.min(Math.max(sa * Math.cos(p) + ca * Math.sin(p) * Math.cos(rad(azimut - ori[i])), 0), 1);
  }
  return s;
}
function extremos(a) {
  let min = Infinity, max = -Infinity;
  for (const v of a) if (Number.isFinite(v)) { if (v < min) min = v; if (v > max) max = v; }
  return [min, max];
}

/* Flujo D8 por inundación desde los bordes: cada celda cuenta una sola vez. */
function flujoD8({ z, w, h, dx = 1, dy = 1 }) {
  const n = w * h, [min] = extremos(z);
  const alt = new Float64Array(n);
  for (let i = 0; i < n; i++) alt[i] = Number.isFinite(z[i]) ? z[i] : min - 1;
  const receptor = new Int32Array(n).fill(-1), visitada = new Uint8Array(n), conSalida = new Uint8Array(n);
  const heap = [], claves = new Float64Array(n);
  const sube = i => { let k = heap.push(i) - 1; while (k > 0) { const p = (k - 1) >> 1; if (claves[heap[p]] <= claves[i]) break; heap[k] = heap[p]; k = p; } heap[k] = i; };
  const saca = () => {
    const tope = heap[0], ult = heap.pop();
    if (heap.length) {
      let k = 0;
      for (;;) { let m = 2 * k + 1; if (m >= heap.length) break; if (m + 1 < heap.length && claves[heap[m + 1]] < claves[heap[m]]) m++; if (claves[heap[m]] >= claves[ult]) break; heap[k] = heap[m]; k = m; }
      heap[k] = ult;
    }
    return tope;
  };
  for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) if (!f || f === h - 1 || !c || c === w - 1) {
    const i = f * w + c; visitada[i] = conSalida[i] = 1; claves[i] = alt[i]; sube(i);
  }
  const vec = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, -1], [1, 0], [1, 1]].map(([f, c]) => [f, c, Math.hypot(f * dy, c * dx)]);
  while (heap.length) {
    const i = saca(), f = (i / w) | 0, c = i % w;
    for (const [df, dc] of vec) {
      const nf = f + df, nc = c + dc;
      if (nf < 0 || nf >= h || nc < 0 || nc >= w) continue;
      const j = nf * w + nc;
      if (visitada[j]) continue;
      visitada[j] = 1;
      let mejor = 0, destino = i;
      for (const [vf, vc, d] of vec) {
        const a = nf + vf, b = nc + vc;
        if (a < 0 || a >= h || b < 0 || b >= w || !conSalida[a * w + b]) continue;
        const baja = (alt[j] - alt[a * w + b]) / d;
        if (baja > mejor) { mejor = baja; destino = a * w + b; }
      }
      receptor[j] = destino; conSalida[j] = 1; claves[j] = Math.max(alt[j], claves[i]); sube(j);
    }
  }
  const acum = new Float64Array(n).fill(1), entran = new Int32Array(n), pila = [];
  for (let i = 0; i < n; i++) if (receptor[i] >= 0) entran[receptor[i]]++;
  for (let i = 0; i < n; i++) if (!entran[i]) pila.push(i);
  while (pila.length) {
    const i = pila.pop(), j = receptor[i];
    if (j >= 0) { acum[j] += acum[i]; if (!--entran[j]) pila.push(j); }
  }
  return { acum, receptor };
}

function cuenca(dem, lat, lon) {
  const { w, h, r } = dem, { acum, receptor } = flujoD8(dem);
  const [f, c] = aCelda(r, w, h, lat, lon);
  let salida = f * w + c;
  for (let a = Math.max(f - 4, 0); a <= Math.min(f + 4, h - 1); a++)
    for (let b = Math.max(c - 4, 0); b <= Math.min(c + 4, w - 1); b++) if (acum[a * w + b] > acum[salida]) salida = a * w + b;
  const inicio = new Int32Array(w * h).fill(-1), sig = new Int32Array(w * h);
  for (let i = 0; i < w * h; i++) { const p = receptor[i]; if (p >= 0) { sig[i] = inicio[p]; inicio[p] = i; } }
  const mascara = new Uint8Array(w * h), pila = [salida];
  let celdas = 0, borde = false;
  while (pila.length) {
    const i = pila.pop(); mascara[i] = 1; celdas++;
    if (i < w || i >= w * (h - 1) || i % w === 0 || i % w === w - 1) borde = true;
    for (let k = inicio[i]; k >= 0; k = sig[k]) pila.push(k);
  }
  return { mascara, acum, salida: aLatLon(r, w, h, (salida / w) | 0, salida % w), area_km2: celdas * dem.dx * dem.dy / 1e6, tocaBorde: borde };
}

/* Candidatos a lineamiento: bordes alargados del sombreado desde cuatro azimutes. */
function lineamientos(dem, largoMin = 300) {
  const { w, h, dx, dy } = dem, n = w * h;
  const media = dem.z.reduce((s, v) => s + (v || 0), 0) / n;
  let suave = Float32Array.from(dem.z, v => Number.isFinite(v) ? v : media);
  for (let pasada = 0; pasada < 2; pasada++) {
    const s = new Float32Array(n);
    for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) {
      let t = 0, k = 0;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        if (f + a >= 0 && f + a < h && c + b >= 0 && c + b < w) { const p = (2 - Math.abs(a)) * (2 - Math.abs(b)); t += p * suave[(f + a) * w + c + b]; k += p; }
      }
      s[f * w + c] = t / k;
    }
    suave = s;
  }
  const bordes = new Uint8Array(n);
  for (const az of [0, 45, 90, 135]) {
    const s = sombreado({ ...dem, z: suave }, az, 35), fuerza = new Float32Array(n);
    for (let f = 1; f < h - 1; f++) for (let c = 1; c < w - 1; c++) { const i = f * w + c; fuerza[i] = Math.hypot(s[i + 1] - s[i - 1], s[i + w] - s[i - w]); }
    const corte = Float32Array.from(fuerza).sort()[Math.floor(n * .93)];
    for (let i = 0; i < n; i++) if (fuerza[i] > corte) bordes[i] = 1;
  }
  const visto = new Uint8Array(n), hallados = [];
  for (let i = 0; i < n; i++) {
    if (!bordes[i] || visto[i]) continue;
    const grupo = [i]; visto[i] = 1;
    for (let k = 0; k < grupo.length; k++) {
      const j = grupo[k], f = (j / w) | 0, c = j % w;
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        const m = (f + a) * w + c + b;
        if (f + a >= 0 && f + a < h && c + b >= 0 && c + b < w && bordes[m] && !visto[m]) { visto[m] = 1; grupo.push(m); }
      }
    }
    if (grupo.length < 12) continue;
    let mx = 0, my = 0;
    for (const j of grupo) { mx += (j % w) * dx; my -= ((j / w) | 0) * dy; }
    mx /= grupo.length; my /= grupo.length;
    let xx = 0, yy = 0, xy = 0;
    for (const j of grupo) { const x = (j % w) * dx - mx, y = -((j / w) | 0) * dy - my; xx += x * x; yy += y * y; xy += x * y; }
    const t = (xx + yy) / 2, d = Math.hypot((xx - yy) / 2, xy), l1 = t + d, l2 = t - d;
    if (l2 <= 0 || Math.sqrt(l1 / l2) < 4) continue;
    const ang = .5 * Math.atan2(2 * xy, xx - yy), ex = Math.cos(ang), ey = Math.sin(ang);
    let min = Infinity, max = -Infinity;
    for (const j of grupo) { const p = ((j % w) * dx - mx) * ex + (-((j / w) | 0) * dy - my) * ey; min = Math.min(min, p); max = Math.max(max, p); }
    if (max - min < largoMin) continue;
    hallados.push({
      puntos: [min, max].map(p => aLatLon(dem.r, w, h, -(my + ey * p) / dy, (mx + ex * p) / dx)),
      largo_m: max - min, azimut: (Math.atan2(ex, ey) * 180 / Math.PI + 360) % 180,
    });
  }
  return hallados.sort((a, b) => b.largo_m - a.largo_m);
}

function perfil(dem, vertices, muestras = 300) {
  if (vertices.length < 2) throw new Error(i18n('Marca al menos dos puntos en el mapa (botón de dibujar).'));
  const acum = [0];
  for (let i = 1; i < vertices.length; i++) acum.push(acum[i - 1] + distanciaKm(vertices[i - 1], vertices[i]));
  const total = acum.at(-1), d = [], e = [];
  for (let k = 0; k < muestras; k++) {
    const x = total * k / (muestras - 1);
    let i = 1; while (i < acum.length - 1 && acum[i] < x) i++;
    const t = (x - acum[i - 1]) / (acum[i] - acum[i - 1] || 1);
    const lat = vertices[i - 1][0] + t * (vertices[i][0] - vertices[i - 1][0]), lon = vertices[i - 1][1] + t * (vertices[i][1] - vertices[i - 1][1]);
    const [f, c] = aCelda(dem.r, dem.w, dem.h, lat, lon);
    d.push(x); e.push(dem.z[f * dem.w + c]);
  }
  return { d, e, total };
}

function volumen(dem, vertices) {
  const { z, w, h, dx, dy, r } = dem;
  if (vertices.length < 3) throw new Error(i18n('Marca al menos tres puntos en el mapa (botón de dibujar).'));
  const poli = vertices.map(([la, lo]) => aCelda(r, w, h, la, lo));
  const mascara = new Uint8Array(w * h);
  for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) {
    let d = false;
    for (let i = 0, j = poli.length - 1; i < poli.length; j = i++) {
      const [fi, ci] = poli[i], [fj, cj] = poli[j];
      if ((fi > f) !== (fj > f) && c < (cj - ci) * (f - fi) / (fj - fi) + ci) d = !d;
    }
    mascara[f * w + c] = d ? 1 : 0;
  }
  // plano base: mínimos cuadrados sobre el contorno
  const S = [[0, 0, 0], [0, 0, 0], [0, 0, 0]], B = [0, 0, 0];
  let celdas = 0;
  for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) {
    const i = f * w + c;
    if (!mascara[i]) continue;
    celdas++;
    const borde = !f || !c || f === h - 1 || c === w - 1 || !mascara[i - 1] || !mascara[i + 1] || !mascara[i - w] || !mascara[i + w];
    if (!borde || !Number.isFinite(z[i])) continue;
    const v = [c * dx, f * dy, 1];
    for (let a = 0; a < 3; a++) { B[a] += v[a] * z[i]; for (let b = 0; b < 3; b++) S[a][b] += v[a] * v[b]; }
  }
  if (!celdas) throw new Error(i18n('El polígono es más pequeño que una celda (') + Math.round(Math.max(dx, dy)) + ` ${i18n('m): dibuja un polígono más grande o pide más resolución.')}`);
  const det = m => m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
  const D = det(S);
  if (!D) throw new Error(i18n('El polígono no tiene área.'));
  const coef = [0, 1, 2].map(k => det(S.map((fila, i) => fila.map((v, j) => j === k ? B[i] : v))) / D);
  let sobre = 0, bajo = 0;
  for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) {
    const i = f * w + c;
    if (!mascara[i] || !Number.isFinite(z[i])) continue;
    const dif = z[i] - (coef[0] * c * dx + coef[1] * f * dy + coef[2]);
    if (dif > 0) sobre += dif; else bajo -= dif;
  }
  return { mascara, area_m2: celdas * dx * dy, sobre_m3: sobre * dx * dy, bajo_m3: bajo * dx * dy };
}

/* ------------------------------------------------------------ dibujo */
function color(paleta, t) {
  t = Math.min(Math.max(t, 0), 1) * (paleta.length - 1);
  const i = Math.min(Math.floor(t), paleta.length - 2), k = t - i;
  return paleta[i].map((v, j) => v + (paleta[i + 1][j] - v) * k);
}
const PALETAS = {
  terreno: [[26, 70, 52], [86, 128, 72], [190, 174, 112], [142, 101, 74], [236, 233, 225]],
  magma: [[12, 8, 38], [87, 21, 110], [182, 54, 121], [251, 136, 97], [252, 253, 191]],
  calor: [[20, 30, 90], [40, 130, 170], [190, 200, 140], [230, 140, 60], [170, 30, 30]],
  verdes: [[165, 0, 38], [244, 165, 90], [240, 240, 180], [120, 190, 100], [0, 90, 50]],
  viridis: [[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]],
};
/* Pinta una rejilla (w×h) en un canvas, con sombreado opcional. */
function pintar(valores, w, h, paleta, { rango, sombra, mezcla = 1 } = {}) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const ctx = c.getContext('2d'), img = ctx.createImageData(w, h);
  const [min, max] = rango || extremos(valores);
  for (let i = 0; i < w * h; i++) {
    const v = valores[i];
    if (!Number.isFinite(v)) continue;
    let rgb = color(paleta, (v - min) / (max - min || 1));
    if (sombra) rgb = rgb.map(x => x * (1 - mezcla + mezcla * (.35 + .9 * sombra[i])));
    img.data.set([rgb[0], rgb[1], rgb[2], 255], i * 4);
  }
  ctx.putImageData(img, 0, 0);
  return c;
}
/* Amplía y añade escala gráfica y norte, para que la lámina se entienda sola. */
function lamina(base, r, lado = 1200) {
  const k = lado / Math.max(base.width, base.height);
  const c = document.createElement('canvas'); c.width = Math.round(base.width * k); c.height = Math.round(base.height * k);
  const x = c.getContext('2d');
  x.drawImage(base, 0, 0, c.width, c.height);
  const paso = [100, 200, 500, 1000, 2000, 5000, 10000, 20000].filter(m => m <= r.ancho_km * 1000 / 4).at(-1) || 100;
  const largo = paso / (r.ancho_km * 1000) * c.width, u = c.width / 100;
  x.lineCap = 'butt';
  for (const [tinta, ancho] of [['#000', u * 1.1], ['#fff', u * .5]]) { x.strokeStyle = tinta; x.lineWidth = ancho; x.beginPath(); x.moveTo(u * 3, c.height - u * 3); x.lineTo(u * 3 + largo, c.height - u * 3); x.stroke(); }
  x.font = `600 ${u * 2.8}px Texto`; x.lineWidth = u * .6; x.strokeStyle = '#000'; x.fillStyle = '#fff';
  const texto = (t, px, py) => { x.strokeText(t, px, py); x.fillText(t, px, py); };
  texto(paso >= 1000 ? i18n('{0} km', paso / 1000) : `${paso} m`, u * 3, c.height - u * 5);
  texto('N ↑', c.width - u * 9, u * 6);
  return c;
}
function curvasNivel(x, dem, k, intervalo) {
  const { z, w, h } = dem, [min, max] = extremos(z);
  x.strokeStyle = 'rgba(16,18,16,.75)'; x.lineWidth = Math.max(1, k / 4);
  for (let nivel = Math.ceil(min / intervalo) * intervalo; nivel < max; nivel += intervalo) {
    x.beginPath();
    for (let f = 0; f < h - 1; f++) for (let c = 0; c < w - 1; c++) {
      const v = [z[f * w + c], z[f * w + c + 1], z[(f + 1) * w + c + 1], z[(f + 1) * w + c]];
      const p = [[c, f], [c + 1, f], [c + 1, f + 1], [c, f + 1]], corte = [];
      for (let i = 0; i < 4; i++) {
        const j = (i + 1) % 4;
        if ((v[i] < nivel) !== (v[j] < nivel)) { const t = (nivel - v[i]) / (v[j] - v[i]); corte.push([(p[i][0] + t * (p[j][0] - p[i][0]) + .5) * k, (p[i][1] + t * (p[j][1] - p[i][1]) + .5) * k]); }
      }
      for (let i = 0; i + 1 < corte.length; i += 2) { x.moveTo(...corte[i]); x.lineTo(...corte[i + 1]); }
    }
    x.stroke();
  }
}

/* ------------------------------------------------------------ modelo 3D */
function stl(dem, exageracion = 1.5, tamanoMm = 150) {
  const { z, w, h, dx, dy } = dem, [min] = extremos(z);
  const k = tamanoMm / Math.max((w - 1) * dx, (h - 1) * dy), base = 3;
  const alto = i => base + ((Number.isFinite(z[i]) ? z[i] : min) - min) * k * exageracion;
  const sup = (f, c) => [c * dx * k, (h - 1 - f) * dy * k, alto(f * w + c)];
  const inf = (f, c) => [c * dx * k, (h - 1 - f) * dy * k, 0];
  const tri = [];
  for (let f = 0; f < h - 1; f++) for (let c = 0; c < w - 1; c++) {
    tri.push([sup(f, c), sup(f + 1, c), sup(f, c + 1)], [sup(f, c + 1), sup(f + 1, c), sup(f + 1, c + 1)]);
    tri.push([inf(f, c), inf(f, c + 1), inf(f + 1, c)], [inf(f, c + 1), inf(f + 1, c + 1), inf(f + 1, c)]);
  }
  const pared = (a, b) => tri.push([sup(...a), sup(...b), inf(...a)], [inf(...a), sup(...b), inf(...b)]);
  for (let c = 0; c < w - 1; c++) { pared([0, c], [0, c + 1]); pared([h - 1, c + 1], [h - 1, c]); }
  for (let f = 0; f < h - 1; f++) { pared([f + 1, 0], [f, 0]); pared([f, w - 1], [f + 1, w - 1]); }
  const b = new DataView(new ArrayBuffer(84 + tri.length * 50));
  b.setUint32(80, tri.length, true);
  let p = 84;
  for (const t of tri) {
    p += 12; // las normales en cero: el programa de impresión las calcula
    for (const v of t) for (const n of v) { b.setFloat32(p, n, true); p += 4; }
    p += 2;
  }
  return new Uint8Array(b.buffer);
}

/* ------------------------------------------------------------ validación */
function validar() {
  const casos = [], n = 61, dx = 30, dy = 30;
  const caso = (prueba, obtenido, esperado, tol) => casos.push({ prueba, obtenido: +obtenido.toFixed(4), esperado, pasa: Math.abs(obtenido - esperado) <= tol });
  for (const az of [0, 90, 225]) {
    const z = new Float32Array(n * n);
    for (let f = 0; f < n; f++) for (let c = 0; c < n; c++) z[f * n + c] = 1000 - Math.tan(rad(20)) * (c * dx * Math.sin(rad(az)) - f * dy * Math.cos(rad(az)));
    const { pend, ori } = horn({ z, w: n, h: n, dx, dy }), m = 30 * n + 30;
    caso(i18n('Pendiente de un plano de 20° hacia {0}°', az), pend[m], 20, .01);
    caso(i18n('Orientación del mismo plano (error)'), (ori[m] - az + 540) % 360 - 180, 0, .01);
  }
  const v = new Float32Array(41 * 41);
  for (let f = 0; f < 41; f++) for (let c = 0; c < 41; c++) v[f * 41 + c] = Math.abs(c - 20) * 5 + (40 - f);
  const { acum } = flujoD8({ z: v, w: 41, h: 41 });
  caso(i18n('Drenaje al fondo de un valle (celdas)'), acum[39 * 41 + 20], 1521, 80);
  caso(i18n('Ninguna celda se cuenta dos veces (exceso)'), Math.max(0, Math.max(...acum) - v.length), 0, 0);
  return casos;
}
