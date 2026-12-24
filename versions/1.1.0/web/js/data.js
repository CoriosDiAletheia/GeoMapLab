'use strict';
/* Consultas a los servicios públicos. */
const FUENTES = {
  esri: ['Esri World Imagery', i18n('Condiciones de Esri; revisar antes de uso comercial')],
  cop30: ['Copernicus DEM GLO-30', i18n('Licencia Copernicus DEM, con crédito')],
  macrostrat: ['Macrostrat', 'CC-BY 4.0'],
  soilgrids: ['ISRIC SoilGrids 2.0', 'CC-BY 4.0'],
  power: ['NASA POWER', i18n('Uso libre con crédito')],
  metno: ['MET Norway', 'CC-BY 4.0'],
  inegi5: [i18n('INEGI, relieve de 5 m'), i18n('Libre uso con crédito')],
  sentinel1: ['Copernicus Sentinel-1 RTC', 'CC-BY 4.0'],
  semarnat: [i18n('SEMARNAT, ductos'), i18n('Información pública federal')],
  propios: [i18n('Trazos propios'), i18n('Del usuario')],
  comcat: ['USGS ComCat', i18n('Dominio público')],
  gvp: ['Smithsonian GVP', i18n('Uso con cita')],
  mrds: ['USGS MRDS', i18n('Dominio público; sin actualizar desde 2011')],
  sentinel: ['Copernicus Sentinel-2', i18n('Datos Copernicus, con crédito')],
  landsat: ['USGS Landsat C2 L2', i18n('Dominio público')],
  worldcover: ['ESA WorldCover 2021', 'CC-BY 4.0'],
  campo: [i18n('Datos de campo propios'), i18n('Del usuario')],
};

/* Donde Esri no tiene imagen a un nivel manda una tesela gris de "sin datos" con código 200.
   Con blankTile=false responde 404: entonces se amplía la del nivel anterior. */
const teselas = new Map();
function teselaDirecta(z, x, y) {
  const clave = `${z}/${y}/${x}`;
  if (!teselas.has(clave)) {
    teselas.set(clave, fetch(`https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${clave}?blankTile=false`)
      .then(r => r.ok ? r.blob() : null)
      .catch(() => { teselas.delete(clave); return null; })); // el 404 llega sin CORS
    if (teselas.size > 300) teselas.delete(teselas.keys().next().value);
  }
  return teselas.get(clave);
}
async function teselaEsri(z, x, y) {
  for (let d = 0; d <= 6 && z - d >= 0; d++) {
    const blob = await teselaDirecta(z - d, x >> d, y >> d);
    if (!blob) continue;
    const img = await createImageBitmap(blob);
    if (!d) return { img, nivel: z, bytes: blob.size };
    const lado = 256 / 2 ** d;
    const parte = await createImageBitmap(img, (x - ((x >> d) << d)) * lado, (y - ((y >> d) << d)) * lado, lado, lado, { resizeWidth: 256, resizeHeight: 256, resizeQuality: 'high' });
    img.close();
    return { img: parte, nivel: z - d, bytes: blob.size };
  }
  throw new Error(i18n('Sin imagen'));
}
/* Nivel más fino con imagen real en un punto, y sus metros por píxel. */
async function detalleEsri(lat, lon) {
  for (let z = 19; z >= 10; z--) {
    const n = 2 ** z, x = Math.floor((lon + 180) / 360 * n), y = Math.floor((1 - Math.log(Math.tan(rad(lat)) + 1 / Math.cos(rad(lat))) / Math.PI) / 2 * n);
    if (await teselaDirecta(z, x, y)) return { nivel: z, mpp: 156543.03 * Math.cos(rad(lat)) / n };
  }
  throw new Error(i18n('No pude consultar la imagen. Revisa la conexión.'));
}

async function esri(lat, lon) {
  const d = await pedirJSON(consulta('https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/identify', {
    geometry: `${lon},${lat}`, geometryType: 'esriGeometryPoint', sr: 4326, layers: 'all', tolerance: 1,
    mapExtent: `${lon - .01},${lat - .01},${lon + .01},${lat + .01}`, imageDisplay: '600,600,96', returnGeometry: false, f: 'json',
  }));
  let mejor = null;
  for (const { attributes: a = {} } of d.results || []) {
    const f = String(a['DATE (YYYYMMDD)'] || '');
    if (!/^\d{8}$/.test(f) || !(+a.MinMapLevel <= 18 && 18 <= +a.MaxMapLevel) || !a['RESOLUTION (M)']) continue;
    if (!mejor || +a.DrawOrder > mejor.orden)
      mejor = { orden: +a.DrawOrder, fecha: `${f.slice(0, 4)}-${f.slice(4, 6)}-${f.slice(6)}`, resolucion: +a['RESOLUTION (M)'], precision: parseFloat(a['ACCURACY (M)']) || null, proveedor: a.SOURCE };
  }
  return mejor;
}

const geologia = (lat, lon) => api(`geologia?lat=${lat}&lon=${lon}`);      // el motor la pide a Macrostrat y la traduce
const VOLCANES = { 'Stratovolcano': i18n('Estratovolcán'), 'Volcanic field': i18n('Campo volcánico'), 'Shield': i18n('Volcán en escudo'), 'Caldera': i18n('Caldera'), 'Lava dome': i18n('Domo de lava'), 'Pyroclastic cone': i18n('Cono piroclástico'), 'Cinder cone': i18n('Cono de ceniza'), 'Complex': i18n('Volcán complejo'), 'Compound': i18n('Volcán compuesto'), 'Maar': i18n('Maar'), 'Fissure vent': i18n('Fisura volcánica'), 'Submarine': i18n('Volcán submarino'), 'Explosion crater': i18n('Cráter de explosión'), 'Tuff ring': i18n('Anillo de toba') };

const SUELOS = { clay: i18n('Arcilla'), sand: i18n('Arena'), silt: i18n('Limo'), phh2o: 'pH', soc: i18n('Carbono orgánico'), nitrogen: i18n('Nitrógeno total'), cec: i18n('Intercambio catiónico'), bdod: i18n('Densidad aparente') };
async function suelo(lat, lon) {
  const p = new URLSearchParams({ lat, lon, depth: '0-5cm' });
  Object.keys(SUELOS).forEach(k => p.append('property', k));
  ['mean', 'Q0.05', 'Q0.95'].forEach(v => p.append('value', v));
  const [props, clase] = await Promise.all([
    pedirJSON('https://rest.isric.org/soilgrids/v2.0/properties/query?' + p, {}, 60),
    pedirJSON(`https://rest.isric.org/soilgrids/v2.0/classification/query?lat=${lat}&lon=${lon}&number_classes=1`, {}, 60).catch(() => null),
  ]);
  const unidad = u => !u || u === '-' ? '' : ' ' + u;
  return {
    grupo: clase?.wrb_class_name || i18n('sin dato'),
    valores: (props.properties?.layers || []).map(l => {
      const v = l.depths[0].values, d = l.unit_measure.d_factor || 1;
      const n = x => x == null ? null : +(x / d).toFixed(2);
      return { nombre: SUELOS[l.name] || l.name, valor: n(v.mean), bajo: n(v['Q0.05']), alto: n(v['Q0.95']), unidad: l.name === 'phh2o' ? '' : unidad(l.unit_measure.target_units) };
    }),
  };
}

async function clima(lat, lon) {
  const anio = new Date().getFullYear() - 1;
  const [a, h] = await Promise.all([
    pedirJSON(consulta('https://api.met.no/weatherapi/locationforecast/2.0/compact', { lat: lat.toFixed(3), lon: lon.toFixed(3) })),
    pedirJSON(consulta('https://power.larc.nasa.gov/api/temporal/daily/point', { parameters: 'T2M,T2M_MAX,T2M_MIN,PRECTOTCORR', community: 'AG', latitude: lat, longitude: lon, start: `${anio}0101`, end: `${anio}1231`, format: 'JSON' })),
  ]);
  const l = k => Object.values(h.properties.parameter[k]).filter(v => v > -900), x = a.properties.timeseries[0].data.instant.details;
  return {
    ahora: i18n('{0} °C, {1} % humedad, viento {2} km/h', x.air_temperature, Math.round(x.relative_humidity), Math.round(x.wind_speed * 3.6)),
    anio, media: +(l('T2M').reduce((s, v) => s + v, 0) / l('T2M').length).toFixed(1),
    maxima: Math.max(...l('T2M_MAX')), minima: Math.min(...l('T2M_MIN')),
    lluvia: Math.round(l('PRECTOTCORR').reduce((s, v) => s + v, 0)),
  };
}

const cajaKm = (lat, lon, km) => { const r = region(lat, lon, km * 2); return r; };
async function sismos(lat, lon) {
  const d = await pedirJSON(consulta('https://earthquake.usgs.gov/fdsnws/event/1/query', { format: 'geojson', latitude: lat, longitude: lon, maxradiuskm: 100, minmagnitude: 4, starttime: '1970-01-01', orderby: 'magnitude', limit: 200 }));
  return d.features.map(f => ({ nombre: f.properties.place, magnitud: f.properties.mag, fecha: new Date(f.properties.time).toISOString().slice(0, 10), lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1], km: +distanciaKm([lat, lon], [f.geometry.coordinates[1], f.geometry.coordinates[0]]).toFixed(1) }));
}
async function volcanes(lat, lon) {
  const r = cajaKm(lat, lon, 200);
  const d = await pedirJSON(prox(consulta('https://webservices.volcano.si.edu/geoserver/GVP-VOTW/ows', { service: 'WFS', version: '1.0.0', request: 'GetFeature', outputFormat: 'application/json', typeName: 'GVP-VOTW:Smithsonian_VOTW_Holocene_Volcanoes', cql_filter: `BBOX(GeoLocation,${r.oeste},${r.sur},${r.este},${r.norte})` })), {}, 60);
  return d.features.map(f => ({ nombre: f.properties.Volcano_Name, tipo: VOLCANES[String(f.properties.Primary_Volcano_Type).replace(/\(.*/, '')] || f.properties.Primary_Volcano_Type, erupcion: f.properties.Last_Eruption_Year, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1], km: +distanciaKm([lat, lon], [f.geometry.coordinates[1], f.geometry.coordinates[0]]).toFixed(1) }))
    .filter(v => v.km <= 200).sort((a, b) => a.km - b.km);
}
async function minas(lat, lon) {
  const r = cajaKm(lat, lon, 50);
  const texto = await (await pedir(consulta('https://mrdata.usgs.gov/services/wfs/mrds', { service: 'WFS', version: '1.1.0', request: 'GetFeature', typename: 'mrds', maxFeatures: 1000, bbox: `${r.sur},${r.oeste},${r.norte},${r.este},urn:ogc:def:crs:EPSG::4326` }), {}, 90)).text();
  const xml = new DOMParser().parseFromString(texto, 'text/xml');
  const t = (n, nombre) => n.getElementsByTagNameNS('*', nombre)[0]?.textContent.trim() || '';
  return [...xml.getElementsByTagNameNS('*', 'mrds')].map(s => {
    const pos = t(s, 'pos').split(/\s+/).map(Number);
    return { nombre: t(s, 'site_name'), estado: t(s, 'dev_stat'), elementos: t(s, 'code_list'), lat: pos[0], lon: pos[1], km: +distanciaKm([lat, lon], pos).toFixed(1) };
  }).filter(s => s.km <= 50).sort((a, b) => a.km - b.km);
}

/* ------------------------------------------------------- próximas tomas */
const CONSTELACIONES = [
  { col: 'sentinel-2-l2a', ciclo: 10, tipo: i18n('Óptico'), res: '10 m' },
  { col: 'landsat-c2-l2', ciclo: 16, tipo: i18n('Óptico y térmico'), res: i18n('30 m (15 m en blanco y negro)') },
  { col: 'sentinel-1-grd', ciclo: 12, tipo: i18n('Radar, ve a través de nubes'), res: '10 m' },
];
function proyectar(fechas, ciclo, ahora, hasta) {
  const ultima = fechas[0];
  if (ahora - ultima > 3 * ciclo * 864e5) return null;
  const coinciden = fechas.filter(f => { const v = (ultima - f) / 864e5 / ciclo; return Math.abs(v - Math.round(v)) * ciclo < .05; }).length;
  const futuras = [];
  for (let s = +ultima + ciclo * 864e5; s <= hasta; s += ciclo * 864e5) if (s > ahora) futuras.push(new Date(s));
  return { futuras, confianza: coinciden >= 3 ? i18n('alta') : coinciden === 2 ? i18n('media') : i18n('baja') };
}
async function proximasTomas(lat, lon, dias) {
  const ahora = Date.now(), hasta = ahora + dias * 864e5, avisos = [], lista = [];
  let nubes = {};
  try {
    const d = await pedirJSON(consulta('https://api.met.no/weatherapi/locationforecast/2.0/compact', { lat: lat.toFixed(3), lon: lon.toFixed(3) }));
    d.properties.timeseries.forEach(q => { nubes[q.time.slice(0, 13)] = Math.round(q.data.instant.details.cloud_area_fraction); });
  } catch { avisos.push(i18n('Sin pronóstico de nubes.')); }
  await Promise.all(CONSTELACIONES.map(async k => {
    try {
      const fs = await buscarSTAC({ collections: [k.col], intersects: { type: 'Point', coordinates: [lon, lat] }, datetime: `${new Date(ahora - 90 * 864e5).toISOString()}/${new Date(ahora).toISOString()}`, limit: 200, sortby: [{ field: 'properties.datetime', direction: 'desc' }] });
      const grupos = {};
      for (const { properties: p } of fs) {
        const orbita = p['landsat:wrs_path'] ? i18n('trayectoria {0}', +p['landsat:wrs_path']) : p['sat:relative_orbit'] != null ? i18n('órbita {0}', p['sat:relative_orbit']) : i18n('órbita {0}', +(/_R(\d{3})_/.exec(p['s2:product_uri'] || '')?.[1] || 0));
        const fecha = new Date(p.datetime);
        (grupos[`${p.platform}|${orbita}`] ||= new Map()).has(p.datetime.slice(0, 10)) || grupos[`${p.platform}|${orbita}`].set(p.datetime.slice(0, 10), fecha);
      }
      for (const [clave, mapa] of Object.entries(grupos)) {
        const pr = proyectar([...mapa.values()].sort((a, b) => b - a), k.ciclo, ahora, hasta);
        pr?.futuras.forEach(f => lista.push({ fecha: f, satelite: clave.split('|')[0].replace(/^./, c => c.toUpperCase()), tipo: k.tipo, res: k.res, confianza: pr.confianza, nubes: k.tipo.startsWith(i18n('Radar')) ? null : nubes[f.toISOString().slice(0, 13)] ?? null }));
      }
    } catch (e) { avisos.push(`${k.col}: ${e.message}`); }
  }));
  return { lista: lista.sort((a, b) => a.fecha - b.fecha), avisos };
}

/* ------------------------------------------------------- imágenes satelitales */
function utm(lat, lon, zona, sur) {
  const a = 6378137, f = 1 / 298.257223563, e2 = f * (2 - f), ep = e2 / (1 - e2), k0 = .9996;
  const p = rad(lat), l = rad(lon - ((zona - 1) * 6 - 180 + 3));
  const N = a / Math.sqrt(1 - e2 * Math.sin(p) ** 2), T = Math.tan(p) ** 2, C = ep * Math.cos(p) ** 2, A = Math.cos(p) * l;
  const M = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * p - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * Math.sin(2 * p) + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * Math.sin(4 * p) - (35 * e2 ** 3 / 3072) * Math.sin(6 * p));
  return [k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep) * A ** 5 / 120) + 5e5,
    k0 * (M + N * Math.tan(p) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24 + (61 - 58 * T + T * T + 600 * C - 330 * ep) * A ** 6 / 720)) + (sur ? 1e7 : 0)];
}
/* Lee un COG en UTM para una región: elige la versión reducida que corresponde a `p` metros por píxel
   y prepara la ventana; la lectura y el remuestreo a la rejilla lat/lon van aparte. */
const zonaDe = epsg => ({ zona: epsg % 100, sur: Math.floor(epsg / 100) === 327 });
async function prepararUTM(url, r, p, epsg) {
  const { zona, sur } = zonaDe(epsg), cog = await abrirCOG(url);
  const puntos = [[r.sur, r.oeste], [r.sur, r.este], [r.norte, r.oeste], [r.norte, r.este], [r.sur, r.lon], [r.norte, r.lon], [r.lat, r.oeste], [r.lat, r.este]].map(([a, o]) => utm(a, o, zona, sur));
  const x = puntos.map(e => e[0]), y = puntos.map(e => e[1]);
  return { cog, zona, sur, plan: ventanaCOG(cog, nivelPara(cog, p), [Math.min(...x), Math.min(...y), Math.max(...x), Math.max(...y)]) };
}
/* UTM de la rejilla lat/lon calculada en nodos cada `paso` píxeles e interpolada: error de centímetros en 50 km. */
function rejillaUTM(r, w, h, zona, sur, paso = 16) {
  const nf = Math.ceil(h / paso) + 1, nc = Math.ceil(w / paso) + 1, X = new Float64Array(nf * nc), Y = new Float64Array(nf * nc);
  for (let i = 0; i < nf; i++) for (let j = 0; j < nc; j++) {
    const [x, y] = utm(r.norte - (i * paso / h) * (r.norte - r.sur), r.oeste + (j * paso / w) * (r.este - r.oeste), zona, sur);
    X[i * nc + j] = x; Y[i * nc + j] = y;
  }
  return { X, Y, nc, paso };
}
let rejillaGuardada = null;
function rejillaDe(r, w, h, zona, sur) {
  const k = [r.sur, r.oeste, r.norte, r.este, w, h, zona, sur].join('|');
  if (rejillaGuardada?.k !== k) rejillaGuardada = { k, g: rejillaUTM(r, w, h, zona, sur) };
  return rejillaGuardada.g;
}
/* Pone en `destino` (w×h, lat/lon) los valores de la ventana, solo donde todavía no hay dato. */
function volcarUTM(destino, w, h, g, plan, datos, bilineal, umbral) {
  const { X, Y, nc, paso } = g;
  for (let f = 0; f < h; f++) {
    const tf = (f + .5) / paso, i0 = Math.floor(tf), af = tf - i0;
    for (let c = 0; c < w; c++) {
      const i = f * w + c;
      if (destino[i] === destino[i]) continue;
      const tc = (c + .5) / paso, j0 = Math.floor(tc), ac = tc - j0, k = i0 * nc + j0;
      const x = (X[k] * (1 - ac) + X[k + 1] * ac) * (1 - af) + (X[k + nc] * (1 - ac) + X[k + nc + 1] * ac) * af;
      const y = (Y[k] * (1 - ac) + Y[k + 1] * ac) * (1 - af) + (Y[k + nc] * (1 - ac) + Y[k + nc + 1] * ac) * af;
      const val = muestra(datos, plan.w, plan.h, (x - plan.x0) / plan.px, (plan.y0 - y) / plan.py, bilineal, umbral);
      if (val === val) destino[i] = val;
    }
  }
}
async function leerBandaUTM(t, r, w, h, bilineal, umbral) {
  const salida = new Float32Array(w * h).fill(NaN);
  if (!t.plan) return salida;
  volcarUTM(salida, w, h, rejillaDe(r, w, h, t.zona, t.sur), t.plan, await leerVentana(t.cog, t.plan), bilineal, umbral);
  return salida;
}
const sumaPlanes = ts => { const p = ts.map(t => t.plan).filter(Boolean); Descarga.prever(p.reduce((s, x) => s + x.teselas, 0), p.reduce((s, x) => s + x.bytes, 0)); };
const INDICES = {
  ndvi: [i18n('Vegetación (NDVI)'), 'nir', 'red', true, 'verdes', false],
  ndwi: [i18n('Agua (NDWI)'), 'green', 'nir', true, 'viridis', false],
  oxidos: [i18n('Óxidos de hierro (indicador)'), 'red', 'blue', false, 'magma', true],
  arcillas: [i18n('Arcillas e hidroxilos (indicador)'), 'swir16', 'swir22', false, 'magma', true],
  ferrosos: [i18n('Minerales ferrosos (indicador)'), 'swir16', 'nir08', false, 'viridis', true],
};
const epsgDe = it => +(it.properties['proj:epsg'] || String(it.properties['proj:code'] || '').split(':')[1]);
async function indiceEspectral(clave, r, w, h, p) {
  const [, ba, bb, normalizado, , sinVegetacion] = INDICES[clave];
  const items = await buscarSTAC({ collections: ['sentinel-2-l2a'], bbox: [r.oeste, r.sur, r.este, r.norte], datetime: `${new Date(Date.now() - 365 * 864e5).toISOString()}/..`, query: { 'eo:cloud_cover': { lt: 10 } }, sortby: [{ field: 'properties.datetime', direction: 'desc' }], limit: 30 });
  if (!items.length) throw new Error(i18n('No hay tomas Sentinel-2 despejadas en el último año.'));
  const dia = items[0].properties.datetime.slice(0, 10);
  Descarga.satelite = String(items[0].properties.platform || 'sentinel-2').toUpperCase();
  const bandas = [...new Set([ba, bb, 'scl', ...(sinVegetacion ? ['nir', 'red'] : [])])];
  const delDia = items.filter(i => i.properties.datetime.startsWith(dia));
  const trabajos = [];
  await Promise.all(delDia.flatMap(it => bandas.map(async b => { trabajos.push({ it, b, ...await prepararUTM(it.assets[b].href, r, p, epsgDe(it)) }); })));
  sumaPlanes(trabajos);
  const datos = Object.fromEntries(bandas.map(b => [b, new Float32Array(w * h).fill(NaN)]));
  for (const it of delDia) {
    const aplicado = it.properties['earthsearch:boa_offset_applied'];
    for (const t of trabajos.filter(x => x.it === it)) {
      const info = it.assets[t.b]['raster:bands']?.[0] || {};
      const leido = await leerBandaUTM(t, r, w, h, t.b !== 'scl', 0);
      const extra = t.b === 'scl' || aplicado ? 0 : (info.offset || 0) / (info.scale || 1);
      for (let i = 0; i < w * h; i++) if (Number.isNaN(datos[t.b][i])) datos[t.b][i] = leido[i] + extra;
    }
  }
  Descarga.completa();
  const v = new Float32Array(w * h).fill(NaN);
  for (let i = 0; i < w * h; i++) {
    const a = datos[ba][i], b = datos[bb][i], scl = datos.scl[i];
    if (!(a > 0 && b > 0) || [1, 3, 8, 9, 10, 11].includes(scl)) continue;
    if (sinVegetacion && ((datos.nir[i] - datos.red[i]) / (datos.nir[i] + datos.red[i]) > .4 || scl === 6)) continue;
    v[i] = normalizado ? (a - b) / (a + b) : a / b;
  }
  if (!v.some(Number.isFinite)) throw new Error(i18n('Sin píxeles útiles (vegetación, agua o nubes).'));
  return { valores: v, dia };
}
async function temperatura(r, w, h, p) {
  const items = await buscarSTAC({ collections: ['landsat-c2-l2'], bbox: [r.oeste, r.sur, r.este, r.norte], datetime: `${new Date(Date.now() - 365 * 864e5).toISOString()}/..`, query: { platform: { in: ['landsat-8', 'landsat-9'] }, 'eo:cloud_cover': { lt: 30 } }, sortby: [{ field: 'datetime', direction: 'desc' }], limit: 6 }, 'https://planetarycomputer.microsoft.com/api/stac/v1/search');
  if (!items.length) throw new Error(i18n('No hay tomas Landsat despejadas en el último año.'));
  const token = (await pedirJSON('https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2')).token;
  let mejor = null;
  for (const it of items) {
    Descarga.satelite = String(it.properties.platform || 'landsat').toUpperCase().replace('-', ' ');
    const trabajos = await Promise.all(['lwir11', 'qa_pixel'].map(a => prepararUTM(`${it.assets[a].href}?${token}`, r, p, epsgDe(it))));
    sumaPlanes(trabajos);
    const dn = await leerBandaUTM(trabajos[0], r, w, h, true, 0), qa = await leerBandaUTM(trabajos[1], r, w, h, false, -1);
    const v = new Float32Array(w * h).fill(NaN);
    let utiles = 0;
    for (let f = 0; f < h; f++) for (let c = 0; c < w; c++) {
      const i = f * w + c;
      let nube = false;
      for (let a = -3; a <= 3 && !nube; a++) for (let b = -3; b <= 3; b++) { const q = qa[(f + a) * w + c + b]; if (c + b >= 0 && c + b < w && q & 30) { nube = true; break; } }
      if (!nube && dn[i] > 0) { v[i] = dn[i] * 0.00341802 + 149 - 273.15; utiles++; }
    }
    if (!mejor || utiles > mejor.utiles) mejor = { valores: v, utiles, dia: it.properties.datetime.slice(0, 10) };
    if (utiles > .9 * w * h) break;
  }
  Descarga.completa();
  if (!mejor.utiles) throw new Error(i18n('Las tomas recientes están cubiertas de nubes.'));
  return mejor;
}
const COBERTURA = { 10: [i18n('Árboles'), [0, 100, 0]], 20: [i18n('Matorral'), [255, 187, 34]], 30: [i18n('Pastizal'), [255, 255, 76]], 40: [i18n('Cultivos'), [240, 150, 255]], 50: [i18n('Construido'), [250, 0, 0]], 60: [i18n('Suelo desnudo'), [180, 180, 180]], 70: [i18n('Nieve'), [240, 240, 240]], 80: [i18n('Agua'), [0, 100, 200]], 90: [i18n('Humedal'), [0, 150, 160]], 95: [i18n('Manglar'), [0, 207, 117]], 100: [i18n('Musgos y líquenes'), [250, 230, 160]] };
async function cobertura(r, w, h, p) {
  const t3 = g => Math.floor(g / 3) * 3, trabajos = [];
  for (let la = t3(r.sur); la <= t3(r.norte); la += 3) for (let lo = t3(r.oeste); lo <= t3(r.este); lo += 3) {
    const n = `${la >= 0 ? 'N' : 'S'}${String(Math.abs(la)).padStart(2, '0')}${lo >= 0 ? 'E' : 'W'}${String(Math.abs(lo)).padStart(3, '0')}`;
    try {
      const cog = await abrirCOG(prox(`https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_${n}_Map.tif`));
      const plan = ventanaCOG(cog, nivelPara(cog, p / M_POR_GRADO), [r.oeste, r.sur, r.este, r.norte]);
      if (plan) trabajos.push({ cog, plan });
    } catch (e) { Descarga.revisar(); console.warn(e); }
  }
  sumaPlanes(trabajos);
  const lectura = new Float32Array(w * h).fill(NaN);
  for (const { cog, plan } of trabajos) {
    try { volcarGeo(lectura, w, h, r, plan, await leerVentana(cog, plan), false, 0); } catch (e) { Descarga.revisar(); console.warn(e); }
  }
  Descarga.completa();
  const v = new Uint8Array(w * h);
  for (let i = 0; i < v.length; i++) if (lectura[i] === lectura[i]) v[i] = lectura[i];
  if (!v.some(x => x)) throw new Error(i18n('Sin datos de cobertura aquí.'));
  return v;
}
