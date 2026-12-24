'use strict';
/* Fotos del lugar: todas las tomas disponibles sobre el punto, de la más reciente a la más vieja.
   - Esri World Imagery Wayback: cada versión archivada del mapa de Esri; por punto se ven solo las que
     cambiaron la imagen (submétricas: Maxar/Vantor, aéreas), con su fecha de toma real.
   - Sentinel-2 L2A: una pasada cada ~5 días, 10 m por píxel. Es lo más reciente y gratuito. */
const WAYBACK_CFG = 'https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json';
const WAYBACK = 'https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery';

let _versiones = null;
/* Versiones de Wayback ordenadas de la más nueva a la más vieja. */
function versionesWayback() {
  _versiones ||= pedirJSON(WAYBACK_CFG).then(cfg => Object.entries(cfg).map(([num, v]) => ({
    num: +num, version: (v.itemTitle.match(/\d{4}-\d\d-\d\d/) || [''])[0], meta: v.metadataLayerUrl,
  })).filter(v => v.version).sort((a, b) => b.version.localeCompare(a.version))).catch(e => { _versiones = null; throw e; });
  return _versiones;
}
const teselaDe = (lat, lon, z) => {
  const n = 2 ** z;
  return [Math.floor((lon + 180) / 360 * n), Math.floor((1 - Math.log(Math.tan(rad(lat)) + 1 / Math.cos(rad(lat))) / Math.PI) / 2 * n)];
};
/* Fecha de toma, resolución y sensor de la imagen que una versión muestra en el punto. */
async function metaWayback(meta, lat, lon, z) {
  const d = await pedirJSON(consulta(meta + '/identify', {
    geometry: `${lon},${lat}`, geometryType: 'esriGeometryPoint', sr: 4326, layers: 'all', tolerance: 0,
    mapExtent: `${lon - .01},${lat - .01},${lon + .01},${lat + .01}`, imageDisplay: '600,600,96', returnGeometry: false, f: 'json',
  }), {}, 40);
  const c = (d.results || []).map(x => x.attributes || {}).filter(a => +a.MinMapLevel <= z && z <= +a.MaxMapLevel).sort((a, b) => (+b.DrawOrder || 0) - (+a.DrawOrder || 0))[0];
  if (!c) return null;
  const f = String(c.SRC_DATE || '');
  return {
    fecha: /^\d{8}$/.test(f) ? `${f.slice(0, 4)}-${f.slice(4, 6)}-${f.slice(6)}` : '',
    res: +c.SRC_RES || null, sensor: c.SRC_DESC || '', proveedor: c.NICE_DESC || '', max: +c.MaxMapLevel || 19,
  };
}
/* Historial de imágenes de alta resolución en el punto. tilemap dice en qué versión entró la tesela que se ve:
   se salta directo a la versión anterior a esa, así bastan ~10 consultas para 10 años. */
async function historialEsri(lat, lon) {
  const vs = await versionesWayback(), z = 17, [x, y] = teselaDe(lat, lon, z);
  const porNum = new Map(vs.map(v => [v.num, v])), vistos = [];
  for (let i = 0; i < vs.length && vistos.length < 25;) {
    Descarga.revisar();
    const t = await pedirJSON(`${WAYBACK}/MapServer/tilemap/${vs[i].num}/${z}/${y}/${x}/1/1`, {}, 30);
    if (!t?.data?.[0]) break;
    const v = porNum.get(t.select?.[0]) || vs[i];
    vistos.push(v);
    const sig = vs.findIndex(w => w.version < v.version);
    if (sig < 0) break;
    i = sig;
  }
  const lista = await Promise.all(vistos.map(async v => {
    let m = null;
    try { m = await metaWayback(v.meta, lat, lon, z); } catch (e) { console.warn('wayback meta', e); }
    return { fuente: 'esri', num: v.num, version: v.version, fecha: m?.fecha || '', res: m?.res || null, sensor: m?.sensor || '', proveedor: m?.proveedor || '', max: m?.max || 19 };
  }));
  // la misma toma reprocesada aparece en varias versiones: se queda la más nueva
  const unicas = new Map();
  for (const e of lista) { const k = e.fecha ? `${e.fecha}|${e.sensor}` : `v${e.num}`; if (!unicas.has(k)) unicas.set(k, e); }
  return [...unicas.values()];
}
/* Pasadas de Sentinel-2 sobre la zona en los últimos `dias`, agrupadas por día. */
async function escenasS2(r, dias = 120) {
  const items = await buscarSTAC({
    collections: ['sentinel-2-l2a'], bbox: [r.oeste, r.sur, r.este, r.norte],
    datetime: `${new Date(Date.now() - dias * 864e5).toISOString()}/..`, query: { 'eo:cloud_cover': { lt: 90 } },
    sortby: [{ field: 'properties.datetime', direction: 'desc' }], limit: 100,
  });
  const dias_ = new Map();
  for (const it of items) {
    const f = it.properties.datetime.slice(0, 10);
    if (!dias_.has(f)) dias_.set(f, { fuente: 's2', fecha: f, items: [], nubes: 100, plataforma: String(it.properties.platform || 'sentinel-2').toUpperCase() });
    const d = dias_.get(f); d.items.push(it); d.nubes = Math.min(d.nubes, +it.properties['eo:cloud_cover'] || 0);
  }
  return [...dias_.values()];
}

/* ------------------------------------------------------------ imágenes */
async function teselaWayback(num, z, x, y) {
  for (let d = 0; d <= 5; d++) {
    Descarga.revisar();
    let r;
    try { r = await fetch(`${WAYBACK}/WMTS/1.0.0/default028mm/MapServer/tile/${num}/${z - d}/${y >> d}/${x >> d}`, { signal: Descarga.senal }); } catch (e) { Descarga.revisar(); continue; }
    if (!r.ok) continue;
    const blob = await r.blob();
    if (blob.size < 200) continue;
    const img = await createImageBitmap(blob);
    if (!d) return { img, bytes: blob.size, nivel: z };
    const lado = 256 / 2 ** d;
    const parte = await createImageBitmap(img, (x - ((x >> d) << d)) * lado, (y - ((y >> d) << d)) * lado, lado, lado, { resizeWidth: 256, resizeHeight: 256, resizeQuality: 'high' });
    img.close();
    return { img: parte, bytes: blob.size, nivel: z - d };
  }
  throw new Error(i18n('sin tesela'));
}
const FOTO_MAX_PX = 6000;
/* Imagen de una versión de Wayback sobre la región, al detalle real de esa toma (Web Mercator). */
async function fotoEsri(e, r, estado) {
  const cosl = Math.cos(rad(r.lat));
  let z = limitar(Math.round(Math.log2(MPP_Z0 * cosl / (e.res || .5))), 15, Math.min(19, e.max || 19));
  while (z > 12 && r.ancho_km * 1000 / (MPP_Z0 * cosl / 2 ** z) > FOTO_MAX_PX) z--;
  const n = 2 ** z, x0 = mercatorX(r.oeste), x1 = mercatorX(r.este), y0 = mercatorY(r.norte), y1 = mercatorY(r.sur);
  const lado = Math.round((x1 - x0) * n * 256), c = document.createElement('canvas');
  c.width = lado; c.height = Math.round(lado * (y1 - y0) / (x1 - x0));
  const g = c.getContext('2d'), k = lado / (x1 - x0), cola = [];
  for (let i = Math.floor(x0 * n); i <= Math.floor(x1 * n); i++) for (let j = Math.floor(y0 * n); j <= Math.floor(y1 * n); j++) cola.push([i, j]);
  const total = cola.length;
  Descarga.prever(total, total * BYTES_TESELA_ESRI);
  let hechas = 0, fallidas = 0, gruesas = 0;
  await Promise.all(Array.from({ length: 6 }, async () => {
    while (cola.length) {
      const [i, j] = cola.pop();
      try {
        const t = await teselaWayback(e.num, z, i, j);
        if (t.nivel < z) gruesas++;
        g.drawImage(t.img, (i / n - x0) * k, (j / n - y0) * k, k / n + 1, k / n + 1); t.img.close?.();
        Descarga.leido(t.bytes);
      } catch (err) { if (Descarga.cancelado) throw err; fallidas++; }
      Descarga.tesela();
      estado(i18n('Foto del {0}: {1} de {2} teselas', e.fecha || e.version, ++hechas, total));
    }
  }));
  if (fallidas === total) throw new Error(i18n('No se pudo descargar esa foto. Revisa la conexión.'));
  Descarga.completa();
  return { canvas: c, mpp: r.ancho_km * 1000 / c.width, nota: gruesas ? i18n('{0} % ampliado de un nivel menor', Math.round(100 * gruesas / total)) : '' };
}
/* Color natural de Sentinel-2 (B04, B03, B02) sobre la región, en lat/lon. Se muestra a 2.5 m por píxel
   interpolado para que se lea mejor, pero el detalle real es de 10 m. */
async function fotoS2(e, r, estado) {
  const lado = limitar(Math.round(Math.max(r.ancho_km, r.alto_km) * 1000 / 2.5), 200, 2400);
  const w = lado, h = Math.round(lado * r.alto_km / r.ancho_km);
  Descarga.satelite = e.plataforma;
  estado(i18n('Sentinel-2 del {0}: abriendo los archivos', e.fecha));
  const bandas = ['red', 'green', 'blue', 'scl'], trabajos = [];
  await Promise.all(e.items.flatMap(it => bandas.map(async b => { trabajos.push({ it, b, ...await prepararUTM(it.assets[b].href, r, 10, epsgDe(it)) }); })));
  sumaPlanes(trabajos);
  const datos = Object.fromEntries(bandas.map(b => [b, new Float32Array(w * h).fill(NaN)]));
  for (const it of e.items) {
    const aplicado = it.properties['earthsearch:boa_offset_applied'];
    for (const t of trabajos.filter(x => x.it === it)) {
      estado(i18n('Sentinel-2 del {0}: leyendo la banda {1}', e.fecha, { red: i18n('roja'), green: i18n('verde'), blue: i18n('azul'), scl: i18n('de nubes') }[t.b]));
      const info = it.assets[t.b]['raster:bands']?.[0] || {};
      const leido = await leerBandaUTM(t, r, w, h, t.b !== 'scl', 0);
      const extra = t.b === 'scl' || aplicado ? 0 : (info.offset || 0) / (info.scale || 1);
      const d = datos[t.b];
      for (let i = 0; i < w * h; i++) if (d[i] !== d[i]) d[i] = leido[i] + extra;
    }
  }
  Descarga.completa();
  // estiramiento común a las tres bandas (conserva el color) entre los percentiles 0.5 y 98.5
  const muestra = [];
  for (let i = 0; i < w * h; i += 7) { const v = (datos.red[i] + datos.green[i] + datos.blue[i]) / 3; if (v > 0) muestra.push(v); }
  if (!muestra.length) throw new Error(i18n('Esa pasada no cubre la zona.'));
  muestra.sort((a, b) => a - b);
  const lo = muestra[Math.floor(muestra.length * .005)], hi = muestra[Math.floor(muestra.length * .985)], esc_ = 1 / Math.max(1, hi - lo);
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'), img = g.createImageData(w, h);
  let nubes = 0, validos = 0;
  for (let i = 0; i < w * h; i++) {
    const s = datos.scl[i];
    if (s === s) { validos++; if (s === 3 || s === 8 || s === 9 || s === 10) nubes++; }
    for (const [k, b] of [[0, 'red'], [1, 'green'], [2, 'blue']]) {
      const v = datos[b][i];
      img.data[i * 4 + k] = v === v ? 255 * Math.pow(Math.min(1, Math.max(0, (v - lo) * esc_)), .7) : 0;
    }
    img.data[i * 4 + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  return { canvas: c, mpp: 10, nubesZona: validos ? Math.round(100 * nubes / validos) : null };
}

/* ------------------------------------------------------------ texto */
function haceCuanto(fecha) {
  if (!/^\d{4}-\d\d-\d\d$/.test(fecha || '')) return '';
  const dias = Math.round((Date.now() - Date.parse(fecha + 'T12:00:00Z')) / 864e5);
  if (dias < 1) return i18n('hoy');
  if (dias < 2) return i18n('ayer');
  if (dias < 45) return i18n('hace {0} días', dias);
  if (dias < 548) return i18n('hace {0} meses', Math.round(dias / 30.4));
  const a = dias / 365.25;
  return i18n('hace {0} años', a < 10 ? a.toFixed(1).replace('.0', '') : Math.round(a));
}
const fechaLarga = f => /^\d{4}-\d\d-\d\d$/.test(f || '') ? new Date(f + 'T12:00:00Z').toLocaleDateString(LOC, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }) : i18n('fecha desconocida');
const resTexto = m => m == null ? '' : m < 1 ? `${Math.round(m * 100)} cm` : `${+m.toFixed(1)} m`;
