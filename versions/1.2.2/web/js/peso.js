'use strict';
/* Qué tan fino es el dato de origen de cada función y cuánto cuesta bajarlo. Sin DOM: se prueba en Node.
   Las cifras de bytes por píxel y los tamaños de tesela salen de medir los archivos reales
   (Copernicus GLO-30, Sentinel-2 L2A en Earth Search, Landsat C2 L2 en Planetary Computer, ESA WorldCover, Esri). */
const PASOS_M = [1000, 720, 480, 360, 240, 180, 120, 90, 60, 45, 30, 20, 15, 10, 7.5, 5, 3, 2, 1.5, 1, .75, .5, .3, .25];   // del más grueso al más fino
const MIN_PX = 48;

const BANDAS_S2 = {
  red: { res: 10, bpp: [1.35, 1.39, 1.41, 1.38, 1.39], tesela: [1024, 512, 512, 512, 512] },
  green: { res: 10, bpp: [1.4, 1.42, 1.43, 1.4, 1.4], tesela: [1024, 512, 512, 512, 512] },
  blue: { res: 10, bpp: [1.4, 1.42, 1.43, 1.4, 1.4], tesela: [1024, 512, 512, 512, 512] },
  nir: { res: 10, bpp: [1.56, 1.58, 1.58, 1.53, 1.53], tesela: [1024, 512, 512, 512, 512] },
  nir08: { res: 20, bpp: [1.5, 1.52, 1.5, 1.5], tesela: [1024, 512, 512, 512] },
  swir16: { res: 20, bpp: [1.48, 1.52, 1.49, 1.49], tesela: [1024, 512, 512, 512] },
  swir22: { res: 20, bpp: [1.45, 1.5, 1.48, 1.48], tesela: [1024, 512, 512, 512] },
  scl: { res: 20, bpp: [.04, .05, .05, .05, .05], tesela: [512, 256, 256, 256, 256] },
};
const BANDAS_LANDSAT = {
  lwir11: { res: 30, bpp: [.98, 1.03, 1.07, 1.1, 1.14, 1.2, 1.24], tesela: [256, 128, 128, 128, 128, 128, 128] },
  qa: { res: 30, bpp: [.01, .02, .03, .05, .06, .09, .12], tesela: [256, 128, 128, 128, 128, 128, 128] },
};
const BANDA_WORLDCOVER = { res: 9.28, bpp: [.06, .08, .11, .13, .15, .16, .17], tesela: [1024, 1024, 1024, 1024, 1024, 1024, 1024] };
const BPP_DEM = [2.44, 2.59, 2.74, 2.93];
const BYTES_TESELA_ESRI = 9000;

/* El tope de píxeles por lado lo pone la memoria del teléfono, no la resolución del dato:
   se deja pedir tanto como quepa (con aviso), hasta ~1.5 GB entre el cálculo y la lámina final. */
const MEM_MAX_MB = 1500, MEM_HOJA = 6, LIENZO_MAX = 10000;
const tope = (mem, lienzo = 8192) => Math.min(lienzo, Math.floor(Math.sqrt(MEM_MAX_MB * 1e6 / (mem + MEM_HOJA))));
const s2 = (nativa, bandas, mem) => ({ fuente: 's2', nativa, bandas, maxPx: tope(mem), mem });
const dem = (mem, extra = {}) => ({ fuente: 'dem', nativa: 30, maxPx: tope(mem), mem, ...extra });
const FUNCIONES = {
  sombra: dem(24), pendiente: dem(28), curvas: dem(24), drenaje: dem(70), lineas: dem(60), perfil: dem(24), volumen: dem(40), stl: dem(60, { maxPx: 1200 }),
  ndvi: s2(10, ['nir', 'red', 'scl'], 36), ndwi: s2(10, ['green', 'nir', 'scl'], 36), oxidos: s2(10, ['red', 'blue', 'scl', 'nir'], 40),
  arcillas: s2(20, ['swir16', 'swir22', 'scl', 'nir', 'red'], 44), ferrosos: s2(20, ['swir16', 'nir08', 'scl', 'nir', 'red'], 44),
  temp: { fuente: 'landsat', nativa: 100, maxPx: tope(40), mem: 40 },
  cobertura: { fuente: 'wc', nativa: 10, maxPx: tope(14), mem: 14 },
  mosaico: { fuente: 'esri', nativa: 0.3, maxPx: tope(10, LIENZO_MAX), mem: 10 },
};
const NOMBRE_FUENTE = { dem: i18n('Copernicus mide la altura cada 30 m'), s2: i18n('Sentinel-2 mide cada {n} m'), landsat: i18n('La banda térmica de Landsat mide cada 100 m'), wc: i18n('ESA WorldCover mide cada 10 m'), esri: i18n('Aquí la imagen de Esri llega a {n} m') };

const mercatorX = g => (g + 180) / 360;
const mercatorY = g => (1 - Math.log(Math.tan(rad(g)) + 1 / Math.cos(rad(g))) / Math.PI) / 2;
const MPP_Z0 = 156543.03;

/* Tamaño de píxel más fino con dato real. En Esri depende del lugar y se consulta (ctx.esri = {mpp, nivel}). */
function nativaDe(k, ctx = {}) { return k === 'mosaico' && ctx.esri ? ctx.esri.mpp : FUNCIONES[k].nativa; }

/* Tamaños de píxel que ofrece el control deslizante, del más grueso al más fino. */
function pasosDe(k, ladoKm, ctx = {}) {
  const f = FUNCIONES[k];
  if (k === 'mosaico' && ctx.lat != null) {            // un paso por nivel de teselas; se ofrecen dos más allá de lo que Esri tiene, con aviso
    const pasos = [];
    for (let z = 8; z <= Math.min(22, ctx.esri ? ctx.esri.nivel + 2 : 20); z++) {
      const p = MPP_Z0 * Math.cos(rad(ctx.lat)) / 2 ** z, px = ladoKm * 1000 / p;
      if (px >= MIN_PX && px <= f.maxPx) pasos.push(p);
    }
    if (pasos.length) return pasos;
  }
  const fino = Math.max(PASOS_M.at(-1), ladoKm * 1000 / f.maxPx), grueso = ladoKm * 1000 / MIN_PX;
  const pasos = PASOS_M.filter(p => p >= fino * .999 && p <= grueso * 1.001);
  return pasos.length ? pasos : [Math.max(PASOS_M.find(p => p >= fino) ?? fino, 1)];
}
function pasoPorDefecto(k, ladoKm, ctx = {}) {
  const pasos = pasosDe(k, ladoKm, ctx), meta = Math.max(nativaDe(k, ctx), ladoKm * 1000 / 1000);
  return pasos.filter(p => p >= meta * .999).at(-1) ?? pasos[0];
}
/* Lo que el usuario eligió, ajustado a lo que hoy ofrece el deslizador. */
function pasoValido(k, ladoKm, elegido, ctx = {}) {
  const pasos = pasosDe(k, ladoKm, ctx);
  if (elegido == null) return pasoPorDefecto(k, ladoKm, ctx);
  return pasos.reduce((a, b) => Math.abs(Math.log(b / elegido)) < Math.abs(Math.log(a / elegido)) ? b : a);
}

const limitar = (v, a, b) => Math.min(Math.max(v, a), b);
function dimensiones(k, r, p) {
  const m = FUNCIONES[k].maxPx;
  return [limitar(Math.round(r.ancho_km * 1000 / p), MIN_PX, m), limitar(Math.round(r.alto_km * 1000 / p), MIN_PX, m)];
}

/* Aviso cuando se pide más finura de la que tiene el dato. Vacío si todo bien. */
function avisoResolucion(k, p, ctx = {}) {
  const n = nativaDe(k, ctx);
  if (p >= n * .999) return '';
  const f = FUNCIONES[k], dato = NOMBRE_FUENTE[f.fuente].replace('{n}', (+n.toFixed(2)).toString());
  const extra = (k === 'arcillas' || k === 'ferrosos') ? ` ${i18n('(sus bandas infrarrojas de onda corta son de 20 m; el resto de Sentinel-2 llega a 10 m)')}` : '';
  const accion = f.fuente === 'dem' ? i18n('solo suaviza el relieve') : i18n('solo se ve más grande');
  return i18n('{0}{1}. A {2} m por píxel no hay más detalle: {3} y pesa más.', dato, extra, +p.toFixed(2), accion);
}

/* Esperanza del peso para una banda en un archivo cuya posición dentro de las teselas no se conoce de antemano. */
function pesoBanda(ladoKm, p, b, margen = 1.06) {
  let k = 0;
  while (k + 1 < b.bpp.length && b.res * 2 ** (k + 1) <= p * 1.02) k++;
  const ventana = ladoKm * 1000 / (b.res * 2 ** k) * margen + 2, T = b.tesela[k], porEje = ventana / T + 1;
  return { teselas: porEje * porEje, bytes: porEje * bytesPedidos(porEje * T * T * b.bpp[k]) + BLOQUE };    // + la cabecera del archivo
}
/* Copernicus: las teselas caen en una rejilla conocida, así que se cuenta exacto. */
function pesoDEM(r, p) {
  let teselas = 0, bytes = 0;
  for (let la = Math.floor(r.sur); la <= Math.floor(r.norte); la++)
    for (let lo = Math.floor(r.oeste); lo <= Math.floor(r.este); lo++) {
      const cog = { ox: lo, oy: la + 1, rx: 1 / 3600, ry: 1 / 3600, escalas: [1, 2, 4, 8], niveles: [3600, 1800, 900, 450].map((n, i) => ({ W: n, H: n, tw: 1024, th: 1024, cuentas: null, bpp: BPP_DEM[i] })) };
      const plan = ventanaCOG(cog, nivelPara(cog, p / M_POR_GRADO), [r.oeste, r.sur, r.este, r.norte]);
      if (plan) { teselas += plan.teselas; bytes += plan.bytes + BLOQUE; }
    }
  return { teselas, bytes };
}
/* Nivel de teselas de la imagen pedida (puede pasar de lo que Esri tiene) y el nivel del que de verdad se bajan teselas. */
const nivelPedido = (lat, p) => limitar(Math.ceil(Math.log2(MPP_Z0 * Math.cos(rad(lat)) / p) - 1e-6), 8, 22);
function nivelMosaico(lat, p, ctx = {}) { return Math.min(nivelPedido(lat, p), ctx.esri ? ctx.esri.nivel : 19); }
function teselasMosaico(r, z) {
  const n = 2 ** z, x0 = mercatorX(r.oeste), x1 = mercatorX(r.este), y0 = mercatorY(r.norte), y1 = mercatorY(r.sur);
  return (Math.floor(x1 * n) - Math.floor(x0 * n) + 1) * (Math.floor(y1 * n) - Math.floor(y0 * n) + 1);
}

/* Cuánto se baja, de qué tamaño sale la imagen y cuánta memoria pide. r es la región de la zona. */
function pesoEstimado(k, r, p, ctx = {}) {
  const f = FUNCIONES[k];
  let [w, h] = dimensiones(k, r, p), teselas = 0, bytes = 0, nivel = null;
  if (f.fuente === 'dem') ({ teselas, bytes } = pesoDEM(r, p));
  else if (f.fuente === 's2') for (const b of f.bandas) { const e = pesoBanda(r.ancho_km, p, BANDAS_S2[b]); teselas += e.teselas; bytes += e.bytes; }
  else if (f.fuente === 'landsat') for (const b of [BANDAS_LANDSAT.lwir11, BANDAS_LANDSAT.qa]) { const e = pesoBanda(r.ancho_km, p, b); teselas += 3 * e.teselas; bytes += 3 * e.bytes; }   // con nubes hay que mirar varias tomas hasta dar con una despejada
  else if (f.fuente === 'wc') ({ teselas, bytes } = pesoBanda(r.ancho_km, p, BANDA_WORLDCOVER));
  else if (f.fuente === 'esri') { nivel = nivelMosaico(r.lat, p, ctx); teselas = teselasMosaico(r, nivel); w = h = limitar(Math.round(r.ancho_km * 1000 / p), MIN_PX, f.maxPx); bytes = teselas * BYTES_TESELA_ESRI; }
  return { w, h, teselas: Math.max(1, Math.round(teselas)), bytes, memMB: w * h * (f.mem + MEM_HOJA) / 1e6, nivel };
}
const pesoTexto = bytes => bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3)).toLocaleString(LOC)} KB` : `${(bytes / 1e6).toLocaleString(LOC, { maximumFractionDigits: bytes < 1e7 ? 1 : 0 })} MB`;
