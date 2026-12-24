'use strict';
/* Partes de la app del teléfono que se usan igual en el escritorio: ficha del sitio, libreta, fotos, próximas tomas e informe del punto. */
const fmtP = p => `${(+p.toFixed(p < 10 ? 2 : p < 100 ? 1 : 0)).toLocaleString(LOC)} m`;
/* Detalle real de la imagen Esri en este punto: se consulta una vez por punto. */
const claveEsri = () => `${E.punto.lat.toFixed(4)},${E.punto.lon.toFixed(4)}`;
async function asegurarEsri() {
  if (E.esri && E.esriClave === claveEsri()) return E.esri;
  const real = await detalleEsri(E.punto.lat, E.punto.lon);
  E.esri = real; E.esriClave = claveEsri();
  return real;
}
/* ============================================================ sitio */
const seccion = (id, titulo) => `<div id="s-${id}"><h3>${titulo}</h3><p class="tenue">${i18n('Consultando…')}</p></div>`;
const poner = (id, titulo, html) => { const d = $('#s-' + id); if (d) d.innerHTML = `<h3>${titulo}</h3>${html}`; };
const lista = (items, fn, vacio = i18n('Sin registros.')) => items.length ? `<ul class="lista">${items.slice(0, 8).map(fn).join('')}</ul>${items.length > 8 ? `<p class="nota">${i18n('y {0} más', items.length - 8)}</p>` : ''}` : `<p class="tenue">${vacio}</p>`;

function horizonte(dem) {
  // el perfil real oeste-este que pasa por el punto
  const c = $('#horizonte');
  if (!c) return;
  const x = c.getContext('2d'), f = Math.floor(dem.h / 2), fila = dem.z.slice(f * dem.w, (f + 1) * dem.w);
  const [min, max] = extremos(fila);
  c.width = c.clientWidth * 2; c.height = 108;
  x.beginPath();
  fila.forEach((v, i) => { const px = i / (dem.w - 1) * c.width, py = 100 - ((v || min) - min) / (max - min || 1) * 90; i ? x.lineTo(px, py) : x.moveTo(px, py); });
  x.strokeStyle = '#8fcfa8'; x.lineWidth = 2.5; x.stroke();
  x.lineTo(c.width, 108); x.lineTo(0, 108);
  const g = x.createLinearGradient(0, 0, 0, 108); g.addColorStop(0, 'rgba(62,125,90,.45)'); g.addColorStop(1, 'rgba(62,125,90,0)');
  x.fillStyle = g; x.fill();
  x.fillStyle = '#e9e7e0'; x.beginPath(); x.arc(c.width / 2, 100 - ((fila[Math.floor(dem.w / 2)] || min) - min) / (max - min || 1) * 90, 6, 0, 7); x.fill();
}

async function consultarPunto() {
  const turno = ++E.turno, { lat, lon, nombre } = E.punto;
  const ficha = E.ficha = { lat, lon, nombre };
  $('#ficha').innerHTML = `
    <div class="cota"><div class="big" id="cota">…<small>m</small></div>
      <div><h2>${esc(nombre || i18n('Punto marcado'))}</h2><p class="mono">${lat.toFixed(5)}, ${lon.toFixed(5)}</p></div></div>
    <canvas id="horizonte"></canvas><p class="nota" id="pend">${i18n('Leyendo elevación Copernicus 30 m…')}</p>
    ${seccion('geo', i18n('Geología'))}${seccion('suelo', i18n('Suelo, 0 a 5 cm'))}${seccion('clima', i18n('Clima'))}${seccion('img', i18n('Imagen satelital'))}
    ${seccion('volc', i18n('Volcanes a 200 km'))}${seccion('sis', i18n('Sismos de magnitud 4 o más a 100 km'))}${seccion('min', i18n('Minas y yacimientos a 50 km'))}
    <h3>${i18n('Cuánto confiar')}</h3><div id="s-conf"></div>`;
  confianza();
  const tarea = async (clave, id, titulo, pedirlo, html) => {
    try {
      const r = await pedirlo();
      if (turno !== E.turno) return;
      ficha[clave] = r; poner(id, titulo, html(r)); confianza();
    } catch (e) { if (turno === E.turno) poner(id, titulo, `<p class="tenue">${i18n('No disponible: {0}. Vuelve a marcar el punto para reintentar.', esc(e.message))}</p>`); }
  };
  (async () => {
    try {
      const dem = await demDe(region(lat, lon, 4), 134);
      if (turno !== E.turno) return;
      const [f, c] = aCelda(dem.r, dem.w, dem.h, lat, lon), i = f * dem.w + c, { pend, ori } = horn(dem);
      ficha.elevacion = dem.z[i]; ficha.pendiente = pend[i]; ficha.orientacion = ori[i];
      $('#cota').innerHTML = `${Math.round(dem.z[i]).toLocaleString(LOC)}<small>m</small>`;
      $('#pend').textContent = i18n('Pendiente {0}°, hacia el {1}. Perfil oeste–este de 4 km.', pend[i].toFixed(1), [i18n('norte'), i18n('noreste'), i18n('este'), i18n('sureste'), i18n('sur'), i18n('suroeste'), i18n('oeste'), i18n('noroeste')][Math.round(ori[i] / 45) % 8]);
      horizonte(dem); confianza();
    } catch (e) { if (turno === E.turno) $('#pend').textContent = `${i18n('Sin elevación:')} ` + e.message; }
  })();
  tarea('geologia', 'geo', i18n('Geología'), () => geologia(lat, lon), r => lista(r, u => `<li><div>${esc(u.litologia || u.nombre)}<small>${esc(u.nombre)}</small></div><span class="tenue">${esc(u.edad)}</span></li>`, i18n('Sin cartografía aquí.')));
  tarea('suelo', 'suelo', i18n('Suelo, 0 a 5 cm'), () => suelo(lat, lon), r => `<dl class="datos"><dt>${i18n('Grupo más probable')}</dt><dd>${esc(r.grupo)}</dd>${r.valores.map(v => `<dt>${v.nombre}</dt><dd>${v.valor == null ? i18n('sin dato') : v.valor + v.unidad}</dd>`).join('')}</dl><p class="nota">${i18n('Modelo a 250 m.')}</p>`);
  tarea('clima', 'clima', i18n('Clima'), () => clima(lat, lon), r => `<dl class="datos"><dt>${i18n('Ahora')}</dt><dd>${esc(r.ahora)}</dd><dt>${i18n('Media {0}', r.anio)}</dt><dd>${r.media} °C</dd><dt>${i18n('Extremas')}</dt><dd>${i18n('{0} a {1}', r.minima, r.maxima)} °C</dd><dt>${i18n('Lluvia {0}', r.anio)}</dt><dd>${r.lluvia} mm</dd></dl>`);
  tarea('esri', 'img', i18n('Imagen satelital'), () => esri(lat, lon), r => r ? `<dl class="datos"><dt>${i18n('Fecha de toma')}</dt><dd>${r.fecha}</dd><dt>${i18n('Detalle real')}</dt><dd>${r.resolucion} m</dd><dt>${i18n('Error de posición')}</dt><dd>${r.precision ? '±' + r.precision + ' m' : i18n('no publicado')}</dd><dt>${i18n('Proveedor')}</dt><dd>${esc(r.proveedor)}</dd></dl>` : `<p class="tenue">${i18n('Sin metadatos.')}</p>`);
  tarea('volcanes', 'volc', i18n('Volcanes a 200 km'), () => volcanes(lat, lon), r => lista(r, v => `<li><div>${esc(v.nombre)}<small>${i18n('{0}, última erupción {1}', esc(v.tipo), esc(v.erupcion ?? i18n('sin dato')))}</small></div><span class="mono">${i18n('{0} km', v.km)}</span></li>`));
  tarea('sismos', 'sis', i18n('Sismos de magnitud 4 o más a 100 km'), () => sismos(lat, lon), r => lista(r, s => `<li><div>M ${s.magnitud}<small>${esc(s.nombre)}, ${s.fecha}</small></div><span class="mono">${i18n('{0} km', s.km)}</span></li>`));
  tarea('minas', 'min', i18n('Minas y yacimientos a 50 km'), () => minas(lat, lon), r => lista(r, m => `<li><div>${esc(m.nombre)}<small>${esc([m.estado, m.elementos].filter(Boolean).join(', '))}</small></div><span class="mono">${i18n('{0} km', m.km)}</span></li>`));
}

function fichasConfianza(f) {
  const r = [];
  if (f.elevacion != null) {
    r.push([i18n('Elevación'), `${Math.round(f.elevacion)} m`, '±4 m (90 %)', f.pendiente > 30 ? i18n('media') : i18n('alta'), i18n('Copernicus GLO-30; peor en pendiente fuerte y bosque')]);
    const g = Math.tan(rad(f.pendiente)), s = 2 * Math.sqrt(12) / (8 * 30);
    r.push([i18n('Pendiente'), `${f.pendiente.toFixed(1)}°`, `±${(Math.atan(s / (1 + g * g)) * 180 / Math.PI).toFixed(1)}°`, i18n('media'), i18n('Celdas de 30 m, no ve rasgos pequeños')]);
  }
  for (const v of f.suelo?.valores || []) if ([i18n('Arcilla'), i18n('Arena'), 'pH'].includes(v.nombre) && v.valor != null) {
    const ancho = (v.alto - v.bajo) / Math.abs(v.valor || 1);
    r.push([i18n('Suelo: {0}', v.nombre), v.valor + v.unidad, i18n('{0} a {1}', v.bajo, v.alto), ancho < .25 ? i18n('alta') : ancho < .8 ? i18n('media') : i18n('baja'), i18n('Intervalo 5–95 % de SoilGrids')]);
  }
  if (f.esri) r.push([i18n('Posición en la imagen'), f.esri.fecha, f.esri.precision ? `±${f.esri.precision} m` : i18n('no publicada'), f.esri.precision <= 5 ? i18n('alta') : i18n('media'), i18n('Metadatos de Esri')]);
  if (f.geologia) r.push([i18n('Geología'), i18n('unidad cartografiada'), i18n('contactos ± cientos de m'), i18n('baja'), i18n('Cartografía regional')]);
  if (f.clima) r.push([i18n('Clima'), i18n('modelo'), '±1–2 °C', i18n('media'), i18n('No es una estación en sitio')]);
  return r;
}
function confianza() {
  const d = $('#s-conf');
  if (!d) return;
  const r = fichasConfianza(E.ficha);
  d.innerHTML = r.length ? `<ul class="lista">${r.map(([n, v, m, c, b]) => `<li><div>${n}: ${esc(v)}<small>${esc(m)}. ${esc(b)}</small></div><span class="conf ${c}">${c}</span></li>`).join('')}</ul>` : `<p class="tenue">${i18n('Aparece al llegar los datos.')}</p>`;
}

const MAX_LAMINAS = 12;
function pintarLaminas() {
  const d = $('#laminas');
  if (!d) return;
  d.innerHTML = '';
  E.laminas.forEach(l => d.append(figuraLamina(l)));
}
function figuraLamina(l, quitar = true) {
  const f = document.createElement('figure'); f.className = 'lamina';
  f.append(l.canvas);
  f.insertAdjacentHTML('beforeend', `<figcaption><b>${esc(l.titulo)}</b>${esc(l.texto)}</figcaption><div class="fila">${l.foto ? `<button class="btn" data-g="ver">${i18n('Ampliar')}</button>` : ''}<button class="btn" data-g="png">${i18n('Guardar en sus dos carpetas')}</button>${l.r ? '<button class="btn" data-g="geo">QGIS / Earth</button>' : ''}${l.csv ? `<button class="btn" data-g="csv">${i18n('Datos CSV')}</button>` : ''}${quitar ? `<button class="btn" data-g="x">${i18n('Quitar')}</button>` : ''}</div>`);
  $$('[data-g]', f).forEach(b => { b.onclick = () => accionLamina(l, b.dataset.g); });
  l.canvas.onclick = l.foto ? () => visor(copiaMarcada(l.sinMarco), l.titulo) : null;
  return f;
}
/* Pone láminas nuevas al principio; las imágenes de datos van a resolución completa, así que se conservan
   las recientes hasta ~120 millones de píxeles. */
function guardarLaminas(nuevas) {
  E.laminas.unshift(...nuevas.slice().reverse());
  let px = 0;
  E.laminas = E.laminas.filter((l, i) => { const c = l.sinMarco || l.canvas; px += c.width * c.height; return i < nuevas.length || (i < MAX_LAMINAS && px <= 120e6); });
  pintarLaminas();
}
/* ============================================================ campo */
const guardarCampo = () => { const ok = guardado.poner('campo', E.campo); pintarPines(); return ok; };
function vistaCampo() {
  const d = $('#view-campo');
  d.innerHTML = `<h2>${i18n('Libreta de campo')}</h2><p class="tenue">${i18n('Se guarda en esta computadora.')}</p>
    <div class="fila"><button class="btn primario" id="c-nuevo">${i18n('En mi ubicación')}</button><button class="btn" id="c-marcado">${i18n('En el punto marcado')}</button></div>
    <div class="fila"><button class="btn" id="c-importar">${i18n('Importar archivo')}</button><button class="btn" id="c-exportar">${i18n('Exportar')}</button><button class="btn" id="c-comparar">${i18n('Comparar alturas')}</button></div>
    <input type="file" id="c-file" accept=".csv,.gpx,.kml,.geojson,.json" hidden>
    <div id="c-res"></div>
    <ul class="lista">${E.campo.map((p, i) => `<li><div data-i="${i}">${esc(p.nombre)}<small class="mono">${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}${p.elevacion != null ? `, ${Math.round(p.elevacion)} m` : ''}</small><small>${esc(p.notas)}</small>${p.foto ? `<img src="${p.foto}" alt="${i18n('Foto de {0}', esc(p.nombre))}" style="max-width:120px;border-radius:8px;margin-top:6px">` : ''}</div><button data-borrar="${i}" class="tenue" aria-label="${i18n('Borrar {0}', esc(p.nombre))}">${i18n('Borrar')}</button></li>`).join('') || `<li class="tenue">${i18n('Todavía no hay puntos. Registra el primero o importa un CSV, GPX o KML.')}</li>`}</ul>`;
  $('#c-nuevo').onclick = () => ocupado(i18n('Leyendo tu ubicación'), async () => { const { coords } = await ubicacion(); formulario(coords.latitude, coords.longitude, coords.altitude, coords.accuracy); });
  $('#c-marcado').onclick = () => formulario(E.punto.lat, E.punto.lon, null, null);
  $('#c-importar').onclick = () => $('#c-file').click();
  $('#c-file').onchange = ev => importar(ev.target.files[0]);
  $('#c-exportar').onclick = exportarCampo;
  $('#c-comparar').onclick = comparar;
  $$('[data-i]', d).forEach(x => { x.onclick = () => { const p = E.campo[x.dataset.i]; irA(p.lat, p.lon, p.nombre); abrirPanel('peek'); ver('punto'); }; });
  $$('[data-borrar]', d).forEach(b => { b.onclick = async () => { const p = E.campo[b.dataset.borrar]; if (await dialogo(i18n('Borrar punto'), `<p>${i18n('Se borrará')} <b>${esc(p.nombre)}</b> ${i18n('y su foto. No se puede deshacer.')}</p>`, [[i18n('Conservar'), 'no'], [i18n('Borrar'), 'si', 'primario']]) === 'si') { E.campo.splice(b.dataset.borrar, 1); guardarCampo(); vistaCampo(); } }; });
}
function reducirFoto(archivo) {
  return createImageBitmap(archivo).then(img => {
    const k = Math.min(1, 900 / Math.max(img.width, img.height)), c = document.createElement('canvas');
    c.width = img.width * k; c.height = img.height * k; c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL('image/jpeg', .72);
  });
}
async function formulario(lat, lon, alt, precision) {
  $('#busy').hidden = true;
  const v = dialogo(i18n('Nuevo punto'), `<p class="mono">${lat.toFixed(6)}, ${lon.toFixed(6)}${precision ? ` (±${Math.round(precision)} m)` : ''}</p>
    <label class="campo">${i18n('Nombre')}<input id="f-nombre" value="M-${String(E.campo.length + 1).padStart(2, '0')}"></label>
    <label class="campo">${i18n('Elevación en metros (opcional)')}<input id="f-elev" inputmode="decimal" value="${alt != null ? Math.round(alt) : ''}"></label>
    <label class="campo">${i18n('Notas: roca, color, textura, rumbo y echado')}<textarea id="f-notas" rows="3"></textarea></label>
    <label class="campo">${i18n('Foto')}<input id="f-foto" type="file" accept="image/*"></label>`,
    [[i18n('Cancelar'), 'no'], [i18n('Guardar punto'), 'si', 'primario']]);
  if (await v !== 'si') return;
  const elev = parseFloat($('#f-elev').value.replace(',', '.'));
  const foto = $('#f-foto').files[0];
  E.campo.push({ nombre: $('#f-nombre').value.trim() || `M-${E.campo.length + 1}`, lat, lon, elevacion: Number.isFinite(elev) ? elev : null, precision, notas: $('#f-notas').value.trim(), fecha: new Date().toISOString(), foto: foto ? await reducirFoto(foto).catch(() => null) : null });
  if (!guardarCampo()) E.campo.at(-1).foto = null, guardarCampo();
  vistaCampo(); avisar(i18n('Punto guardado.'));
}
function leerPuntos(texto, nombre) {
  const ok = p => Number.isFinite(p.lat) && Number.isFinite(p.lon) && Math.abs(p.lat) <= 90 && Math.abs(p.lon) <= 180;
  const n = v => v === '' || v == null || !Number.isFinite(+v) ? null : +v;
  if (/\.(geojson|json)$/i.test(nombre)) return (JSON.parse(texto).features || []).filter(f => f.geometry?.type === 'Point').map((f, i) => ({ nombre: f.properties?.nombre || f.properties?.name || `P${i + 1}`, lat: +f.geometry.coordinates[1], lon: +f.geometry.coordinates[0], elevacion: n(f.properties?.elevacion ?? f.geometry.coordinates[2]), notas: f.properties?.notas || '' })).filter(ok);
  if (/\.(gpx|kml)$/i.test(nombre)) {
    const x = new DOMParser().parseFromString(texto, 'text/xml');
    const t = (e, k) => e.getElementsByTagName(k)[0]?.textContent.trim() || '';
    if (/gpx$/i.test(nombre)) return [...x.getElementsByTagName('wpt')].map((w, i) => ({ nombre: t(w, 'name') || `P${i + 1}`, lat: +w.getAttribute('lat'), lon: +w.getAttribute('lon'), elevacion: n(t(w, 'ele')), notas: t(w, 'desc') })).filter(ok);
    return [...x.getElementsByTagName('Placemark')].filter(m => m.getElementsByTagName('Point').length).map((m, i) => { const [lo, la, al] = t(m.getElementsByTagName('Point')[0], 'coordinates').split(',').map(Number); return { nombre: t(m, 'name') || `P${i + 1}`, lat: la, lon: lo, elevacion: al || null, notas: t(m, 'description') }; }).filter(ok);
  }
  const filas = texto.replace(/^﻿/, '').split(/\r?\n/).filter(l => l.trim());
  const sep = (filas[0].split(';').length > filas[0].split(',').length) ? ';' : ',';
  const cab = filas[0].split(sep).map(s => s.trim().toLowerCase());
  const col = (...a) => cab.findIndex(c => a.includes(c));
  const [ila, ilo, ino, iel, inot] = [col('lat', 'latitud', 'latitude', 'y'), col('lon', 'lng', 'long', 'longitud', 'longitude', 'x'), col('nombre', 'name', 'id', 'punto', 'muestra'), col('elevacion', 'elevacion_m', 'elev', 'ele', 'altitud', 'z'), col('notas', 'nota', 'descripcion', 'tipo')];
  if (ila < 0 || ilo < 0) throw new Error(i18n('El CSV necesita columnas lat y lon.'));
  return filas.slice(1).map((l, i) => { const v = l.split(sep); return { nombre: v[ino] || `P${i + 1}`, lat: parseFloat(v[ila]), lon: parseFloat(v[ilo]), elevacion: iel < 0 ? null : n(v[iel]), notas: inot < 0 ? '' : v[inot] || '' }; }).filter(ok);
}
async function importar(archivo) {
  if (!archivo) return;
  try {
    const nuevos = leerPuntos(await archivo.text(), archivo.name);
    if (!nuevos.length) throw new Error(i18n('El archivo no tiene puntos con coordenadas.'));
    E.campo.push(...nuevos); guardarCampo(); vistaCampo(); avisar(i18n('{0} puntos importados.', nuevos.length));
    irA(nuevos[0].lat, nuevos[0].lon, nuevos[0].nombre);
  } catch (e) { avisar(e.message); }
}
async function exportarCampo() {
  if (!E.campo.length) { avisar(i18n('No hay puntos que exportar.')); return; }
  const v = await dialogo(i18n('Exportar puntos'), `<p>${i18n('GeoJSON para QGIS, KML para Google Earth, CSV para hoja de cálculo.')}</p>`, [['CSV', 'csv'], ['KML', 'kml'], ['GeoJSON', 'geojson', 'primario']]);
  const q = s => `"${String(s ?? '').replace(/"/g, '""')}"`;
  if (v === 'csv') await guardarArchivo(`campo_${hoy()}.csv`, 'nombre,lat,lon,elevacion,notas,fecha\n' + E.campo.map(p => [q(p.nombre), p.lat, p.lon, p.elevacion ?? '', q(p.notas), p.fecha || ''].join(',')).join('\n'), 'text/csv');
  if (v === 'geojson') await guardarArchivo(`campo_${hoy()}.geojson`, JSON.stringify({ type: 'FeatureCollection', features: E.campo.map(({ foto, lat, lon, ...p }) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: p })) }, null, 1), 'application/geo+json');
  if (v === 'kml') await guardarArchivo(`campo_${hoy()}.kml`, `<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>${i18n('GeoMapLab campo')}</name>${E.campo.map(p => `<Placemark><name>${esc(p.nombre)}</name><description>${esc(p.notas)}</description><Point><coordinates>${p.lon},${p.lat},${p.elevacion ?? 0}</coordinates></Point></Placemark>`).join('')}</Document></kml>`, 'application/vnd.google-earth.kml+xml');
}
async function comparar() {
  const con = E.campo.filter(p => p.elevacion != null);
  if (!con.length) { avisar(i18n('Ningún punto tiene elevación.')); return; }
  await ocupado(i18n('Comparando con Copernicus'), async estado => {
    const difs = [], filas = [];
    for (const [i, p] of con.slice(0, 60).entries()) {
      estado(i18n('Comparando {0} de {1}', i + 1, Math.min(con.length, 60)));
      const dem = await demDe(region(p.lat, p.lon, .4), 32), [f, c] = aCelda(dem.r, dem.w, dem.h, p.lat, p.lon);
      const z = dem.z[f * dem.w + c], d = p.elevacion - z;
      if (Number.isFinite(d)) { difs.push(d); filas.push(`<li><div>${esc(p.nombre)}<small>${i18n('campo {0} m, modelo {1} m', Math.round(p.elevacion), Math.round(z))}</small></div><span class="mono">${d > 0 ? '+' : ''}${d.toFixed(1)} m</span></li>`); }
    }
    const sesgo = difs.reduce((s, v) => s + v, 0) / difs.length, rmse = Math.sqrt(difs.reduce((s, v) => s + v * v, 0) / difs.length);
    $('#c-res').innerHTML = `<h3>${i18n('Campo menos modelo')}</h3><p>${i18n('Sesgo {0} m, error cuadrático medio {1} m en {2} puntos.', sesgo.toFixed(1), rmse.toFixed(1), difs.length)}</p><p class="nota">${i18n('Un GPS de mano mide alturas con errores de 10 m o más y puede usar otra referencia vertical.')}</p><ul class="lista">${filas.join('')}</ul>`;
  });
}

/* ============================================================ satélites */
function vistaCielo() {
  $('#view-cielo').innerHTML = `<h2>${i18n('Fotos del lugar')}</h2><p class="tenue">${i18n('Todas las fotos de satélite que hay sobre el punto marcado, de la más nueva a la más vieja. Sirve para ver si un camino, una construcción o un arroyo siguen ahí.')}</p>
    <label class="campo">${i18n('Zona alrededor del punto')}<select id="f-lado">${[.5, 1, 2, 3].map(k => `<option value="${k}" ${k === FOTO.lado ? 'selected' : ''}>${k * 1000 >= 1000 ? k + ' km' : k * 1000 + ' m'}</option>`).join('')}</select></label>
    <div class="fila"><button class="btn primario" id="f-buscar">${i18n('Buscar fotos de este punto')}</button></div>
    <div id="f-lista"></div><div id="f-ver"></div>
    <h2 class="sep">${i18n('Próximas fotos desde el espacio')}</h2><p class="tenue">${i18n('Satélites públicos sobre el punto marcado.')}</p>
    <label class="campo">${i18n('Ventana')}<select id="sel-dias"><option value="7">${i18n('7 días')}</option><option value="15" selected>${i18n('15 días')}</option><option value="30">${i18n('30 días')}</option></select></label>
    <div class="fila"><button class="btn primario" id="b-tomas">${i18n('Calcular próximas tomas')}</button></div><div id="tomas"></div>
    <p class="nota">${i18n('Es una predicción por ciclo orbital; la misión puede omitir una toma. MODIS y VIIRS (250 a 375 m) pasan a diario. Los satélites comerciales toman imágenes por encargo y no publican agenda.')}</p>`;
  $('#f-lado').onchange = ev => { FOTO.lado = +ev.target.value; };
  $('#f-buscar').onclick = buscarFotos;
  pintarFotos();
  $('#b-tomas').onclick = () => ocupado(i18n('Consultando órbitas recientes'), async () => {
    const { lista: l, avisos } = await proximasTomas(E.punto.lat, E.punto.lon, +$('#sel-dias').value);
    $('#tomas').innerHTML = `${avisos.map(a => `<p class="nota">${esc(a)}</p>`).join('')}<ul class="lista">${l.map(t => `<li><div><b>${t.fecha.toLocaleString(LOC, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</b><small>${esc(t.satelite)}. ${t.tipo}, ${t.res}${t.nubes != null ? i18n('. Nubes previstas {0} %', t.nubes) : ''}</small></div><span class="conf ${t.confianza}">${t.confianza}</span></li>`).join('') || `<li class="tenue">${i18n('Sin tomas previstas.')}</li>`}</ul>`;
  });
}

/* ------------------------------------------------------------ fotos del lugar */
const FOTO = { clave: '', lista: [], marcadas: [], lado: 1, avisos: [] };
async function buscarFotos() {
  const { lat, lon } = E.punto, clave = claveEsri();
  await ocupado(i18n('Buscando fotos de este punto'), async estado => {
    const r = region(lat, lon, FOTO.lado), avisos = [];
    estado(i18n('Revisando el archivo de imágenes de alta resolución de Esri'));
    const [esri_, s2] = await Promise.all([
      historialEsri(lat, lon).catch(e => { avisos.push(`${i18n('No pude consultar el archivo de Esri:')} ` + e.message); return []; }),
      escenasS2(r).catch(e => { avisos.push(`${i18n('No pude consultar Sentinel-2:')} ` + e.message); return []; }),
    ]);
    if (!esri_.length && !s2.length) throw new Error(avisos.join(' ') || i18n('No encontré fotos de este punto.'));
    // de Sentinel-2 bastan las pasadas recientes; las despejadas cuentan más
    const s2Lista = s2.filter((e, i) => i < 3 || e.nubes < 20).slice(0, 8);
    FOTO.clave = clave; FOTO.lista = [...esri_, ...s2Lista].sort((a, b) => (b.fecha || b.version).localeCompare(a.fecha || a.version));
    FOTO.marcadas = []; FOTO.avisos = avisos;
  }, { cancelable: true });
  pintarFotos();
}
function pintarFotos() {
  const d = $('#f-lista');
  if (!d) return;
  if (FOTO.clave !== claveEsri() || !FOTO.lista.length) { d.innerHTML = ''; $('#f-ver').innerHTML = ''; return; }
  const alta = FOTO.lista.find(e => e.fuente === 'esri' && e.fecha), s2 = FOTO.lista.find(e => e.fuente === 's2' && e.nubes < 20) || FOTO.lista.find(e => e.fuente === 's2');
  const linea = e => {
    const i = FOTO.lista.indexOf(e), n = FOTO.marcadas.indexOf(i);
    const detalle = e.fuente === 'esri'
      ? i18n('Alta resolución · {0}{1}{2}', [e.proveedor, e.sensor].filter(Boolean).join(' '), e.res ? ` ${i18n('· {0} por píxel', resTexto(e.res))}` : '', e.fecha ? '' : ` ${i18n('· versión {0}', e.version)}`)
      : i18n('Sentinel-2 · 10 m por píxel · nubes en la escena {0} %', Math.round(e.nubes));
    return `<li class="foto ${n >= 0 ? 'marcada' : ''}" data-f="${i}"><div><b>${e.fecha ? fechaLarga(e.fecha) : i18n('Fecha no publicada')}</b><small>${esc(haceCuanto(e.fecha))}${e.fecha ? ' · ' : ''}${esc(detalle)}</small></div><span class="marca">${n >= 0 ? n + 1 : ''}</span></li>`;
  };
  d.innerHTML = `${FOTO.avisos.map(a => `<p class="nota">${esc(a)}</p>`).join('')}
    <p>${alta ? `${i18n('La foto de alta resolución más reciente es del')} <b>${fechaLarga(alta.fecha)}</b> (${haceCuanto(alta.fecha)}).` : i18n('Esri no publica la fecha de sus fotos aquí.')}
    ${s2 ? ` ${i18n('La más reciente de Sentinel-2 es del')} <b>${fechaLarga(s2.fecha)}</b> (${haceCuanto(s2.fecha)}).` : ''}</p>
    <p class="nota">${i18n('Elige una foto para verla, o dos para compararlas. Sentinel-2 es casi actual pero de 10 m: una terracería se ve como una línea clara si contrasta con el monte; para ver detalle usa las de alta resolución.')}</p>
    <ul class="lista fotos">${FOTO.lista.map(linea).join('')}</ul>
    <div class="fila"><button class="btn primario grande" id="f-ver-btn" ${FOTO.marcadas.length ? '' : 'disabled'}>${FOTO.marcadas.length === 2 ? i18n('Comparar las dos fotos') : FOTO.marcadas.length ? i18n('Ver la foto') : i18n('Elige una o dos fotos')}</button></div>`;
  $$('[data-f]', d).forEach(li => {
    li.onclick = () => {
      const i = +li.dataset.f, n = FOTO.marcadas.indexOf(i);
      if (n >= 0) FOTO.marcadas.splice(n, 1); else { FOTO.marcadas.push(i); if (FOTO.marcadas.length > 2) FOTO.marcadas.shift(); }
      pintarFotos();
    };
  });
  $('#f-ver-btn').onclick = verFotos;
}
async function hacerFoto(e, r, estado) {
  const { lat, lon } = E.punto;
  const esEsri = e.fuente === 'esri';
  const f = esEsri ? await fotoEsri(e, r, estado) : await fotoS2(e, r, estado);
  const cuando = e.fecha ? `${fechaLarga(e.fecha)} (${haceCuanto(e.fecha)})` : i18n('versión del {0}', e.version);
  const texto = esEsri
    ? i18n('Toma del {0}{1}. {2} por píxel{3}{4}. Archivo Esri Wayback, versión del {5}. Imagen © Esri y sus proveedores.', cuando, e.proveedor ? `, ${e.proveedor}${e.sensor ? ' ' + e.sensor : ''}` : '', resTexto(f.mpp), e.res ? i18n('; la toma original es de {0}', resTexto(e.res)) : '', f.nota ? `, ${f.nota}` : '', e.version)
    : i18n('Pasada del {0}, {1}. Color natural (bandas B04, B03, B02). Detalle real de 10 m, mostrado a {2} interpolado.{3} Datos Copernicus Sentinel-2.', cuando, e.plataforma, resTexto(f.canvas.width ? r.ancho_km * 1000 / f.canvas.width : 2.5), f.nubesZona != null ? ` ${i18n('Nubes o sombras en la zona: {0} %.', f.nubesZona)}` : '');
  return {
    titulo: `${esEsri ? i18n('Foto de alta resolución') : i18n('Foto Sentinel-2')} · ${e.fecha || e.version}`, canvas: marcarPunto(lamina(f.canvas, r)), sinMarco: f.canvas, leyenda: [], texto,
    fuentes: [esEsri ? 'esri' : 'sentinel'], clave: esEsri ? 'foto_esri' : 'foto_s2', centro: { lat, lon }, ladoKm: FOTO.lado,
    resolucion: r.ancho_km * 1000 / f.canvas.width, fechaToma: e.fecha || '', fechaGen: hoy(), r, foto: true,
  };
}
async function verFotos() {
  const elegidas = FOTO.marcadas.map(i => FOTO.lista[i]).sort((a, b) => (b.fecha || b.version).localeCompare(a.fecha || a.version));
  if (!elegidas.length) return;
  const { lat, lon } = E.punto, r = region(lat, lon, FOTO.lado), hechas = [];
  await ocupado(elegidas.length > 1 ? i18n('Descargando las dos fotos') : i18n('Descargando la foto'), async estado => {
    Orbita.iniciar({ lat, lon, lado: FOTO.lado });
    for (const [n, e] of elegidas.entries()) {
      Descarga.reiniciar();
      Orbita.mision(e.fuente === 'esri' ? 'mosaico' : 'foto_s2', i18n('Foto del lugar'), r);
      hechas.push(await hacerFoto(e, r, t => estado(elegidas.length > 1 ? i18n('{0} de 2. {1}', n + 1, t) : t)));
    }
  }, { cancelable: true });
  if (hechas.length !== elegidas.length) return;
  guardarLaminas(hechas);
  const d = $('#f-ver');
  d.innerHTML = '';
  if (hechas.length === 2) d.append(comparador(hechas[0], hechas[1]));
  hechas.forEach(l => d.append(figuraLamina(l, false)));
  d.firstElementChild.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
/* Marca el punto consultado (el centro de la zona) sin tapar lo que hay justo encima. */
function marcarPunto(c) {
  const x = c.getContext('2d'), cx = c.width / 2, cy = c.height / 2, u = Math.max(c.width, c.height) / 100;
  for (const [tinta, ancho] of [['rgba(0,0,0,.55)', u * .55], ['#ff5a3c', u * .28]]) {
    x.strokeStyle = tinta; x.lineWidth = ancho; x.beginPath(); x.arc(cx, cy, u * 2.2, 0, 2 * Math.PI);
    for (const [a, b] of [[0, -1], [0, 1], [-1, 0], [1, 0]]) { x.moveTo(cx + a * u * 3, cy + b * u * 3); x.lineTo(cx + a * u * 5, cy + b * u * 5); }
    x.stroke();
  }
  return c;
}
const copiaMarcada = c => { const d = document.createElement('canvas'); d.width = c.width; d.height = c.height; d.getContext('2d').drawImage(c, 0, 0); return marcarPunto(d); };
/* Dos fotos de la misma zona encimadas: se desliza para ver una u otra. */
function comparador(nueva, vieja) {
  const W = limitar(Math.max(nueva.sinMarco.width, vieja.sinMarco.width), 1200, 2400), H = Math.round(W * nueva.r.alto_km / nueva.r.ancho_km);
  const lienzo = l => { const c = document.createElement('canvas'); c.width = W; c.height = H; c.getContext('2d').drawImage(l.sinMarco, 0, 0, W, H); return marcarPunto(c); };
  const f = document.createElement('figure'); f.className = 'lamina';
  const caja = document.createElement('div'); caja.className = 'comparar';
  const a = lienzo(vieja), b = lienzo(nueva); b.className = 'arriba';
  const raya = document.createElement('i');
  caja.append(a, b, raya);
  caja.insertAdjacentHTML('beforeend', `<span class="et izq">${esc(nueva.fechaToma || 'nueva')}</span><span class="et der">${esc(vieja.fechaToma || 'vieja')}</span>`);
  const poner = v => { b.style.clipPath = `inset(0 ${100 - v}% 0 0)`; raya.style.left = v + '%'; };
  const corte = document.createElement('input'); corte.type = 'range'; corte.min = 0; corte.max = 100; corte.value = 50; corte.setAttribute('aria-label', i18n('Deslizar entre las dos fotos'));
  corte.oninput = () => poner(+corte.value);
  const arrastrar = ev => { const q = caja.getBoundingClientRect(); corte.value = Math.round(limitar((ev.clientX - q.left) / q.width, 0, 1) * 100); poner(+corte.value); };
  caja.addEventListener('pointerdown', ev => { if (caja.closest('#visor')) return; caja.setPointerCapture(ev.pointerId); arrastrar(ev); });
  caja.addEventListener('pointermove', ev => { if (caja.hasPointerCapture(ev.pointerId)) arrastrar(ev); });
  poner(50);
  f.append(caja, corte);
  f.insertAdjacentHTML('beforeend', `<figcaption><b>${i18n('Comparación')}</b>${i18n('Izquierda: {0}. Derecha: {1}. Desliza sobre la imagen o con la barra.', esc(nueva.fechaToma || nueva.titulo), esc(vieja.fechaToma || vieja.titulo))}</figcaption><div class="fila"><button class="btn" data-g="ver">${i18n('Ampliar comparación')}</button></div>`);
  $('[data-g]', f).onclick = () => { const c2 = comparador(nueva, vieja); visor($('.comparar', c2), i18n('Comparación'), W, $('input', c2)); };
  return f;
}
/* Visor a pantalla completa con zoom: la imagen a su tamaño real y se recorre con el dedo. */
function visor(el, titulo, ancho = el.width, control = null) {
  const v = $('#visor');
  $('.v-titulo', v).textContent = titulo;
  const cont = $('.v-cont', v), pie = $('.v-pie', v);
  cont.innerHTML = ''; cont.append(el);
  pie.innerHTML = ''; pie.hidden = !control; if (control) pie.append(control);
  el.style.width = ''; el.style.maxWidth = 'none';
  const ajuste = () => Math.min(1, cont.clientWidth / ancho);
  let z = 0;
  const zoom = nz => {
    const cx = (cont.scrollLeft + cont.clientWidth / 2) / (cont.scrollWidth || 1), cy = (cont.scrollTop + cont.clientHeight / 2) / (cont.scrollHeight || 1);
    z = limitar(nz, ajuste(), 4); el.style.width = Math.round(ancho * z) + 'px';
    cont.scrollLeft = cx * cont.scrollWidth - cont.clientWidth / 2; cont.scrollTop = cy * cont.scrollHeight - cont.clientHeight / 2;
    $('.v-zoom', v).textContent = Math.round(z * 100) + ' %';
  };
  v.hidden = false;
  zoom(ajuste());
  $('[data-v="mas"]', v).onclick = () => zoom(z * 1.6);
  $('[data-v="menos"]', v).onclick = () => zoom(z / 1.6);
  $('[data-v="real"]', v).onclick = () => zoom(1);
  $('[data-v="cerrar"]', v).onclick = cerrarVisor;
}
const cerrarVisor = () => { const v = $('#visor'); if (v.hidden) return false; v.hidden = true; $('.v-cont', v).innerHTML = ''; $('.v-pie', v).innerHTML = ''; return true; };

/* ============================================================ informe */
function vistaInforme() {
  const d = guardado.leer('informe', { titulo: i18n('Informe técnico de sitio'), cliente: '', autor: '', obs: '' });
  $('#view-informe').innerHTML = `<h2>${i18n('Informe del punto')}</h2><p class="tenue">${i18n('Del punto marcado, con tus láminas ({0}) y puntos de campo cercanos.', E.laminas.length)}</p>
    <label class="campo">${i18n('Título')}<input id="i-titulo" value="${esc(d.titulo)}"></label>
    <label class="campo">${i18n('Preparado para')}<input id="i-cliente" value="${esc(d.cliente)}"></label>
    <label class="campo">${i18n('Elaboró')}<input id="i-autor" value="${esc(d.autor)}"></label>
    <label class="campo">${i18n('Observaciones')}<textarea id="i-obs" rows="4">${esc(d.obs)}</textarea></label>
    <div class="fila"><button class="btn primario" id="i-pdf">${i18n('Crear PDF')}</button></div>
    <p class="nota">${i18n('En la siguiente pantalla elige "Guardar como PDF".')}</p>
    <div class="fila"><button class="btn" id="i-val">${i18n('Validar cálculos')}</button><button class="btn" id="i-web">Integrity Research Program</button></div><div id="i-res"></div>`;
  const leer = () => ({ titulo: $('#i-titulo').value, cliente: $('#i-cliente').value, autor: $('#i-autor').value, obs: $('#i-obs').value });
  $$('#view-informe input, #view-informe textarea').forEach(x => { x.oninput = () => guardado.poner('informe', leer()); });
  $('#i-pdf').onclick = () => informe(leer());
  $('#i-web').onclick = () => nativo ? nativo.abrirWeb(WEB) : window.open(WEB, '_blank');
  $('#i-val').onclick = () => { const c = validar(); $('#i-res').innerHTML = `<h3>${i18n('{0} de {1} pruebas pasan', c.filter(x => x.pasa).length, c.length)}</h3><ul class="lista">${c.map(x => `<li><div>${x.prueba}<small>${i18n('obtenido {0}, esperado {1}', x.obtenido, x.esperado)}</small></div><span class="conf ${x.pasa ? i18n('alta') : i18n('baja')}">${x.pasa ? i18n('pasa') : i18n('falla')}</span></li>`).join('')}</ul>`; };
}
const tabla = (cab, filas) => `<table class="datos-r"><thead><tr>${cab.map(c => `<th>${c}</th>`).join('')}</tr></thead><tbody>${filas.map(f => `<tr>${f.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

async function informe(datos) {
  await ocupado(i18n('Armando el informe'), async () => {
    const f = E.ficha, { lat, lon } = E.punto, nombre = E.punto.nombre || i18n('Punto marcado');
    const fecha = new Date().toLocaleDateString(LOC, { day: 'numeric', month: 'long', year: 'numeric' });
    const marca = `<svg viewBox="0 0 154.8 580.9"><path d="${LOGO}"/></svg>`;
    let fondo = '';
    try {
      const dem = await demDe(region(lat, lon, 7, 9.9), 300), [min, max] = extremos(dem.z);
      const c = document.createElement('canvas'); c.width = dem.w * 4; c.height = dem.h * 4;
      const x = c.getContext('2d');
      curvasNivel(x, dem, 4, Math.max(5, (max - min) / 34));
      x.globalCompositeOperation = 'source-in'; x.fillStyle = '#3a7455'; x.fillRect(0, 0, c.width, c.height);
      x.globalCompositeOperation = 'destination-over'; x.fillStyle = '#0f1210'; x.fillRect(0, 0, c.width, c.height);
      x.globalCompositeOperation = 'source-over'; x.strokeStyle = '#8fcfa8'; x.lineWidth = 3;
      x.beginPath(); x.arc(c.width / 2, c.height / 2, 14, 0, 7); x.stroke(); x.fillStyle = '#8fcfa8'; x.beginPath(); x.arc(c.width / 2, c.height / 2, 5, 0, 7); x.fill();
      fondo = `<img class="fondo" src="${c.toDataURL('image/jpeg', .9)}" alt="">`;
    } catch (e) { console.warn(e); }

    const s = [];
    if (datos.obs.trim()) s.push(`<h2>${i18n('Observaciones')}</h2><p>${esc(datos.obs)}</p>`);
    if (E.laminas.length) s.push(`<h2>${i18n('Mapas')}</h2>` + E.laminas.map(l => `<figure><h3>${esc(l.titulo)}</h3><img src="${l.canvas.toDataURL('image/jpeg', .88)}" alt=""><figcaption>${i18n('{0} Fuente: {1}. {2}Generado: {3}.', esc(l.texto), l.fuentes.map(k => FUENTES[k][0]).join(', '), l.fechaToma ? `${i18n('Fecha de toma: {0}.', l.fechaToma)} ` : '', l.fechaGen)}</figcaption></figure>`).join(''));
    s.push(`<h2>${i18n('Datos del sitio')}</h2>`);
    if (f.clima) s.push(`<h3>${i18n('Clima')}</h3>` + tabla([i18n('Dato'), i18n('Valor')], [[i18n('Ahora'), f.clima.ahora], [i18n('Temperatura media {0}', f.clima.anio), f.clima.media + ' °C'], [i18n('Extremas'), i18n('{0} a {1}', f.clima.minima, f.clima.maxima) + ' °C'], [i18n('Lluvia del año'), f.clima.lluvia + ' mm']]));
    if (f.geologia?.length) s.push(`<h3>${i18n('Geología')}</h3>` + tabla([i18n('Litología'), i18n('Unidad'), i18n('Edad')], f.geologia.map(g => [g.litologia, g.nombre, g.edad])));
    if (f.suelo) s.push(`<h3>${i18n('Suelo, 0 a 5 cm')}</h3>` + tabla([i18n('Propiedad'), i18n('Valor'), i18n('Intervalo 5–95 %')], [[i18n('Grupo WRB'), f.suelo.grupo, ''], ...f.suelo.valores.map(v => [v.nombre, v.valor == null ? i18n('sin dato') : v.valor + v.unidad, v.bajo == null ? '' : i18n('{0} a {1}', v.bajo, v.alto)])]));
    if (f.volcanes?.length) s.push(`<h3>${i18n('Volcanes')}</h3>` + tabla([i18n('Nombre'), i18n('Tipo'), i18n('Última erupción'), 'km'], f.volcanes.slice(0, 8).map(v => [v.nombre, v.tipo, v.erupcion ?? '', v.km])));
    if (f.sismos?.length) s.push(`<h3>${i18n('Sismos de magnitud 4 o más ({0} a 100 km desde 1970)', f.sismos.length)}</h3>` + tabla(['M', i18n('Lugar'), i18n('Fecha'), 'km'], f.sismos.slice(0, 10).map(q => [q.magnitud, q.nombre, q.fecha, q.km])));
    if (f.minas?.length) s.push(`<h3>${i18n('Minas y yacimientos')}</h3>` + tabla([i18n('Nombre'), i18n('Estado'), i18n('Elementos'), 'km'], f.minas.slice(0, 10).map(m => [m.nombre, m.estado, m.elementos, m.km])));
    const conf = fichasConfianza(f);
    if (conf.length) s.push(`<h2>${i18n('Cuánto confiar en cada dato')}</h2>` + tabla([i18n('Dato'), i18n('Valor'), i18n('Margen'), i18n('Confianza'), i18n('En qué se basa')], conf));
    const cerca = E.campo.filter(p => distanciaKm([lat, lon], [p.lat, p.lon]) < 50);
    if (cerca.length) s.push(`<h2>${i18n('Datos de campo')}</h2>` + tabla([i18n('Punto'), i18n('Latitud, longitud'), i18n('Elevación'), i18n('Notas')], cerca.map(p => [p.nombre, `${p.lat.toFixed(6)}, ${p.lon.toFixed(6)}`, p.elevacion == null ? '' : p.elevacion + ' m', p.notas])) + cerca.filter(p => p.foto).slice(0, 6).map(p => `<figure><img src="${p.foto}" style="max-height:80mm" alt=""><figcaption>${esc(p.nombre)}</figcaption></figure>`).join(''));
    const casos = validar();
    s.push(`<h2>${i18n('Validación')}</h2><p>${i18n('{0} de {1} pruebas de pendiente, orientación y drenaje contra superficies conocidas quedaron dentro de tolerancia.', casos.filter(c => c.pasa).length, casos.length)}</p>`);
    const usadas = new Set(['cop30', 'esri', ...(f.geologia ? ['macrostrat'] : []), ...(f.suelo ? ['soilgrids'] : []), ...(f.clima ? ['power', 'metno'] : []), ...(f.sismos ? ['comcat'] : []), ...(f.volcanes ? ['gvp'] : []), ...(f.minas ? ['mrds'] : []), ...E.laminas.flatMap(l => l.fuentes), ...(cerca.length ? ['campo'] : [])]);
    s.push(`<h2>${i18n('Trazabilidad')}</h2>` + tabla([i18n('Fuente'), i18n('Licencia o condición')], [...usadas].map(k => FUENTES[k])) + `<p style="font-size:8pt">${i18n('Consultado el {0} con GeoMapLab {1}.', fecha, VERSION)}</p>`);
    s.push(`<h2>${i18n('Alcance y limitaciones')}</h2><p>${i18n('Este informe reúne datos públicos obtenidos a distancia. No sustituye el levantamiento en sitio, el muestreo ni el criterio de un profesional responsable.')}</p>`);

    const cabeza = `<div class="cabeza"><span>INTEGRITY <em>RESEARCH PROGRAM</em></span><span style="letter-spacing:0;font:400 8pt Texto">${esc(nombre)}</span></div>`;
    const pie = `<div class="pie"><img src="qr.png" alt="${i18n('Código QR del sitio web')}"><span>${i18n('Escanea para conocer Integrity Research Program')}<br>${WEB}<br>${fecha}</span></div>`;
    $('#report').innerHTML = `
      <section class="portada">${fondo}<div class="marca">${marca}<div><b>INTEGRITY</b><span>RESEARCH PROGRAM</span></div></div>
        <div class="titulo"><h1>${esc(datos.titulo)}</h1><p style="font-size:15pt">${esc(nombre)}</p><p class="mono" style="color:#8fcfa8;font-size:11pt">${lat.toFixed(6)}, ${lon.toFixed(6)}</p>
        <p>${datos.cliente ? `${i18n('Preparado para:')} ` + esc(datos.cliente) + '<br>' : ''}${datos.autor ? `${i18n('Elaboró:')} ` + esc(datos.autor) + '<br>' : ''}${fecha}</p></div>
        <img class="qr" src="qr.png" alt=""></section>
      <div class="hoja"><table class="marco"><thead><tr><td>${cabeza}</td></tr></thead><tbody><tr><td>${s.join('')}</td></tr></tbody><tfoot><tr><td>${pie}</td></tr></tfoot></table></div>`;
    await Promise.all($$('#report img').map(i => i.decode().catch(() => null)));
    await document.fonts.ready;
    if (nativo) nativo.imprimir(`${slug(nombre)}_informe_${hoy()}`); else window.print();
  });
}

