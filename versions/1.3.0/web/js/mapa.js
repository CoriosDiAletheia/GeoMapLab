'use strict';
/* Mapa, búsqueda y dibujo de áreas. */
const E = {
  punto: guardado.leer('punto', { lat: 19.5126, lon: -103.6174, nombre: 'Volcán de Colima' }),
  campo: guardado.leer('campo', []), recientes: guardado.leer('recientes', []),
  ficha: {}, laminas: [], turno: 0, esri: null, esriClave: '',
  areas: [], area: guardado.leer('area', null), encimadas: [],
};
const raster = (tiles, extra = {}) => ({ type: 'raster', tiles: [tiles], tileSize: 256, ...extra });
const wmsINEGI = (capa, formato, extra = '') => prox(`https://gaia.inegi.org.mx/NLB/tunnel/wms/wms61?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=${capa}&STYLES=&SRS=EPSG:3857&FORMAT=${formato}${extra}&WIDTH=256&HEIGHT=256&BBOX=`) + '{bbox-epsg-3857}';
const BASES = {
  esri: [i18n('Satélite'), raster('esri://{z}/{x}/{y}', { maxzoom: 19, attribution: i18n('Imagen © Esri y proveedores') })],
  topo: [i18n('Topográfico'), raster('https://services.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', { maxzoom: 19, attribution: '© Esri' })],
  claro: [i18n('Gris claro'), raster('https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', { maxzoom: 16, attribution: '© Esri' })],
  inegi: [i18n('Ortofoto INEGI, blanco y negro'), raster(wmsINEGI('ortofotos', 'image/jpeg'), { maxzoom: 18, attribution: 'INEGI' })],
};
maplibregl.addProtocol('esri', async p => {
  const [z, x, y] = p.url.slice(7).split('/').map(Number);
  return { data: (await teselaEsri(z, x, y)).img };
});
const vacio = { type: 'FeatureCollection', features: [] };
const map = new maplibregl.Map({
  container: 'map', attributionControl: false, maxPitch: 75, maxTileCacheSize: 60, refreshExpiredTiles: false, center: [E.punto.lon, E.punto.lat], zoom: 11.6, pitch: 58, bearing: -18,
  style: {
    version: 8,
    sources: {
      base: BASES.esri[1],
      terreno: { type: 'raster-dem', tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'], encoding: 'terrarium', tileSize: 256, maxzoom: 14, attribution: 'Terrain Tiles' },
      geologia: raster('https://tiles.macrostrat.org/carto/{z}/{x}/{y}.png', { attribution: i18n('Geología: Macrostrat') }),
      nombres: raster('https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'),
      infra: { type: 'geojson', data: vacio, attribution: i18n('© colaboradores de OpenStreetMap') }, areas: { type: 'geojson', data: vacio }, dibujo: { type: 'geojson', data: vacio },
    },
    layers: [
      { id: 'vacio', type: 'background', paint: { 'background-color': '#24362d' } },
      { id: 'base', type: 'raster', source: 'base' },
      { id: 'geologia', type: 'raster', source: 'geologia', layout: { visibility: 'none' }, paint: { 'raster-opacity': .6 } },
      { id: 'nombres', type: 'raster', source: 'nombres', paint: { 'raster-opacity': .85 } },
      { id: 'infra-sup', type: 'fill', source: 'infra', filter: ['==', '$type', 'Polygon'], paint: { 'fill-color': ['get', 'col'], 'fill-opacity': .35, 'fill-outline-color': ['get', 'col'] } },
      { id: 'infra-halo', type: 'line', source: 'infra', filter: ['==', '$type', 'LineString'], layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#fff', 'line-opacity': .65, 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 2, 12, 4.5, 16, 7] } },
      { id: 'infra-lin', type: 'line', source: 'infra', filter: ['==', '$type', 'LineString'], layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ['get', 'col'], 'line-width': ['interpolate', ['linear'], ['zoom'], 5, 1.1, 12, 2.6, 16, 4.5] } },
      { id: 'infra-pun', type: 'circle', source: 'infra', filter: ['==', '$type', 'Point'], paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, 2, 12, 5, 16, 7], 'circle-color': ['get', 'col'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.4 } },
      { id: 'areas-sup', type: 'fill', source: 'areas', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['case', ['get', 'sel'], .16, .07] } },
      { id: 'areas-halo', type: 'line', source: 'areas', paint: { 'line-color': '#fff', 'line-width': ['case', ['get', 'sel'], 5.5, 3.5], 'line-opacity': .85 } },
      { id: 'areas-lin', type: 'line', source: 'areas', paint: { 'line-color': ['get', 'color'], 'line-width': ['case', ['get', 'sel'], 3, 1.8] } },
      { id: 'dibujo-area', type: 'fill', source: 'dibujo', filter: ['==', '$type', 'Polygon'], paint: { 'fill-color': '#8fcfa8', 'fill-opacity': .25 } },
      { id: 'dibujo-linea', type: 'line', source: 'dibujo', filter: ['!=', '$type', 'Point'], paint: { 'line-color': '#fff', 'line-width': 2.5, 'line-dasharray': [2, 1.5] } },
      { id: 'dibujo-puntos', type: 'circle', source: 'dibujo', filter: ['==', '$type', 'Point'], paint: { 'circle-radius': 5, 'circle-color': '#1f4b35', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } },
    ],
    terrain: { source: 'terreno', exaggeration: 1.25 },
    sky: { 'sky-color': '#24362d', 'horizon-color': '#a9c4b3', 'sky-horizon-blend': .6, 'atmosphere-blend': 0 },
  },
});
map.addControl(new maplibregl.AttributionControl({ compact: true }), 'bottom-right');
map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'bottom-right');
map.on('error', e => console.warn(e.error?.message || e));
/* MapLibre 5.24 deja la cámara a la altura del punto de salida después de cada vuelo, y a 0 m al volver a poner el relieve:
   en la sierra quedaría bajo el suelo y el mapa saldría negro. Aquí se asienta sobre el terreno en cuanto se conoce su altura. */
const RELIEVE = { source: 'terreno', exaggeration: 1.25 };
let relojSuelo = 0, turnoSuelo = 0;
/* Altura del terreno leída directo de su tesela, para cuando la cámara quedó tan abajo que el mapa ya no pide ninguna. */
async function alturaEn({ lng, lat }) {
  const n = 2 ** 11, x = (lng + 180) / 360 * n, y = (1 - Math.asinh(Math.tan(rad(lat))) / Math.PI) / 2 * n;
  const r = await fetch(map.getStyle().sources.terreno.tiles[0].replace('{z}', 11).replace('{x}', Math.floor(x)).replace('{y}', Math.floor(y)));
  if (!r.ok) return null;
  const b = await createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }), g = new OffscreenCanvas(1, 1).getContext('2d', { willReadFrequently: true });
  g.drawImage(b, -Math.floor(x % 1 * b.width), -Math.floor(y % 1 * b.height)); b.close();
  const [R, G, B] = g.getImageData(0, 0, 1, 1).data;
  return (R * 256 + G + B / 256 - 32768) * RELIEVE.exaggeration;
}
async function asentar() {
  if (!map.getTerrain() || map.isMoving()) return;
  const c = map.getCenter(), turno = ++turnoSuelo;
  let h = map.queryTerrainElevation(c);
  if (!h) { h = await alturaEn(c).catch(() => null); if (turno !== turnoSuelo || !map.getTerrain() || map.isMoving()) return; }
  if (h != null && Math.abs(h - map.getCameraTargetElevation()) > 2) { map.transform.setMinElevationForCurrentTile(Math.min(0, h)); map.jumpTo({ elevation: h }); }
}
/* Durante un vuelo la cámara sigue el terreno poco a poco. */
map.on('move', () => {
  const v = map.isEasing() && map.getTerrain() && map._requestedCameraState; if (!v) return;
  const h = map.queryTerrainElevation(map.getCenter()); if (h) v.setElevation(v.elevation + (h - v.elevation) * .12);
});
function ponerRelieve(on, altura = 0) {
  if (on) map.transform.setMinElevationForCurrentTile(0);             // si guarda el mínimo del lugar anterior no pide ninguna tesela
  map.setTerrain(on ? RELIEVE : null);
  if (on && altura) map.jumpTo({ elevation: altura });
}
map.on('moveend', asentar);
map.on('sourcedata', ev => { if (ev.sourceId === 'terreno' && ev.tile) { clearTimeout(relojSuelo); relojSuelo = setTimeout(asentar, 120); } });
let mapaListo = false;
// «style.load» y no «load»: este espera a que bajen todas las imágenes, y con la red lenta detenía el arranque entero
const listoMapa = new Promise(r => { const ya = () => { if (!mapaListo) { mapaListo = true; r(); } }; map.once('style.load', ya); map.once('load', ya); });
const pin = clase => Object.assign(document.createElement('div'), { className: clase });
const marcador = new maplibregl.Marker({ element: pin('pin') }).setLngLat([E.punto.lon, E.punto.lat]).addTo(map);
let pinesCampo = [];
function pintarPines() {
  pinesCampo.forEach(m => m.remove());
  pinesCampo = E.campo.map(p => { const el = pin('pin campo-pin'); el.title = p.nombre; return new maplibregl.Marker({ element: el }).setLngLat([p.lon, p.lat]).addTo(map); });
}
/* Deja libre lo que tapan los paneles al encuadrar. */
const tapan = m => ({ top: m, bottom: m, left: m + (izq.classList.contains('cerrado') ? 0 : izq.offsetWidth), right: m + (der.classList.contains('cerrado') ? 0 : der.offsetWidth) });
/* Para encuadrar: el mapa suma por su cuenta el margen que dejó el último vuelo. Contarlo dos veces dejaba el área corrida o sin encuadrar. */
const margenes = (m = 50) => { const p = map.getPadding(), q = tapan(m); for (const k in q) q[k] = Math.max(0, q[k] - (p[k] || 0)); return q; };
const encuadrar = c => map.fitBounds([[c[0], c[1]], [c[2], c[3]]], { padding: margenes(), duration: 1400, maxZoom: 17, pitch: map.getPitch(), bearing: map.getBearing() });

/* ------------------------------------------------------------ paneles laterales */
const izq = $('#izq'), der = $('#der');
let panelIzq = '';
function abrirIzq(p) {
  const cerrar = p === panelIzq && !izq.classList.contains('cerrado');
  izq.classList.toggle('cerrado', cerrar); document.body.classList.toggle('izq-abierto', !cerrar);
  $$('#riel button').forEach(b => b.toggleAttribute('aria-current', false));
  if (cerrar) return;
  panelIzq = p;
  $(`#riel [data-p=${p}]`).setAttribute('aria-current', 'page');
  $$('#izq .hoja').forEach(h => { h.hidden = h.id !== 'p-' + p; });
  window.PANELES?.[p]?.();
}
const mostrarIzq = p => { if (panelIzq !== p || izq.classList.contains('cerrado')) abrirIzq(p); else window.PANELES?.[p]?.(); };
$$('#riel button').forEach(b => { b.onclick = () => abrirIzq(b.dataset.p); });
const abrirPanel = () => { der.classList.remove('cerrado'); document.body.classList.add('der-abierto'); $('#btn-sitio').setAttribute('aria-pressed', true); };
const cerrarDer = () => { der.classList.add('cerrado'); document.body.classList.remove('der-abierto'); $('#btn-sitio').setAttribute('aria-pressed', false); };
$('#btn-sitio').onclick = () => der.classList.contains('cerrado') ? abrirPanel() : cerrarDer();
$('#der-cerrar').onclick = cerrarDer;
function ver(nombre) {
  $$('#der .hoja').forEach(v => { v.hidden = v.id !== 'view-' + nombre; });
  $$('#tabs [data-view]').forEach(b => { b.toggleAttribute('aria-current', false); if (b.dataset.view === nombre) b.setAttribute('aria-current', 'page'); });
  if (nombre === 'campo') vistaCampo();
  if (nombre === 'informe') vistaInforme();
}
$$('#tabs [data-view]').forEach(b => { b.onclick = () => ver(b.dataset.view); });

/* ------------------------------------------------------------ punto marcado y búsqueda */
const textoCoords = (lat, lon) => `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
function irA(lat, lon, nombre = '', volar = true) {
  E.punto = { lat: +lat.toFixed(6), lon: +lon.toFixed(6), nombre };
  guardado.poner('punto', E.punto);
  marcador.setLngLat([lon, lat]);
  if (volar) { map.flyTo({ center: [lon, lat], zoom: Math.max(map.getZoom(), 12.5), duration: 1400, padding: tapan(0) }); agregarReciente(E.punto); }
  consultarPunto(); pintarFotos();
}
function agregarReciente(p) {
  E.recientes = [{ lat: p.lat, lon: p.lon, nombre: p.nombre }, ...E.recientes.filter(q => Math.abs(q.lat - p.lat) > 1e-5 || Math.abs(q.lon - p.lon) > 1e-5)].slice(0, 6);
  guardado.poner('recientes', E.recientes); pintarRecientes();
}
function pintarRecientes() {
  const d = $('#recientes');
  d.innerHTML = E.recientes.length > 1 ? E.recientes.slice(1, 5).map((p, i) => `<button type="button" class="chip" data-rec="${i + 1}">${esc(p.nombre || textoCoords(p.lat, p.lon))}</button>`).join('') : '';
  $$('[data-rec]', d).forEach(b => { b.onclick = () => { const p = E.recientes[b.dataset.rec]; irA(p.lat, p.lon, p.nombre); }; });
}
function ubicacion() {
  return new Promise((ok, mal) => navigator.geolocation ? navigator.geolocation.getCurrentPosition(ok, () => mal(new Error(i18n('Windows no dio la ubicación. Actívala en Configuración, Privacidad, Ubicación.'))), { enableHighAccuracy: true, timeout: 20000 }) : mal(new Error(i18n('Esta computadora no da ubicación.'))));
}
const cajaB = $('#coords'), sug = $('#sugerencias');
let turnoB = 0, activaB = -1;
const elegirSug = i => { const b = $$('button', sug)[i]; if (b) b.click(); };
cajaB.addEventListener('input', () => {
  const t = cajaB.value.trim(), turno = ++turnoB;
  activaB = -1;
  if (!t) { sug.hidden = true; return; }
  const c = leerCoordenadas(t);
  if (c) {
    sug.innerHTML = c.error ? `<p class="nota error" style="padding:10px 14px;margin:0">${esc(c.error)}</p>` : `<button type="button"><span>${i18n('Ir a {0}', textoCoords(c.lat, c.lon))}</span><small>${i18n('coordenadas')}</small></button>`;
    sug.hidden = false;
    if (!c.error) $('button', sug).onclick = () => { sug.hidden = true; cajaB.blur(); irA(c.lat, c.lon); };
    return;
  }
  setTimeout(async () => {
    if (turno !== turnoB) return;
    const l = await api('lugares?q=' + encodeURIComponent(t)).catch(() => []);
    if (turno !== turnoB) return;
    sug.innerHTML = l.length ? l.map(x => `<button type="button"><span>${esc(x.nombre)}</span><small>${esc(i18n(x.tipo))}${x.poblacion ? i18n(', {0} hab.', x.poblacion.toLocaleString(LOC)) : ''}</small></button>`).join('') : `<p class="nota" style="padding:10px 14px;margin:0">${i18n('Sin lugares con ese nombre. También puedes pegar coordenadas.')}</p>`;
    sug.hidden = false;
    $$('button', sug).forEach((b, i) => { b.onclick = () => { sug.hidden = true; cajaB.value = l[i].nombre; cajaB.blur(); irA(l[i].lat, l[i].lon, l[i].nombre); }; });
  }, 220);
});
cajaB.addEventListener('keydown', ev => {
  const n = $$('button', sug).length;
  if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); activaB = (activaB + (ev.key === 'ArrowDown' ? 1 : -1) + n) % (n || 1); $$('button', sug).forEach((b, i) => b.classList.toggle('activa', i === activaB)); }
  if (ev.key === 'Escape') { sug.hidden = true; cajaB.blur(); }
});
$('#buscar').addEventListener('submit', ev => { ev.preventDefault(); elegirSug(Math.max(0, activaB)); });
document.addEventListener('pointerdown', ev => { if (!$('#buscar').contains(ev.target)) sug.hidden = true; });

$('#btn-3d').onclick = ev => {
  const b = ev.currentTarget, on = b.getAttribute('aria-pressed') !== 'true';
  b.setAttribute('aria-pressed', on);
  ponerRelieve(on);
  map.easeTo({ pitch: on ? 58 : 0, bearing: on ? -18 : 0, duration: 700 });
};
$('#btn-norte').onclick = () => map.easeTo({ bearing: 0, pitch: 0, duration: 700 });
map.on('mousemove', ev => { $('#lec-pos').textContent = textoCoords(ev.lngLat.lat, ev.lngLat.lng) + (map.getTerrain() ? '' : ''); });
const lecEscala = () => { const c = map.getCenter(); $('#lec-escala').textContent = i18n('{0} m por píxel de pantalla', (156543.03 * Math.cos(rad(c.lat)) / 2 ** (map.getZoom() + 1)).toLocaleString(LOC, { maximumSignificantDigits: 3 })); };
map.on('move', lecEscala); lecEscala();

/* ------------------------------------------------------------ dibujo de áreas */
const D = { tipo: '', pts: [], cursor: null };
const AYUDA = { poligono: i18n('Marca los vértices. Doble clic para cerrar.'), corredor: i18n('Marca la línea de la franja. Doble clic para terminar.'), rectangulo: i18n('Marca dos esquinas opuestas.'), circulo: i18n('Marca el centro y luego la orilla.') };
const distM = (a, b) => distanciaKm(a, b) * 1000;
const textoM = m => m >= 1000 ? i18n('{0} km', (m / 1000).toLocaleString(LOC, { maximumFractionDigits: 2 })) : `${Math.round(m).toLocaleString(LOC)} m`;
const textoA = m2 => m2 >= 1e6 ? `${(m2 / 1e6).toLocaleString(LOC, { maximumFractionDigits: 2 })} km²` : `${(m2 / 1e4).toLocaleString(LOC, { maximumFractionDigits: 2 })} ha`;
function circuloLL([lat, lon], r) { const q = region(lat, lon, 2 * r / 1000); return Array.from({ length: 73 }, (_, i) => [lon + (q.este - lon) * Math.cos(i * Math.PI / 36), lat + (q.norte - lat) * Math.sin(i * Math.PI / 36)]); }
function pintarDibujo() {
  const p = D.cursor && D.tipo ? [...D.pts, D.cursor] : D.pts, c = p.map(([a, b]) => [b, a]), f = D.pts.map(([a, b]) => ({ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [b, a] } }));
  const g = (type, coordinates) => f.push({ type: 'Feature', properties: {}, geometry: { type, coordinates } });
  let txt = AYUDA[D.tipo] || '';
  if (D.tipo === 'poligono' && c.length > 1) c.length > 2 ? g('Polygon', [[...c, c[0]]]) : g('LineString', c);
  if (D.tipo === 'corredor' && c.length > 1) { g('LineString', c); txt = i18n('{0}. Doble clic para terminar.', textoM(p.slice(1).reduce((s, q, i) => s + distM(p[i], q), 0))); }
  if (D.tipo === 'rectangulo' && p.length > 1) { const [[a, b], [x, y]] = p; g('Polygon', [[[b, a], [y, a], [y, x], [b, x], [b, a]]]); txt = `${textoM(distM([a, b], [a, y]))} × ${textoM(distM([a, b], [x, b]))}`; }
  if (D.tipo === 'circulo' && p.length > 1) { const r = distM(p[0], p[1]); if (r > 1) g('Polygon', [circuloLL(p[0], r)]); txt = i18n('Radio de {0}', textoM(r)); }
  map.getSource('dibujo')?.setData({ type: 'FeatureCollection', features: f });
  $('#dibujo-txt').textContent = txt;
  $('#dibujo-ok').hidden = !['poligono', 'corredor'].includes(D.tipo); $('#dibujo-ok').disabled = D.pts.length < (D.tipo === 'corredor' ? 2 : 3);
  $('#dibujo-atras').disabled = !D.pts.length;
}
function empezarDibujo(tipo) {
  D.tipo = tipo; D.pts = []; D.cursor = null;
  map.doubleClickZoom.disable(); map.getCanvas().style.cursor = 'crosshair'; $('#dibujo-barra').hidden = false; pintarDibujo();
  $$('[data-fig]').forEach(b => b.setAttribute('aria-pressed', b.dataset.fig === tipo));
}
function terminarDibujo() {
  const d = { tipo: D.tipo, pts: D.pts };
  D.tipo = ''; D.pts = []; D.cursor = null;
  setTimeout(() => map.doubleClickZoom.enable(), 300); map.getCanvas().style.cursor = ''; $('#dibujo-barra').hidden = true; map.getSource('dibujo')?.setData(vacio);
  $$('[data-fig]').forEach(b => b.setAttribute('aria-pressed', false));
  return d;
}
function cerrarFigura() {
  if (D.pts.length < { poligono: 3, corredor: 2, rectangulo: 2, circulo: 2 }[D.tipo]) return;
  const { tipo, pts } = terminarDibujo();
  if (tipo === 'poligono') formularioArea({ tipo, puntos: pts });
  if (tipo === 'corredor') formularioArea({ tipo, puntos: pts, ancho_m: 500 });
  if (tipo === 'circulo') formularioArea({ tipo, centro: pts[0], radio_m: Math.round(distM(pts[0], pts[1])) });
  if (tipo === 'rectangulo') { const [[a, b], [x, y]] = pts, m = (a + x) / 2; formularioArea({ tipo, centro: [m, (b + y) / 2], ancho_m: Math.round(distM([m, b], [m, y])), alto_m: Math.round(distM([a, b], [x, b])), giro: 0 }); }
}
map.on('mousemove', ev => { if (D.tipo && D.pts.length) { D.cursor = [ev.lngLat.lat, ev.lngLat.lng]; pintarDibujo(); } });
map.on('dblclick', ev => { if (D.tipo) { ev.preventDefault(); cerrarFigura(); } });
map.on('click', ev => {
  const { lat, lng } = ev.lngLat;
  if (D.tipo) {
    const u = D.pts.at(-1);
    if (u) { const a = map.project([u[1], u[0]]); if (Math.hypot(a.x - ev.point.x, a.y - ev.point.y) < 4) return; }   // el segundo clic de un doble clic no es otro vértice
    D.pts.push([+lat.toFixed(7), +lng.toFixed(7)]); pintarDibujo();
    if (['rectangulo', 'circulo'].includes(D.tipo) && D.pts.length === 2) cerrarFigura();
    return;
  }
  const r = 5, f = map.queryRenderedFeatures([[ev.point.x - r, ev.point.y - r], [ev.point.x + r, ev.point.y + r]], { layers: ['infra-pun', 'infra-lin', 'infra-sup'] })[0];
  if (f) { fichaInfra(f.properties.id, ev.lngLat); return; }
  irA(lat, lng, '', false); ver('punto'); abrirPanel();
});
map.on('mousemove', ev => { if (!D.tipo) map.getCanvas().style.cursor = map.queryRenderedFeatures(ev.point, { layers: ['infra-pun', 'infra-lin'] }).length ? 'pointer' : ''; });
$('#dibujo-ok').onclick = cerrarFigura; $('#dibujo-no').onclick = terminarDibujo; $('#dibujo-atras').onclick = () => { D.pts.pop(); pintarDibujo(); };
addEventListener('keydown', ev => {
  if (ev.target.matches?.('input,textarea,select') || $('#dialog').open) return;
  if (ev.key === 'Escape') { if (D.tipo) terminarDibujo(); else cerrarVisor(); }
  if (ev.key === 'Enter' && D.tipo) cerrarFigura();
  if (ev.key === '/' ) { ev.preventDefault(); cajaB.focus(); cajaB.select(); }
});

async function fichaInfra(id, donde) {
  try {
    const f = await api('infra/ficha?id=' + id), n = v => v.toLocaleString(LOC);
    const filas = [[i18n('Categoría'), f.categoria], [i18n('Opera'), f.operador], [i18n('Sustancia'), f.sustancia && i18n(f.sustancia)], [i18n('Largo'), f.largo_m && textoM(f.largo_m)], [i18n('Superficie'), f.area_m2 && textoA(f.area_m2)], [i18n('Población'), f.poblacion && n(f.poblacion)], [i18n('Última edición'), f.fecha], [i18n('Calidad'), f.calidad],
      ...Object.entries(f.detalle).filter(([k]) => !['substance', 'population'].includes(k))].filter(([, v]) => v);
    new maplibregl.Popup({ maxWidth: '340px' }).setLngLat(donde).setHTML(`<h3>${esc(f.nombre || tipoInfra(f.cat, f.tipo))}</h3>${f.nombre ? `<div>${esc(tipoInfra(f.cat, f.tipo))}</div>` : ''}<dl>${filas.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl><a class="enlace" href="${esc(f.enlace)}" target="_blank" rel="noopener">${i18n('Ver en OpenStreetMap')}</a>`).addTo(map);
  } catch (e) { avisar(e.message); }
}
