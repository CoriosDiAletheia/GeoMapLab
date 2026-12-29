'use strict';
/* Paneles de trabajo: áreas, mapas, infraestructura, capas, resultados y ajustes. */
let EST = { catalogo: [], infra: { lista: false, categorias: [] }, paletas: {} };
const NUM = (v, d = 0) => (+v).toLocaleString(LOC, { maximumFractionDigits: d });
const urlRes = (...p) => '/resultados/' + p.join('/').split('/').map(encodeURIComponent).join('/');
const conAviso = async fn => { try { return await fn(); } catch (e) { console.error(e); avisar(e.message); return null; } };
const areaActual = () => E.areas.find(a => a.id === E.area) || null;
const campoNum = (id, texto, valor, extra = '') => `<label class="campo">${texto}<input type="number" id="${id}" value="${valor ?? ''}" step="any" ${extra}></label>`;
const valor = id => { const v = $('#' + id)?.value.trim(); return v === '' || v == null ? null : +v; };

/* ============================================================ áreas */
const NOMBRE_TIPO = { poligono: i18n('Polígono'), rectangulo: i18n('Rectángulo'), circulo: i18n('Círculo'), corredor: i18n('Franja'), envolvente: i18n('Envolvente de puntos'), perimetro: i18n('Perímetro'), geojson: i18n('Importada') };
let rotulos = [];
async function cargarAreas() {
  E.areas = await api('areas');
  if (!areaActual()) E.area = E.areas.at(-1)?.id || null;
  pintarAreas();
}
async function pintarAreas() {
  await listoMapa;
  map.getSource('areas').setData({ type: 'FeatureCollection', features: E.areas.map(a => ({ type: 'Feature', geometry: a.geometria, properties: { color: a.color, sel: a.id === E.area } })) });
  rotulos.forEach(m => m.remove());
  rotulos = E.areas.map(a => new maplibregl.Marker({ element: Object.assign(document.createElement('div'), { className: 'rotulo-area', textContent: a.nombre }), anchor: 'bottom' }).setLngLat([a.medidas.centro[1], a.medidas.caja[3]]).addTo(map));
}
function elegirArea(id, encuadre = true) {
  E.area = id; guardado.poner('area', id); pintarAreas();
  if (encuadre && areaActual()) encuadrar(areaActual().medidas.caja);
  PANELES[panelIzq]?.();
}
function vistaAreas() {
  const d = $('#p-areas');
  d.innerHTML = `<h2>${i18n('Áreas')}</h2><p class="guia">${i18n('Delimita una zona, ponle nombre y úsala para generar mapas y reportes.')}</p>
    <div class="figuras">${[['poligono', i18n('Polígono'), 'M4 8 13 3l7 7-4 10H7z'], ['rectangulo', i18n('Rectángulo'), 'M4 6h16v12H4z'], ['circulo', i18n('Círculo'), 'M12 4a8 8 0 1 0 .01 0z'], ['corredor', i18n('Franja'), 'M3 17 9 8l6 5 6-8'], ['coords', i18n('Coordenadas'), 'M4 6h16M4 12h16M4 18h10'], ['importar', i18n('Importar'), 'M12 4v11M7 10l5 5 5-5M4 20h16']]
      .map(([k, n, p]) => `<button data-fig="${k}" aria-pressed="false"><svg class="ic" viewBox="0 0 24 24"><path d="${p}"/></svg>${n}</button>`).join('')}</div>
    <input type="file" id="a-archivo" accept=".geojson,.json,.kml,.gpx,.csv,.txt" hidden>
    ${E.areas.length ? E.areas.slice().reverse().map(a => `<div class="fila-area ${a.id === E.area ? 'elegida' : ''}" data-a="${a.id}"><header><i style="background:${esc(a.color)}"></i><button data-x="ir">${esc(a.nombre)}</button></header>
      <p>${i18n('{0}, {1}, perímetro de {2}', NOMBRE_TIPO[a.tipo], textoA(a.medidas.area_m2), textoM(a.medidas.perimetro_m))}</p>
      <div class="acciones"><button class="enlace" data-x="mapas">${i18n('Mapas')}</button><button class="enlace" data-x="reporte">${i18n('Reporte')}</button><button class="enlace" data-x="perimetro">${i18n('Perímetro')}</button><button class="enlace" data-x="editar">${i18n('Editar')}</button><button class="enlace" data-x="borrar">${i18n('Borrar')}</button></div></div>`).join('')
      : `<p class="tenue" style="margin-top:16px">${i18n('Todavía no hay áreas. Elige una figura y dibújala en el mapa.')}</p>`}`;
  $$('[data-fig]', d).forEach(b => { b.onclick = () => ({ coords: areaPorCoordenadas, importar: () => $('#a-archivo').click() }[b.dataset.fig] || (() => empezarDibujo(b.dataset.fig)))(); });
  $('#a-archivo').onchange = ev => conAviso(async () => {
    const f = ev.target.files[0]; if (!f) return;
    const n = await api('areas/importar', { nombre: f.name, texto: await f.text() });
    await cargarAreas(); elegirArea(n[0].id); avisar(n.length > 1 ? i18n('{0} áreas importadas.', n.length) : i18n('Área importada.'));
  });
  $$('[data-a]', d).forEach(f => {
    const a = E.areas.find(q => q.id === f.dataset.a);
    $$('[data-x]', f).forEach(b => { b.onclick = () => ({
      ir: () => elegirArea(a.id), mapas: () => { elegirArea(a.id, false); mostrarIzq('generar'); }, reporte: () => { elegirArea(a.id, false); dialogoReporte(a); }, perimetro: () => dialogoPerimetro(a),
      editar: () => formularioArea({ ...a.parametros, tipo: a.tipo, id: a.id, nombre: a.nombre, color: a.color, notas: a.notas }),
      borrar: async () => { if (await dialogo(i18n('Borrar área'), `<p>${i18n('Se quita')} <b>${esc(a.nombre)}</b> ${i18n('de la lista. Los mapas que ya generaste se quedan en su carpeta.')}</p>`, [[i18n('Conservar'), 'no'], [i18n('Borrar'), 'si', 'primario']]) === 'si') conAviso(async () => { await api('areas/borrar', { id: a.id }); await cargarAreas(); vistaAreas(); }); },
    }[b.dataset.x])(); });
  });
}
/* Nombre y medidas exactas. Los números se pueden corregir a mano antes de guardar. */
async function formularioArea(e) {
  const t = e.tipo, nuevo = !e.id, fijo = ['geojson', 'perimetro'].includes(t) && !nuevo;
  const c = e.centro ? `<label class="campo">${i18n('Centro (latitud, longitud)')}<input id="a-centro" value="${e.centro.map(v => (+v).toFixed(6)).join(', ')}"></label>` : '';
  const medidas = fijo ? '' : { circulo: c + campoNum('a-radio', i18n('Radio en metros'), e.radio_m), rectangulo: c + `<div class="tres">${campoNum('a-ancho', i18n('Ancho en metros'), e.ancho_m)}${campoNum('a-alto', i18n('Alto en metros'), e.alto_m)}${campoNum('a-giro', i18n('Giro en grados'), e.giro || 0)}</div>`, corredor: campoNum('a-ancho', i18n('Ancho total de la franja en metros'), e.ancho_m) }[t] || '';
  const puntos = e.puntos && !fijo ? `<details><summary>${i18n('Vértices ({0})', e.puntos.length)}</summary><div class="dentro"><textarea id="a-puntos" rows="6" class="mono">${e.puntos.map(p => p.map(v => (+v).toFixed(6)).join(', ')).join('\n')}</textarea></div></details>` : '';
  const v = await dialogo(nuevo ? i18n('Nueva área') : i18n('Editar área'), `<label class="campo">${i18n('Nombre')}<input id="a-nombre" value="${esc(e.nombre || '')}" placeholder="${i18n('Área {0}', E.areas.length + 1)}"></label>${medidas}${puntos}
    <label class="campo">${i18n('Notas')}<textarea id="a-notas" rows="2">${esc(e.notas || '')}</textarea></label><label class="chk">${i18n('Color')} <input type="color" id="a-color" value="${esc(e.color || EST.colores[E.areas.length % EST.colores.length])}" style="width:44px;height:26px"></label>`,
    [[i18n('Cancelar'), 'no'], [i18n('Guardar área'), 'si', 'primario']]);
  if (v !== 'si') return;
  const d = { ...e, nombre: $('#a-nombre').value, notas: $('#a-notas').value, color: $('#a-color').value };
  await conAviso(async () => {
    if (fijo) { ['tipo', 'puntos', 'centro'].forEach(k => delete d[k]); } else {
      if (e.centro) { const q = leerCoordenadas($('#a-centro').value); if (!q || q.error) throw new Error(q?.error || i18n('No reconozco las coordenadas del centro.')); d.centro = [q.lat, q.lon]; }
      if (t === 'circulo') d.radio_m = valor('a-radio');
      if (t === 'rectangulo') { d.ancho_m = valor('a-ancho'); d.alto_m = valor('a-alto'); d.giro = valor('a-giro') || 0; }
      if (t === 'corredor') d.ancho_m = valor('a-ancho');
      if (e.puntos) d.puntos = listaPuntos($('#a-puntos').value);
    }
    const a = await api('areas', d);
    await cargarAreas(); mostrarIzq('areas'); elegirArea(a.id);
    if (a.carpeta_renombrada) avisar(i18n('Listo. Su carpeta de resultados también cambió de nombre.'));
  });
}
function listaPuntos(texto) {
  const r = [];
  texto.split(/\n|;(?=\s*-?\d)/).forEach((l, i) => { if (!l.trim()) return; const c = leerCoordenadas(l.trim()); if (!c || c.error) throw new Error(i18n('Renglón {0}: {1}', i + 1, c?.error || i18n('no reconozco las coordenadas'))); r.push([c.lat, c.lon]); });
  return r;
}
async function areaPorCoordenadas() {
  const v = await dialogo(i18n('Área por coordenadas'), `<label class="campo">${i18n('Un punto por renglón: latitud, longitud')}<textarea id="c-puntos" rows="8" class="mono" placeholder="19.450, -103.930&#10;19.450, -103.850&#10;19.400, -103.830"></textarea></label>
    <label class="campo">${i18n('Qué hacer con los puntos')}<select id="c-tipo"><option value="poligono">${i18n('Unirlos en ese orden')}</option><option value="envolvente">${i18n('Encerrarlos en un contorno')}</option><option value="corredor">${i18n('Trazar una franja que pase por ellos')}</option><option value="circulo">${i18n('Un círculo alrededor del primero')}</option><option value="rectangulo">${i18n('Un rectángulo alrededor del primero')}</option></select></label>`, [[i18n('Cancelar'), 'no'], [i18n('Continuar'), 'si', 'primario']]);
  if (v !== 'si') return;
  conAviso(async () => {
    const p = listaPuntos($('#c-puntos').value), tipo = $('#c-tipo').value;
    if (!p.length) throw new Error(i18n('Escribe al menos un punto.'));
    formularioArea(tipo === 'circulo' ? { tipo, centro: p[0], radio_m: 1000 } : tipo === 'rectangulo' ? { tipo, centro: p[0], ancho_m: 2000, alto_m: 2000, giro: 0 } : tipo === 'corredor' ? { tipo, puntos: p, ancho_m: 500 } : { tipo, puntos: p });
  });
}
async function dialogoPerimetro(a) {
  const v = await dialogo(`${i18n('Perímetro de')} ` + a.nombre, `<p class="tenue">${i18n('Crea otra área a cierta distancia del borde.')}</p><div class="dos">${campoNum('p-dist', i18n('Distancia en metros'), 1000)}<label class="campo">${i18n('Forma')}<select id="p-forma"><option value="redondo">${i18n('Sigue el borde, esquinas redondas')}</option><option value="cuadrado">${i18n('Sigue el borde, esquinas vivas')}</option><option value="circulo">${i18n('Círculo que la encierra')}</option><option value="rectangulo">${i18n('Rectángulo que la encierra')}</option></select></label></div>
    <label class="chk"><input type="checkbox" id="p-anillo"> ${i18n('Solo el anillo, sin el área original')}</label>`, [[i18n('Cancelar'), 'no'], [i18n('Crear perímetro'), 'si', 'primario']]);
  if (v !== 'si') return;
  conAviso(async () => {
    const dist = valor('p-dist');
    const n = await api('areas', { tipo: 'perimetro', geometria: a.geometria, distancia_m: dist, forma: $('#p-forma').value, solo_anillo: $('#p-anillo').checked, nombre: i18n('{0}, a {1}', a.nombre, textoM(dist)) });
    await cargarAreas(); elegirArea(n.id);
  });
}

/* ============================================================ mapas */
const G = { sel: new Set(guardado.leer('g-sel', ['mosaico', 'sombra', 'drenaje', 'cobertura'])), res: {}, o: { metodo: 'reciente', nubes: 20, ...guardado.leer('g-op', {}) }, rangos: {}, paletas: {}, filtro: '', turno: 0 };
const selectorArea = id => `<label class="campo">${i18n('Área')}<select id="${id}">${E.areas.map(a => `<option value="${a.id}" ${a.id === E.area ? 'selected' : ''}>${esc(a.nombre)} (${textoA(a.medidas.area_m2)})</option>`).join('')}</select></label>`;
const sinArea = (d, titulo, para) => { d.innerHTML = `<h2>${titulo}</h2><p class="guia">${i18n('Primero delimita un área: es la zona {0}.', para)}</p><button class="btn primario" id="s-area">${i18n('Crear un área')}</button>`; $('#s-area').onclick = () => mostrarIzq('areas'); };
const MESES = [i18n('Ene'), i18n('Feb'), i18n('Mar'), i18n('Abr'), i18n('May'), i18n('Jun'), i18n('Jul'), i18n('Ago'), i18n('Sep'), i18n('Oct'), i18n('Nov'), i18n('Dic')];
/* Relieves de OpenTopography: se ven siempre y se activan cuando el usuario pone su clave. */
const conClave = p => EST.claves.some(c => c.clave === p && c.puesta);
const opcionesOT = elegido => {
  const si = conClave('opentopography');
  return `<optgroup label="${i18n(si ? 'OpenTopography, con tu clave' : 'Pon tu clave en Ajustes para usarlos')}">${EST.relieves.map(([k, n, m]) => `<option value="ot:${k}" ${elegido === 'ot:' + k ? 'selected' : ''} ${si ? '' : 'disabled'}>${esc(i18n('{0}, {1} m', n, m))}</option>`).join('')}</optgroup>`;
};
function vistaGenerar() {
  const d = $('#p-generar');
  if (!E.areas.length) return sinArea(d, i18n('Mapas'), i18n('que se va a dibujar'));
  const o = G.o, grupos = [...new Set(EST.catalogo.map(c => c.grupo))], abierto = $('#g-mas')?.open, arriba = d.scrollTop;
  d.innerHTML = `<h2>${i18n('Mapas')}</h2>${selectorArea('g-area')}
    <input type="search" id="g-filtro" placeholder="${i18n('Filtrar: agua, mineral, bosque…')}" aria-label="${i18n('Filtrar mapas')}" value="${esc(G.filtro)}">
    <div id="g-lista">${grupos.map(g => `<div class="g" data-g="${esc(g)}"><div class="grupo"><h3>${esc(g)}</h3><button class="enlace" data-todos="${esc(g)}">${i18n('Todos')}</button></div><div class="rejilla">${EST.catalogo.filter(c => c.grupo === g).map(c => `<button data-c="${c.clave}" aria-pressed="${G.sel.has(c.clave)}"><b>${esc(c.nombre)}</b><small>${esc(c.desc)}</small></button>`).join('')}</div></div>`).join('')}</div>
    <h3>${i18n('Resolución')}</h3>
    <div class="seg" id="g-modo" role="group" aria-label="${i18n('Resolución de todos los mapas')}">${[['auto', i18n('Automática'), i18n('El detalle de cada dato, sin pasar de un tamaño cómodo')], ['dato', i18n('Detalle real'), i18n('Los metros por píxel que mide cada fuente')], ['min', i18n('La más fina'), i18n('Lo más fino que se puede en esta zona, mapa por mapa')]].map(([k, n, t]) => `<button data-modo="${k}" title="${t}">${n}</button>`).join('')}</div>
    <label class="campo">${i18n('O los mismos metros por píxel para todos')}<input type="number" id="g-res" step="any" min="0" placeholder="${i18n('por ejemplo 5')}" value="${G.o.res_todas ?? ''}"></label>
    <div id="g-planes"></div>
    <details id="g-mas" ${abierto ? 'open' : ''}><summary>${i18n('Fechas, nubes y opciones de cálculo')}</summary><div class="dentro">
      <div class="dos"><label class="campo">${i18n('Desde')}<input type="date" id="o-desde" value="${o.desde || ''}"></label><label class="campo">${i18n('Hasta')}<input type="date" id="o-hasta" value="${o.hasta || ''}"></label></div>
      <p class="nota" style="margin:0 0 8px">${i18n('Vacío usa el último año (30 días para lluvia y humedad del suelo; 10 años para el balance de agua).')}</p>
      <div class="chips" id="o-meses">${MESES.map((m, i) => `<label class="chk" style="padding:0"><input type="checkbox" value="${i + 1}" ${(o.meses || []).includes(i + 1) ? 'checked' : ''}>${m}</label>`).join('')}</div>
      <div class="dos">${campoNum('o-nubes', i18n('Nubes por escena, hasta (%)'), o.nubes, 'min="0" max="100"')}<label class="campo">${i18n('Cómo quitar nubes')}<select id="o-metodo"><option value="reciente">${i18n('Toma más reciente')}</option><option value="mediana" ${o.metodo === 'mediana' ? 'selected' : ''}>${i18n('Mediana de varias')}</option></select></label></div>
      ${opcionesEstudios(o)}
      <div class="dos">${campoNum('o-margen_m', i18n('Margen alrededor (m)'), o.margen_m, 'min="0" placeholder="0"')}${campoNum('o-equidistancia', i18n('Curvas cada (m)'), o.equidistancia, i18n('placeholder="automático"'))}</div>
      <div class="dos">${campoNum('o-umbral_km2', i18n('Cauce desde (km² aguas arriba)'), o.umbral_km2, i18n('placeholder="automático"'))}${campoNum('o-lineamiento_min_m', i18n('Lineamiento mínimo (m)'), o.lineamiento_min_m, i18n('placeholder="automático"'))}</div>
      <div class="tres">${campoNum('o-sol_azimut', i18n('Luz: rumbo (°)'), o.sol_azimut, 'placeholder="315"')}${campoNum('o-sol_altura', i18n('Luz: altura (°)'), o.sol_altura, 'placeholder="45"')}${campoNum('o-exageracion', i18n('Exageración'), o.exageracion, 'placeholder="1"')}</div>
      <div class="tres"><label class="campo">${i18n('Relieve')}<select id="o-relieve"><option value="">${i18n('Copernicus, 30 m')}</option><option value="inegi5" ${o.relieve === 'inegi5' ? 'selected' : ''}>${i18n('INEGI terreno, 5 m')}</option>${opcionesOT(o.relieve)}</select></label><label class="campo">${i18n('Suelo a (cm)')}<select id="o-profundidad">${EST.profundidades.map(p => `<option ${o.profundidad === p ? 'selected' : ''}>${p}</option>`).join('')}</select></label><label class="campo">${i18n('Cultivo')}<select id="o-cultivo"><option value="">${i18n('El más apto')}</option>${EST.cultivos.map(([p, n]) => `<option value="${esc(p)}" ${o.cultivo === p ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label></div>
      <label class="campo">${i18n('Si pides más finura que el dato')}<select id="o-finura"><option value="suave">${i18n('Afinar: suaviza y respeta lo medido')}</option><option value="pixel" ${o.finura === 'pixel' ? 'selected' : ''}>${i18n('Dejar los píxeles originales')}</option></select></label>
      <label class="chk"><input type="checkbox" id="o-recortar" ${o.recortar ? 'checked' : ''}> ${i18n('Recortar la imagen a la forma del área')}</label>
      <label class="chk"><input type="checkbox" id="o-salida" ${o.usar_salida ? 'checked' : ''}> ${i18n('Calcular la cuenca que llega al punto marcado')}</label></div></details>
    <div class="pie-fijo"><button class="btn primario grande" id="g-ir" style="width:100%"></button><p class="nota" id="g-total" style="text-align:center"></p></div>`;
  d.scrollTop = arriba;
  $('#g-area').onchange = ev => elegirArea(ev.target.value);
  const filtrar = () => { const q = sinAcento(G.filtro); $$('.g', d).forEach(g => { let n = 0; $$('[data-c]', g).forEach(b => { const si = !q || sinAcento(b.textContent + ' ' + g.dataset.g).includes(q); b.hidden = !si; n += si; }); g.hidden = !n; }); };
  $('#g-filtro').oninput = ev => { G.filtro = ev.target.value; filtrar(); }; filtrar();
  const marcar = () => { $$('[data-c]', d).forEach(b => b.setAttribute('aria-pressed', G.sel.has(b.dataset.c))); guardado.poner('g-sel', [...G.sel]); estimar(); };
  $$('[data-c]', d).forEach(b => { b.onclick = () => { G.sel[G.sel.has(b.dataset.c) ? 'delete' : 'add'](b.dataset.c); marcar(); }; });
  $$('[data-todos]', d).forEach(b => { b.onclick = () => { const c = EST.catalogo.filter(x => x.grupo === b.dataset.todos).map(x => x.clave), t = c.every(k => G.sel.has(k)); c.forEach(k => G.sel[t ? 'delete' : 'add'](k)); marcar(); }; });
  const marcarModo = () => $$('#g-modo button').forEach(b => b.setAttribute('aria-pressed', !G.o.res_todas && !Object.keys(G.res).length && (G.o.modo || 'auto') === b.dataset.modo));
  G.marcarModo = marcarModo; marcarModo();
  $$('#g-modo button').forEach(b => { b.onclick = () => { G.o.modo = b.dataset.modo; G.o.res_todas = null; G.res = {}; $('#g-res').value = ''; guardado.poner('g-op', G.o); marcarModo(); estimar(); }; });
  $('#g-res').oninput = () => { G.o.res_todas = valor('g-res'); G.res = {}; guardado.poner('g-op', G.o); marcarModo(); estimar(); };
  $('#g-mas').onchange = () => {
    for (const k of ['margen_m', 'equidistancia', 'umbral_km2', 'lineamiento_min_m', 'sol_azimut', 'sol_altura', 'exageracion', 'nubes']) G.o[k] = valor('o-' + k);
    G.o.desde = $('#o-desde').value; G.o.hasta = $('#o-hasta').value; G.o.metodo = $('#o-metodo').value; G.o.recortar = $('#o-recortar').checked; for (const k of ['relieve', 'profundidad', 'cultivo', 'finura']) G.o[k] = $('#o-' + k).value; G.o.usar_salida = $('#o-salida').checked;
    Object.assign(G.o, leerEstudios());
    G.o.meses = $$('#o-meses input:checked').map(x => +x.value); guardado.poner('g-op', G.o); estimar();
  };
  $$('[data-marca]', d).forEach(b => { b.onclick = () => { const i = $('#o-' + b.dataset.marca); i.value = `${E.punto.lat.toFixed(5)}, ${E.punto.lon.toFixed(5)}`; $('#g-mas').onchange(); }; });
  $('#g-ir').onclick = generar;
  $('#g-ir').onpointerenter = () => { if (Date.now() - (G.tibio || 0) > 30000) { G.tibio = Date.now(); api('calentar').catch(() => null); } };
  estimar();
}
const sinAcento = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
/* Datos que piden los estudios nuevos. Las coordenadas se escriben o se toman del punto marcado en el mapa. */
const CAMPOS_PUNTO = ['mirador', 'ruta_a', 'ruta_b'], CAMPOS_FECHA = ['c_desde', 'c_hasta', 'fecha_fuego'], CAMPOS_NUM = ['ojo_m', 'ruta_pend', 'presa_alto'];
const campoPunto = (k, texto, v) => `<label class="campo">${texto}<span class="con-boton"><input id="o-${k}" value="${v ? v.map(x => (+x).toFixed(5)).join(', ') : ''}" placeholder="${i18n('latitud, longitud')}"><button type="button" class="btn" data-marca="${k}" title="${i18n('Usar el punto marcado en el mapa')}">${i18n('Punto')}</button></span></label>`;
const opcionesEstudios = o => `<details class="estudios" ${['cambio', 'quemadas', 'visual', 'ruta', 'presas'].some(k => G.sel.has(k)) ? 'open' : ''}><summary>${i18n('Cambio, incendio, vista, ruta y presas')}</summary><div class="dentro">
  <p class="nota" style="margin:0">${i18n('Cambio: compara el periodo de arriba con este otro. Vacío usa los mismos meses de tres años antes.')}</p>
  <div class="dos"><label class="campo">${i18n('Antes, desde')}<input type="date" id="o-c_desde" value="${o.c_desde || ''}"></label><label class="campo">${i18n('Antes, hasta')}<input type="date" id="o-c_hasta" value="${o.c_hasta || ''}"></label></div>
  <label class="campo">${i18n('Fecha del incendio')}<input type="date" id="o-fecha_fuego" value="${o.fecha_fuego || ''}"></label>
  ${campoPunto('mirador', i18n('Punto de observación'), o.mirador)}${campoNum('o-ojo_m', i18n('Altura del observador sobre el suelo (m)'), o.ojo_m, 'placeholder="1.7" min="0"')}
  ${campoPunto('ruta_a', i18n('Inicio de la ruta'), o.ruta_a)}${campoPunto('ruta_b', i18n('Final de la ruta'), o.ruta_b)}
  <div class="dos">${campoNum('o-ruta_pend', i18n('Pendiente máxima de la ruta (%)'), o.ruta_pend, 'placeholder="15" min="1"')}${campoNum('o-presa_alto', i18n('Altura de la cortina (m)'), o.presa_alto, 'placeholder="8" min="2"')}</div></div></details>`;
function leerEstudios() {
  const r = {};
  for (const k of CAMPOS_FECHA) r[k] = $('#o-' + k)?.value || '';
  for (const k of CAMPOS_NUM) r[k] = valor('o-' + k);
  for (const k of CAMPOS_PUNTO) { const t = $('#o-' + k)?.value.trim(), c = t ? leerCoordenadas(t) : null; r[k] = c && !c.error ? [c.lat, c.lon] : null; if (t && !r[k]) avisar(c?.error || i18n('No reconozco esas coordenadas.')); }
  return r;
}
const opcionesNuevas = () => Object.fromEntries([...CAMPOS_FECHA, ...CAMPOS_NUM, ...CAMPOS_PUNTO].filter(k => G.o[k]).map(k => [k, G.o[k]]));
const opciones = () => { const o = { ...G.o, res: G.res, rangos: G.rangos, paletas: G.paletas, filtros: filtrosInfra() }; if (o.usar_salida) o.salida = [E.punto.lat, E.punto.lon]; return o; };
let relojEst;
function estimar() {
  clearTimeout(relojEst);
  const b = $('#g-ir'); if (!b) return;
  const claves = EST.catalogo.map(c => c.clave).filter(k => G.sel.has(k));
  b.disabled = !claves.length; b.textContent = claves.length ? i18n('Generar {0}', claves.length === 1 ? i18n('1 mapa') : claves.length + ` ${i18n('mapas')}`) : i18n('Elige al menos un mapa');
  if (!claves.length) { $('#g-planes').innerHTML = ''; $('#g-total').textContent = ''; return; }
  relojEst = setTimeout(async () => {
    const turno = ++G.turno;
    let pl; try { pl = await api('estimar', { area: E.area, claves, opciones: opciones() }); } catch (e) { if (turno === G.turno && $('#g-total')) { $('#g-total').textContent = e.message; $('#g-ir').disabled = true; } return; }
    if (turno !== G.turno || !$('#g-planes')) return;
    G.no = new Set(pl.filter(p => p.bloquea).map(p => p.clave));       // los que no pueden salir no se piden: mejor decirlo ahora que a media noche
    const si = pl.length - G.no.size;
    b.disabled = !si; b.textContent = si ? i18n('Generar {0}', si === 1 ? i18n('1 mapa') : si + ` ${i18n('mapas')}`) : i18n('Faltan datos para estos mapas');
    const foco = document.activeElement?.dataset?.r, m = v => `${NUM(v, v < 10 ? 3 : 1)} m`;
    $('#g-planes').innerHTML = pl.map(p => `<div class="plan"><header><b>${esc(p.nombre)}</b><input type="number" step="any" min="0" data-r="${p.clave}" value="${+p.p.toPrecision(4)}" aria-label="${i18n('Metros por píxel de {0}', esc(p.nombre))}"><span class="tenue">m/px</span></header>
      <p>${i18n('{0} × {1} px, descarga de unos {2}', NUM(p.w), NUM(p.h), p.descarga_mb >= 1000 ? NUM(p.descarga_mb / 1000, 1) + ' GB' : NUM(Math.max(1, p.descarga_mb)) + ' MB')}</p>
      <div class="acciones">${p.p > p.p_min * 1.0001 ? `<button class="enlace" data-fija="${p.clave},min" title="${esc(p.porque)}">${i18n('Usar la más fina, {0}', m(p.p_min))}</button>` : `<span class="tenue" title="${esc(p.porque)}">${i18n('Es la más fina aquí')}</span>`}${p.p_dato > p.p_min * 1.001 && Math.abs(p.p / p.p_dato - 1) > .001 ? `<button class="enlace" data-fija="${p.clave},dato">${i18n('Detalle real, {0}', m(p.p_dato))}</button>` : ''}<button class="enlace" data-esc="${p.clave}">${i18n('Colores')}</button></div>${p.avisos.map(a => `<p class="${a.startsWith(i18n('El dato')) ? '' : 'aviso'}">${esc(a)}</p>`).join('')}</div>`).join('');
    $$('[data-r]').forEach(i => { i.onchange = () => { if (i.value) G.res[i.dataset.r] = +i.value; else delete G.res[i.dataset.r]; G.marcarModo(); estimar(); }; if (i.dataset.r === foco) i.focus(); });
    $$('[data-fija]').forEach(b => { b.onclick = () => { const [k, v] = b.dataset.fija.split(','); G.res[k] = v; G.marcarModo(); estimar(); }; });
    $$('[data-esc]').forEach(x => { x.onclick = () => dialogoColores(x.dataset.esc); });
    const mb = pl.reduce((s, p) => s + p.disco_mb, 0) * 1.6, baja = pl.reduce((s, p) => s + p.descarga_mb, 0), peso = v => v >= 1000 ? NUM(v / 1000, 1) + ' GB' : NUM(Math.max(1, v)) + ' MB';
    $('#g-total').textContent = i18n('Ocupará unos {0}{1}. Quedan {2} GB libres.', peso(mb), baja >= 100 ? i18n(', más {0} temporales de descarga que se borran al terminar', peso(baja)) : '', NUM(EST.libre_gb));
  }, 260);
}
async function dialogoColores(k) {
  const c = EST.catalogo.find(x => x.clave === k), r = G.rangos[k] || [], graf = p => `linear-gradient(90deg,${EST.paletas[p].map(q => `rgb(${q})`).join(',')})`;
  const v = await dialogo(`${i18n('Colores de')} ` + c.nombre.toLowerCase(), `<p class="tenue">${i18n('Vacío usa la escala automática. Se aplica a mapas con escala de valores.')}</p><div class="dos">${campoNum('k-min', i18n('Valor mínimo'), r[0])}${campoNum('k-max', i18n('Valor máximo'), r[1])}</div>
    <div>${['', ...Object.keys(EST.paletas).filter(p => !p.startsWith('gris'))].map(p => `<label class="chk"><input type="radio" name="k-pal" value="${p}" ${(G.paletas[k] || '') === p ? 'checked' : ''}><span style="flex:1;height:16px;${p ? 'background:' + graf(p) : ''}">${p ? '' : i18n('La recomendada')}</span></label>`).join('')}</div>`, [[i18n('Cancelar'), 'no'], [i18n('Aplicar'), 'si', 'primario']]);
  if (v !== 'si') return;
  const a = valor('k-min'), b = valor('k-max'), p = $('input[name=k-pal]:checked')?.value;
  if (a != null && b != null) G.rangos[k] = [a, b]; else delete G.rangos[k];
  if ((a == null) !== (b == null)) avisar(i18n('La escala propia necesita mínimo y máximo. Se usará la automática.'));
  if (p) G.paletas[k] = p; else delete G.paletas[k];
}
const generar = () => { const claves = EST.catalogo.map(c => c.clave).filter(k => G.sel.has(k) && !G.no?.has(k)); return arrancar('generar', { area: E.area, claves, opciones: opciones() }); };
/* Muestra la pantalla de captura de inmediato, aunque el motor tarde unos segundos en abrir. */
async function arrancar(ruta, cuerpo) {
  if (T.id) { avisar(i18n('Ya hay un trabajo en marcha. Espera a que termine o cancélalo.')); return; }
  const a = E.areas.find(x => x.id === cuerpo.area);
  agrandar({ texto: i18n('Abriendo el motor de cálculo'), centro: a?.medidas.centro, caja: a?.medidas.caja, tipo: ruta });
  $('#busy-cancel').hidden = $('#busy-fondo').hidden = true;
  // con la computadora muy ocupada, cargar las librerías puede tardar: se dice por qué, para que no parezca trabado
  const lento = setTimeout(() => { $('#busy-text').textContent = i18n('Abriendo el motor de cálculo. La computadora está muy ocupada con otros programas y por eso tarda; empieza solo en cuanto pueda.'); }, 9000);
  try { const t = await api(ruta, cuerpo); clearTimeout(lento); seguir(t, false, true); } catch (e) { clearTimeout(lento); soltar(); await dialogo(i18n('No se pudo empezar'), `<p>${esc(e.message)}</p>`, [[i18n('Cerrar'), 'no', 'primario']]); }
}

/* ============================================================ seguimiento de trabajos: la misma animación satelital del teléfono */
const T = { id: null, reloj: 0, mini: false, mision: null };
for (const c of ['recarga', 'escurre', 'encharca', 'apt_cultivo', 'apt_ganado', 'cimentar', 'contamina', 'ductos']) BANDAS_TXT[c] = i18n('modelo con datos públicos');
for (const c of ['inundacion', 'humedad_radar']) BANDAS_TXT[c] = i18n('banda C · VV y VH');
for (const c of ['lluvia', 'temp_media', 'lluvia_periodo', 'humedad_suelo', 'agua_hist']) BANDAS_TXT[c] = i18n('archivo climático y satelital');
Object.assign(BANDAS_TXT, { cambio: 'B03 · B04 · B08 · B11', quemadas: 'B08 · B12', deslave: i18n('modelo con datos públicos'), erosion: i18n('modelo con datos públicos'), solar: i18n('radiación diaria CERES'), natural: BANDAS_TXT.foto_s2, falso: i18n('B08 · B04 · B03 infrarrojo'), swir: i18n('B12 · B8A · B04 onda corta'), geocolor: i18n('B12 · B11 · B02 onda corta'), ndmi: i18n('B8A · B11 onda corta'), ndbi: i18n('B11 · B8A onda corta'), bsi: 'B02 · B04 · B08 · B11', ferrico: 'B04 · B03 visible', gossan: 'B11 · B04' });
function escena(t) {
  if (!t.centro || t.tipo === 'infra') return;
  const [o, s, e, n] = t.caja, lado = Math.min(60, Math.max(.3, distanciaKm([(s + n) / 2, o], [(s + n) / 2, e]), distanciaKm([s, o], [n, o])));
  Orbita.iniciar({ lat: t.centro[0], lon: t.centro[1], lado });
  T.mision = null; T.region = region(t.centro[0], t.centro[1], lado);
}
function seguir(t, mini = false, yaVisible = false) {
  T.id = t.id; T.ultimo = t; T.mini = mini; T.mision = null;
  if (yaVisible) $('#busy-cancel').hidden = $('#busy-fondo').hidden = false; else if (!mini) agrandar(t);
  if (!mini) taparMapa(true);
  clearInterval(T.reloj); T.reloj = setInterval(revisarTrabajo, 450); revisarTrabajo();
}
const taparMapa = si => { if (typeof Reposo !== 'undefined') Reposo.tapar(si); };
function agrandar(t) {
  T.mini = false; $('#mini').hidden = true; taparMapa(true);
  Object.assign(Descarga, { activa: true, cancelado: false, remoto: true }); Descarga.reiniciar();
  $('#busy').hidden = false; $('#busy-cancel').hidden = false; $('#busy-fondo').hidden = false; $('#busy-text').textContent = t.texto || i18n('Preparando');
  escena(t);
}
function soltar() {
  taparMapa(false);
  if (Descarga.remoto) { Orbita.detener(); Object.assign(Descarga, { activa: false, remoto: false, lote: null }); $('#busy').hidden = true; $('#busy-mas').hidden = true; $('#busy-pausa').hidden = true; Descarga.listos = null; Descarga._clave = ''; $('#busy-fondo').hidden = true; $('#busy-prog').hidden = true; $('#busy-lote').hidden = true; }
}
function pintarMini(t) {
  const pct = Math.round((t.total ? Math.min(1, t.hechos / t.total) : 0) * 100);
  $('#mini').hidden = t.estado !== 'activo'; $('#mini span').textContent = t.pausa === 'si' ? i18n('En pausa') : t.texto; $('#mini b').textContent = [t.total ? pct + ' %' : '', textoResta(t, true)].filter(Boolean).join(' · '); $('#mini i').style.width = pct + '%';
  $('#mini-ver').textContent = Orbita.disponible() ? i18n('Ver animación') : i18n('Ver avance'); $('#mini-cancel').textContent = i18n('Cancelar');
  const p = $('#mini-pausa'); p.hidden = !(t.tipo === 'generar' && t.lote.length > 1); p.textContent = t.pausa ? i18n('Reanudar') : i18n('Pausar'); p.dataset.si = t.pausa ? '' : '1';
}
async function revisarTrabajo() {
  if (T.quieto) return;
  const sello = T.sello; let t; try { t = await api('trabajo'); } catch { return; }
  if (sello !== T.sello) return;                                       // respuesta anterior a pulsar «Pausar»: diría lo contrario
  T.ultimo = t;
  if (!t || t.id !== T.id) { clearInterval(T.reloj); return; }
  const f = t.total ? Math.min(1, t.hechos / t.total) : 0, pct = Math.round(f * 100);
  if (T.mini) pintarMini(t);
  else if (t.estado === 'activo' && Descarga.remoto) {
    $('#busy-text').textContent = t.texto;
    pintarResta(t);
    Object.assign(Descarga, { listos: t.listos, teselas: t.hechos, teselasTotal: t.total, bytes: 0, bytesTotal: 0, satelite: t.satelite, lote: t.lote.length > 1 ? t.lote : null, nota: '' }); Descarga.dibujar();
    if (t.mision && t.mision !== T.mision && T.region) {
      T.mision = t.mision; const c = EST.catalogo.find(x => x.clave === t.mision);
      if (c) { (FUNCIONES[c.clave] ||= {}).fuente ||= ['inundacion', 'humedad_radar'].includes(c.clave) ? 'wc' : c.mision; Orbita.mision(c.clave, c.nombre, T.region); }
    }
  }
  if (t.estado === 'activo') return;
  clearInterval(T.reloj); T.id = null; $('#mini').hidden = true; soltar();
  if (t.estado === 'cancelado') { avisar(i18n('Cancelado. Lo que ya estaba terminado se conserva.')); return; }
  if (t.estado === 'error') {
    const sigue = t.pendiente && (await api('lote').catch(() => null))?.pendiente;
    if (await dialogo(i18n('No se pudo terminar'), `<p>${esc(t.error)}</p>${sigue ? `<p>${i18n('Quedaron {0} mapas listos y faltan {1}.', sigue.hechos, sigue.claves.length)}</p>` : ''}`, sigue ? [[i18n('Cerrar'), 'no'], [i18n('Continuar con los que faltan'), 'si', 'primario']] : [[i18n('Cerrar'), 'no', 'primario']]) === 'si') continuarLote(sigue);
    return;
  }
  const r = t.resultado;
  if (t.tipo === 'infra') { await cargarEstado(); mostrarIzq('infra'); avisar(i18n('Base lista: {0} elementos.', NUM(r.total))); return; }
  if (t.tipo === 'reporte') {
    const v = await dialogo(i18n('Reporte listo'), `<p>${i18n('{0} elementos de infraestructura dentro y alrededor. En la carpeta también están las tablas y el contorno del área.', NUM(r.elementos))}</p>`, [[i18n('Cerrar'), 'no'], [i18n('Abrir carpeta'), 'carpeta'], [i18n('Ver reporte'), 'ver', 'primario']]);
    if (v === 'ver') abrirRuta(r.pdf || r.html); if (v === 'carpeta') abrirRuta(r.html.replace(/\/[^/]+$/, ''));
    return;
  }
  const carpeta = r.carpeta.split(/[\\/]/).at(-1), a = E.areas.find(x => x.id === r.area);
  if (r.hechos.length) { encimar(r.hechos.at(-1), carpeta, true); if (a) encuadrar(a.medidas.caja); mostrarIzq('resultados'); }
  if (r.fallos.length) {
    const v = await dialogo(r.hechos.length ? i18n('Listos: {0}. No salieron: {1}', r.hechos.length, r.fallos.length) : i18n('No se pudo generar'), `<p class="tenue">${i18n('Tardó {0}.', textoTiempo(t.segundos))}</p><ul class="lista">${r.fallos.map(([n, m]) => `<li><div>${esc(n)}<small>${esc(m)}</small></div></li>`).join('')}</ul>`, [[i18n('Cerrar'), 'no'], [r.fallos.length === 1 ? i18n('Repetir ese mapa') : i18n('Repetir los {0} que fallaron', r.fallos.length), 'si', 'primario']]);
    if (v === 'si') return void arrancar('generar', { area: r.area, claves: r.claves_mal, opciones: { ...r.opciones, ...opcionesNuevas() } });
  }
  else avisar(r.hechos.length === 1 ? i18n('Mapa listo.') : i18n('{0} mapas listos en {1}.', r.hechos.length, textoTiempo(t.segundos)));
  if (r.avisos?.length) await dialogo(i18n('Mapa guardado'), r.avisos.map(x => `<p>${esc(x)}</p>`).join(''), [[i18n('Entendido'), 'no', 'primario']]);
}
/* ------------------------------------------------ tiempo restante, pausa, monitor y mapas ya listos */
function textoTiempo(s) {
  if (s < 90) return i18n('{0} s', Math.max(1, Math.round(s)));
  const m = Math.round(s / 60); if (m < 90) return i18n('{0} min', m);
  const h = Math.floor(m / 60), r = Math.round(m % 60 / 5) * 5; return r && r < 60 ? i18n('{0} h {1} min', h, r) : i18n('{0} h', h + (r === 60));
}
/* La cuenta se suaviza: sin esto brincaría con cada bloque. */
function textoResta(t, corto = false) {
  const r = t.restan; if (!r || !r.seguro) return '';
  if (t.pausa === 'si') return '';
  const s = T.resta && T.resta.id === t.id + t.mision ? T.resta : (T.resta = { id: t.id + t.mision, mapa: r.mapa, lote: r.lote });
  s.mapa += (r.mapa - s.mapa) * .15; s.lote += (r.lote - s.lote) * .15;
  if (corto) return i18n('faltan unos {0}', textoTiempo(r.faltan ? s.lote : s.mapa));
  return r.faltan ? i18n('Faltan unos {0} de este mapa y {1} del lote', textoTiempo(s.mapa), textoTiempo(s.lote)) : i18n('Faltan unos {0}', textoTiempo(s.mapa));
}
function pintarResta(t) {
  const e = t.equipo, gb = v => NUM(v / 1024, 1), poca = e && e.ram_libre < 1200, lleno = e && e.disco < 5;
  $('#busy-mas').hidden = false;
  $('#busy-resta').textContent = t.pausa === 'si' ? i18n('En pausa. Lo ya hecho está guardado.') : t.pausa ? i18n('Se pausará al terminar este mapa') : textoResta(t) || (t.restan ? i18n('Calculando cuánto falta…') : '');
  $('#busy-equipo').textContent = e ? [e.cpu == null ? '' : `CPU ${e.cpu} %`, `RAM ${e.ram ? i18n('{0} de {1} GB', gb(e.ram - e.ram_libre), NUM(e.ram / 1024)) : i18n('{0} GB libres', gb(e.ram_libre))}`, i18n('disco {0} GB', NUM(e.disco))].filter(Boolean).join(' · ') : '';
  $('#busy-equipo').classList.toggle('mal', !!(poca || lleno));
  $('#busy-equipo').title = poca ? i18n('Queda poca memoria: cerrar otros programas ayuda.') : lleno ? i18n('Queda poco espacio en el disco.') : '';
  const b = $('#busy-pausa'); b.hidden = !(t.tipo === 'generar' && t.lote.length > 1); b.textContent = t.pausa ? i18n('Reanudar') : i18n('Pausar'); b.dataset.si = t.pausa ? '' : '1';
}
/* El botón cambia al momento y las respuestas que venían en camino se descartan: si no, un segundo clic repetiría la orden en vez de deshacerla. */
function pedirPausa(b) {
  const si = !!b.dataset.si;
  b.textContent = si ? i18n('Reanudar') : i18n('Pausar'); b.dataset.si = si ? '' : '1'; T.sello = {}; T.quieto = true;
  conAviso(async () => { try { await api('pausar', { si }); } finally { T.quieto = false; T.sello = {}; revisarTrabajo(); } });
}
$('#busy-pausa').onclick = ev => pedirPausa(ev.currentTarget);
$('#busy-lote').addEventListener('click', ev => {
  const b = ev.target.closest('[data-listo]'), x = b && Descarga.listos?.[b.dataset.listo]; if (!x) return;
  conAviso(async () => {                                              // no usa «ocupado»: esa pantalla es la misma que está en uso
    if (x.px[0] * x.px[1] > 90e6) { abrirRuta(`${x.carpeta}/2_sheets/${x.nombre}.png`); return; }
    avisar(i18n('Abriendo la imagen'));
    const i = new Image(); i.src = urlRes(x.carpeta, `2_sheets/${x.nombre}.png`);
    await i.decode().catch(() => { throw new Error(i18n('No pude abrir la imagen. Búscala en la carpeta de resultados.')); });
    visor(i, x.titulo, i.naturalWidth);
  });
});
/* Un lote que se quedó a medias porque la app o la computadora se cerró. */
const continuarLote = p => { E.area = p.area; return arrancar('generar', { area: p.area, claves: p.claves, opciones: p.opciones }); };
async function ofrecerLote() {
  const p = (await api('lote').catch(() => null))?.pendiente; if (!p) return;
  api('calentar').catch(() => null);                                   // mientras se lee la pregunta, el motor ya va abriendo
  const v = await dialogo(i18n('Quedó un lote a medias'), `<p>${i18n('«{0}», del {1}: {2} de {3} mapas quedaron listos y faltan {4}.', esc(p.nombre), esc(p.cuando), p.hechos, p.total, p.claves.length)}</p>`, [[i18n('Descartar'), 'borrar'], [i18n('Después'), 'no'], [i18n('Continuar'), 'si', 'primario']]);
  if (v === 'si') continuarLote(p); if (v === 'borrar') conAviso(() => api('lote/olvidar', {}));
}
const abrirRuta = ruta => conAviso(() => api('abrir', { ruta }));
$('#busy-fondo').onclick = () => { T.mini = true; soltar(); if (T.ultimo?.estado === 'activo') pintarMini(T.ultimo); revisarTrabajo(); };
$('#mini').onclick = () => { if (T.ultimo?.estado === 'activo') { agrandar(T.ultimo); revisarTrabajo(); } };      // con lo último que se supo: el motor ocupado tarda en contestar
$('#mini-pausa').onclick = ev => { ev.stopPropagation(); pedirPausa(ev.target); };
$('#mini-cancel').onclick = ev => { ev.stopPropagation(); conAviso(async () => {
  if (await dialogo(i18n('Cancelar el trabajo'), `<p>${i18n('Los mapas que ya terminaron se conservan. El que está en marcha se pierde.')}</p>`, [[i18n('Seguir'), 'no', 'primario'], [i18n('Cancelar el trabajo'), 'si']]) === 'si') { await api('cancelar', {}); avisar(i18n('Cancelando…')); }
}); };
$('#busy-cancel').onclick = () => { if (Descarga.remoto) { Descarga.cancelado = true; Descarga.dibujar(); conAviso(() => api('cancelar', {})); } else Descarga.cancelar(); };

/* ============================================================ infraestructura */
const FI = { tipos: { ductos: [], petroleo: [], electricidad: ['Línea de transmisión', 'Subestación', 'Central eléctrica'] }, sustancias: [], calidades: [], ver: true, ...guardado.leer('filtros', {}) };
const filtrosInfra = () => { const { ver: _, ...f } = FI; return f; };
let turnoI = 0, relojI;
function refrescarInfra() {
  guardado.poner('filtros', FI);
  clearTimeout(relojI);
  relojI = setTimeout(async () => {
    const turno = ++turnoI, cu = $('#i-cuenta');
    await listoMapa;
    if (!EST.infra.lista || !FI.ver || !Object.keys(FI.tipos).length) { map.getSource('infra').setData(vacio); if (cu) cu.textContent = FI.ver ? i18n('Marca una categoría para verla en el mapa.') : i18n('Oculta en el mapa.'); return; }
    const b = map.getBounds(), z = map.getZoom();
    try {
      const g = await api('infra/ver', { filtros: filtrosInfra(), caja: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], tolerancia: z > 15 ? 0 : 360 / 512 / 2 ** z * .8 });
      if (turno !== turnoI) return;
      map.getSource('infra').setData(g);
      if ($('#i-cuenta')) $('#i-cuenta').textContent = g.recorte ? i18n('Se muestran los {0} más grandes de la vista. Acércate para verlos todos.', NUM(g.features.length)) : i18n('{0} en la vista.', NUM(g.features.length));
    } catch (e) { if (turno === turnoI) avisar(e.message); }
  }, 200);
}
map.on('moveend', refrescarInfra);
function vistaInfra() {
  const d = $('#p-infra'), I = EST.infra;
  if (!I.lista) {
    d.innerHTML = `<h2>${i18n('Infraestructura')}</h2><p class="guia">${i18n('Ductos, energía, agua, drenaje, minería, transporte y más de todo México, para consultar sin conexión.')}</p><p>${i18n('Hay que crear la base una vez: descarga unos 650 MB de OpenStreetMap y tarda varios minutos.')}</p><div class="fila"><button class="btn primario" id="i-crear">${i18n('Crear base')}</button></div>`;
    $('#i-crear').onclick = () => conAviso(async () => seguir(await api('infra/crear', {}), true)); return;
  }
  const abiertas = new Set($$('details[open]', d).map(x => x.dataset.cat)), arriba = d.scrollTop;
  d.innerHTML = `<h2>${i18n('Infraestructura')}</h2><p class="guia">${i18n('{0} elementos de México. Donde no aparece nada significa que no hay datos.', NUM(I.total))}</p>
    <input type="search" id="i-texto" placeholder="${i18n('Buscar (3 letras o más): Pemex, amoniaco, 400000')}" aria-label="${i18n('Buscar en infraestructura')}" value="${esc(FI.texto || '')}">
    <div class="fila" style="margin:8px 0 2px;align-items:center"><p class="cuenta" id="i-cuenta" style="flex:1"></p></div>
    <label class="chk"><input type="checkbox" id="i-ver" ${FI.ver ? 'checked' : ''}> ${i18n('Mostrar en el mapa')}</label>
    <div style="margin-top:8px">${I.categorias.map(c => { const s = FI.tipos[c.clave]; return `<details class="cat" data-cat="${c.clave}" ${abiertas.has(c.clave) ? 'open' : ''}><summary><input type="checkbox" data-todo="${c.clave}" ${s ? 'checked' : ''} aria-label="${esc(c.nombre)}"><i style="background:${c.color}"></i>${esc(c.nombre)}<small>${NUM(c.total)}</small></summary>
      <div class="dentro">${c.tipos.map(([t, n, km]) => `<label class="chk"><input type="checkbox" data-t="${esc(t)}" ${s && (!s.length || s.includes(t)) ? 'checked' : ''}>${esc(tipoInfra(c.clave, t))}<small>${NUM(n)}${km ? ` · ${NUM(km)} km` : ''}</small></label>`).join('')}</div></details>`; }).join('')}</div>
    <h3>${i18n('Filtros')}</h3>
    <div class="dos"><label class="campo">${i18n('Nombre contiene')}<input type="text" data-f="nombre" value="${esc(FI.nombre || '')}"></label><label class="campo">${i18n('Opera (empresa)')}<input type="text" data-f="operador" list="l-oper" value="${esc(FI.operador || '')}"></label></div><datalist id="l-oper">${I.operadores.map(([o]) => `<option value="${esc(o)}">`).join('')}</datalist>
    <label class="campo">${i18n('Figura')}<select data-f="geometria"><option value="">${i18n('Todas')}</option>${[['punto', i18n('Puntos')], ['linea', i18n('Líneas')], ['superficie', i18n('Superficies')]].map(([k, n]) => `<option value="${k}" ${FI.geometria === k ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
    <div class="tres">${[['largo_min_km', i18n('Largo desde (km)')], ['area_min_ha', i18n('Área desde (ha)')], ['poblacion_min', i18n('Habitantes desde')]].map(([k, n]) => `<label class="campo">${n}<input type="number" min="0" step="any" data-f="${k}" value="${FI[k] ?? ''}"></label>`).join('')}</div>
    <div class="dos"><label class="campo">${i18n('Editado desde')}<input type="date" data-f="desde" value="${FI.desde || ''}"></label><label class="campo">${i18n('Editado hasta')}<input type="date" data-f="hasta" value="${FI.hasta || ''}"></label></div>
    <label class="chk"><input type="checkbox" data-b="con_nombre" ${FI.con_nombre ? 'checked' : ''}> ${i18n('Solo con nombre')}</label><label class="chk"><input type="checkbox" data-b="con_operador" ${FI.con_operador ? 'checked' : ''}> ${i18n('Solo con empresa u operador')}</label>
    <details data-cat="_sust" ${abiertas.has('_sust') ? 'open' : ''}><summary>${i18n('Sustancia')}</summary><div class="dentro">${I.sustancias.map(([s, n]) => `<label class="chk"><input type="checkbox" data-l="sustancias" value="${esc(s)}" ${FI.sustancias.includes(s) ? 'checked' : ''}>${esc(i18n(s))}<small>${NUM(n)}</small></label>`).join('')}</div></details>
    <details data-cat="_cal" ${abiertas.has('_cal') ? 'open' : ''}><summary>${i18n('Calidad del dato')}</summary><div class="dentro">${[['A', i18n('A: tiene nombre u operador y se editó en los últimos 5 años')], ['B', i18n('B: cumple una de las dos')], ['C', i18n('C: ninguna')]].map(([k, n]) => `<label class="chk"><input type="checkbox" data-l="calidades" value="${k}" ${FI.calidades.includes(k) ? 'checked' : ''}>${n}</label>`).join('')}</div></details>
    <div class="fila" style="margin-top:14px"><button class="btn" id="i-guardar">${i18n('Guardar filtro')}</button><button class="btn" id="i-cargar">${i18n('Mis filtros')}</button><button class="btn" id="i-limpiar">${i18n('Quitar filtros')}</button></div>
    <p class="nota">${i18n('OpenStreetMap, corte del {0}. Posiciones aproximadas: no sirven para excavar ni perforar.', esc(I.corte))}</p>
    <h3>${i18n('Ductos propios')}</h3><p class="nota">${i18n('Trazos de planos o de campo, en GeoJSON, KML o CSV (ducto, lat, lon). Se quedan en esta computadora y salen en el mapa «Ductos con su margen de error».')}</p>
    <div class="fila"><button class="btn" id="d-cargar">${i18n('Importar ductos')}</button><button class="btn" id="d-ver">${i18n('Ver los míos')}</button></div><input type="file" id="d-archivo" accept=".geojson,.json,.kml,.csv" hidden>
    <div class="pie-fijo"><button class="btn primario" id="i-exportar" style="width:100%">${areaActual() ? i18n('Exportar lo que hay en {0}', esc(areaActual().nombre)) : i18n('Exportar por área')}</button></div>`;
  d.scrollTop = arriba;
  const cambia = (repinta = false) => { refrescarInfra(); if (repinta) vistaInfra(); };
  $('#i-texto').oninput = ev => { FI.texto = ev.target.value; cambia(); };
  $('#i-ver').onchange = ev => { FI.ver = ev.target.checked; cambia(); };
  $$('[data-todo]', d).forEach(c => { c.onclick = ev => ev.stopPropagation(); c.onchange = () => { if (c.checked) FI.tipos[c.dataset.todo] = []; else delete FI.tipos[c.dataset.todo]; cambia(true); }; });
  $$('details.cat', d).forEach(x => { const k = x.dataset.cat, todos = $$('[data-t]', x); todos.forEach(c => { c.onchange = () => { const m = todos.filter(q => q.checked).map(q => q.dataset.t); if (!m.length) delete FI.tipos[k]; else FI.tipos[k] = m.length === todos.length ? [] : m; const q = $('[data-todo]', x); q.checked = !!m.length; q.indeterminate = !!m.length && m.length < todos.length; cambia(); }; }); const q = $('[data-todo]', x); q.indeterminate = !!FI.tipos[k]?.length; });
  $$('[data-f]', d).forEach(i => { i.oninput = () => { FI[i.dataset.f] = i.value; cambia(); }; });
  $$('[data-b]', d).forEach(i => { i.onchange = () => { FI[i.dataset.b] = i.checked; cambia(); }; });
  $$('[data-l]', d).forEach(i => { i.onchange = () => { FI[i.dataset.l] = $$(`[data-l=${i.dataset.l}]:checked`, d).map(q => q.value); cambia(); }; });
  $('#i-limpiar').onclick = () => { const { tipos, ver: v } = FI; Object.keys(FI).forEach(k => delete FI[k]); Object.assign(FI, { tipos, ver: v, sustancias: [], calidades: [] }); cambia(true); };
  $('#i-guardar').onclick = async () => { if (await dialogo(i18n('Guardar filtro'), `<label class="campo">${i18n('Nombre')}<input id="n-f"></label>`, [[i18n('Cancelar'), 'no'], [i18n('Guardar'), 'si', 'primario']]) !== 'si') return; const n = $('#n-f').value.trim(); if (n) { guardado.poner('mis-filtros', { ...guardado.leer('mis-filtros', {}), [n]: JSON.parse(JSON.stringify(FI)) }); avisar(i18n('Filtro guardado.')); } };
  $('#i-cargar').onclick = async () => {
    const m = guardado.leer('mis-filtros', {}), k = Object.keys(m);
    if (!k.length) { avisar(i18n('Todavía no has guardado filtros.')); return; }
    const v = await dialogo(i18n('Mis filtros'), `<label class="campo">${i18n('Filtro')}<select id="n-s">${k.map(q => `<option>${esc(q)}</option>`).join('')}</select></label>`, [[i18n('Borrar'), 'borrar'], [i18n('Usar'), 'si', 'primario']]), n = $('#n-s').value;
    if (v === 'borrar') { delete m[n]; guardado.poner('mis-filtros', m); }
    if (v === 'si') { Object.keys(FI).forEach(q => delete FI[q]); Object.assign(FI, { sustancias: [], calidades: [] }, m[n]); cambia(true); }
  };
  $('#d-cargar').onclick = () => $('#d-archivo').click();
  $('#d-archivo').onchange = ev => conAviso(async () => {
    const f = ev.target.files[0]; ev.target.value = ''; if (!f) return;
    if (await dialogo(i18n('Importar ductos'), `<p class="tenue">${esc(f.name)}</p><label class="campo">${i18n('De dónde sale')}<input id="d-fuente" placeholder="${i18n('Plano, levantamiento…')}"></label>${campoNum('d-error', i18n('Error del trazo (m)'), 10, 'min="0.01"')}`, [[i18n('Cancelar'), 'no'], [i18n('Importar'), 'si', 'primario']]) !== 'si') return;
    const fuente = $('#d-fuente').value, error_m = valor('d-error'), r = await api('ductos/importar', { nombre: f.name, texto: await f.text(), fuente, error_m });
    avisar(r.nuevos === 1 ? i18n('1 ducto importado.') : i18n('{0} ductos importados.', r.nuevos));
  });
  $('#d-ver').onclick = () => conAviso(async () => {
    const l = await api('ductos'); if (!l.length) { avisar(i18n('Todavía no has importado ductos.')); return; }
    if (await dialogo(i18n('Ductos propios'), `<label class="campo">${i18n('Ducto')}<select id="d-cual">${l.map(({ properties: p }) => `<option value="${esc(p.id)}">${esc(p.nombre)} · ${esc(i18n(p.sustancia))} · ±${NUM(p.error_m)} m · ${esc(p.fuente)}</option>`).join('')}</select></label>`, [[i18n('Cerrar'), 'no', 'primario'], [i18n('Borrar este'), 'borrar']]) !== 'borrar') return;
    await api('ductos/borrar', { id: $('#d-cual').value }); avisar(i18n('Ducto borrado.'));
  });
  $('#i-exportar').onclick = () => {
    const a = areaActual(); if (!a) { mostrarIzq('areas'); avisar(i18n('Primero crea un área.')); return; }
    conAviso(async () => { const r = await api('infra/exportar', { area: a.id, filtros: filtrosInfra() }); if (await dialogo(i18n('Exportado'), `<p>${i18n('{0} elementos en tabla (CSV) y en GeoJSON para QGIS.', NUM(r.elementos))}</p>`, [[i18n('Cerrar'), 'no'], [i18n('Abrir carpeta'), 'si', 'primario']]) === 'si') abrirRuta(r.ruta.replace(/\/[^/]+$/, '')); });
  };
  refrescarInfra();
}

/* ============================================================ reporte */
async function dialogoReporte(a) {
  const g = guardado.leer('rep-dist', '500, 1000, 5000');
  const v = await dialogo(`${i18n('Reporte de')} ` + a.nombre, `<p class="tenue">${i18n('Terreno, cobertura, clima, suelo, geología, sismos e infraestructura, dentro del área y a su alrededor.')}</p>
    <label class="campo">${i18n('Perímetros alrededor, en metros')}<input id="r-dist" value="${esc(g)}"></label><p class="nota" style="margin-top:0">${i18n('Separados por comas; los que quieras. Vacío revisa solo el interior.')}</p>
    <label class="campo">${i18n('Infraestructura')}<select id="r-que"><option value="todo">${i18n('Todo lo que haya registrado')}</option><option value="filtro">${i18n('Solo los filtros activos')}</option></select></label><label class="chk"><input type="checkbox" id="r-mapas" checked> ${i18n('Incluir los mapas ya generados de esta área')}</label>`, [[i18n('Cancelar'), 'no'], [i18n('Crear reporte'), 'si', 'primario']]);
  if (v !== 'si') return;
  conAviso(async () => {
    const t = $('#r-dist').value, dist = t.split(/[,;\s]+/).filter(Boolean).map(Number);
    if (dist.some(x => !(x > 0 && x <= 200000))) throw new Error(i18n('Los perímetros van de 1 a 200,000 metros.'));
    guardado.poner('rep-dist', t);
    arrancar('reporte', { area: a.id, opciones: { distancias_m: dist, filtros: $('#r-que').value === 'filtro' ? filtrosInfra() : {}, mapas: $('#r-mapas').checked, relieve: G.o.relieve || '' } });
  });
}

/* ============================================================ capas */
let baseActual = guardado.leer('base', 'esri'), capasI = null, puestasI = guardado.leer('inegi', []), filtroI = '';
async function ponerBase(k) {
  baseActual = k; guardado.poner('base', k); await listoMapa;
  map.removeLayer('base'); map.removeSource('base'); map.addSource('base', BASES[k][1]); map.addLayer({ id: 'base', type: 'raster', source: 'base' }, 'geologia');
}
async function ponerINEGI(n, on) {
  await listoMapa; const id = 'inegi-' + n;
  if (map.getLayer(id)) { map.removeLayer(id); map.removeSource(id); }
  if (on) { map.addSource(id, raster(wmsINEGI(n, 'image/png', '&TRANSPARENT=true'), { attribution: 'INEGI' })); map.addLayer({ id, type: 'raster', source: id }, 'infra-sup'); }
}
async function encimar(p, carpeta, solo = false) {
  if (!p.vista || !p.esquinas) return; await listoMapa;
  if (solo) E.encimadas.slice().forEach(quitarEncimada);
  const id = 'res-' + p.nombre;
  if (map.getLayer(id)) return;
  map.addSource(id, { type: 'image', url: urlRes(carpeta, p.vista), coordinates: p.esquinas }); map.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': .9, 'raster-fade-duration': 300 } }, 'infra-sup');
  E.encimadas.push({ id, titulo: p.titulo, nombre: p.nombre });
}
function quitarEncimada(e) { if (map.getLayer(e.id)) { map.removeLayer(e.id); map.removeSource(e.id); } E.encimadas = E.encimadas.filter(x => x.id !== e.id); }
function vistaCapas() {
  const d = $('#p-capas');
  if (!mapaListo) { d.innerHTML = `<h2>${i18n('Capas')}</h2><p class="tenue">${i18n('Cargando el mapa…')}</p>`; listoMapa.then(() => { if (panelIzq === 'capas') vistaCapas(); }); return; }
  const ve = id => map.getLayer(id) && map.getLayoutProperty(id, 'visibility') !== 'none', op = id => map.getPaintProperty(id, 'raster-opacity') ?? 1;
  const barra = id => `<input type="range" min="0" max="1" step=".05" data-op="${esc(id)}" value="${op(id)}" aria-label="${i18n('Opacidad')}" style="width:110px;accent-color:#1f4b35;margin-left:auto">`;
  d.innerHTML = `<h2>${i18n('Capas')}</h2><h3>${i18n('Fondo')}</h3>${Object.entries(BASES).map(([k, [n]]) => `<label class="chk"><input type="radio" name="base" value="${k}" ${k === baseActual ? 'checked' : ''}>${n}</label>`).join('')}
    <h3>${i18n('Encima')}</h3><label class="chk"><input type="checkbox" data-capa="nombres" ${ve('nombres') ? 'checked' : ''}>${i18n('Nombres y límites{0}', barra('nombres'))}</label><label class="chk"><input type="checkbox" data-capa="geologia" ${ve('geologia') ? 'checked' : ''}>${i18n('Geología regional{0}', barra('geologia'))}</label>
    ${E.encimadas.length ? `<h3>${i18n('Mis mapas')}</h3>${E.encimadas.map(e => `<div class="chk"><button class="enlace" data-quita="${esc(e.id)}">${i18n('Quitar')}</button>${esc(e.titulo)}${barra(e.id)}</div>`).join('')}` : ''}
    <h3>${i18n('Capas oficiales del INEGI')}</h3><input type="search" id="n-filtro" placeholder="${i18n('Filtrar: acueducto, mina, pozo…')}" aria-label="${i18n('Filtrar capas del INEGI')}" value="${esc(filtroI)}"><div id="n-lista"><p class="tenue">${i18n('Consultando la lista del INEGI…')}</p></div>`;
  $$('[name=base]', d).forEach(r => { r.onchange = () => ponerBase(r.value); });
  $$('[data-capa]', d).forEach(c => { c.onchange = () => map.setLayoutProperty(c.dataset.capa, 'visibility', c.checked ? 'visible' : 'none'); });
  $$('[data-op]', d).forEach(r => { r.oninput = () => map.setPaintProperty(r.dataset.op, 'raster-opacity', +r.value); });
  $$('[data-quita]', d).forEach(b => { b.onclick = () => { quitarEncimada({ id: b.dataset.quita }); vistaCapas(); }; });
  const pintar = () => {
    const q = sinAcento(filtroI), l = capasI.filter(c => !q || sinAcento(c.titulo).includes(q)).sort((a, b) => puestasI.includes(b.nombre) - puestasI.includes(a.nombre) || a.titulo.localeCompare(b.titulo));
    $('#n-lista').innerHTML = l.map(c => `<label class="chk"><input type="checkbox" value="${esc(c.nombre)}" ${puestasI.includes(c.nombre) ? 'checked' : ''}>${esc(c.titulo)}</label>`).join('') || `<p class="tenue">${i18n('Ninguna capa con ese nombre.')}</p>`;
    $$('#n-lista input').forEach(i => { i.onchange = () => { puestasI = i.checked ? [...puestasI, i.value] : puestasI.filter(x => x !== i.value); guardado.poner('inegi', puestasI); ponerINEGI(i.value, i.checked); }; });
  };
  $('#n-filtro').oninput = ev => { filtroI = ev.target.value; if (capasI) pintar(); };
  if (capasI) pintar(); else api('inegi').then(c => { capasI = c; if ($('#n-lista')) pintar(); }).catch(e => { $('#n-lista').innerHTML = `<p class="tenue">${i18n('El INEGI no respondió: {0}', esc(e.message))}</p>`; });
}

/* ============================================================ resultados */
let filtroR = '';
async function vistaResultados() {
  const d = $('#p-resultados'), r = await conAviso(() => api('resultados'));
  if (!r) return;
  const tot = r.reduce((s, c) => s + c.productos.length, 0);
  if (r.some(c => c.productos.some(p => p.vista && !p.mini)) && !vistaResultados.pidio) { vistaResultados.pidio = true; api('miniaturas', {}).then(m => { if (m.nuevas && panelIzq === 'resultados') vistaResultados(); }).catch(() => null); }
  d.innerHTML = `<h2>${i18n('Resultados')}</h2><p class="guia">${i18n('Cada área tiene su carpeta:')} <b>1_graphics</b> ${i18n('con las imágenes limpias,')} <b>2_sheets</b> ${i18n('con las mismas en formato técnico y')} <b>3_data</b> ${i18n('para QGIS.')}</p>
    ${tot ? `<input type="search" id="r-filtro" placeholder="${i18n('Filtrar por mapa, área o fecha')}" aria-label="${i18n('Filtrar resultados')}">` : `<p class="tenue">${i18n('Aquí aparecerán los mapas que generes.')}</p>`}<div id="r-lista"></div><div class="fila" style="margin-top:16px"><button class="btn" id="r-abrir">${i18n('Abrir carpeta de resultados')}</button></div>`;
  $('#r-abrir').onclick = () => abrirRuta('');
  if (!tot) return;
  const nombre = areaActual()?.nombre, orden = r.filter(c => c.productos.length).sort((a, b) => (b.carpeta === nombre) - (a.carpeta === nombre) || b.productos[0].generado.localeCompare(a.productos[0].generado));
  const pintar = () => {
    const q = sinAcento(filtroR);
    $('#r-lista').innerHTML = orden.map((c, i) => { const p = c.productos.map((x, j) => [x, j]).filter(([x]) => !q || sinAcento(`${x.titulo} ${c.carpeta} ${x.generado} ${x.fecha_toma}`).includes(q)); return p.length ? `<div class="grupo"><h3>${esc(c.carpeta)}</h3><button class="enlace" data-car="${i}">${i18n('Abrir carpeta')}</button></div>${p.map(([x, j]) => `<div class="res">${x.mini ? `<img loading="lazy" decoding="async" src="${urlRes(c.carpeta, x.mini)}" data-v="${i},${j}" alt="">` : '<img alt="">'}<div><b>${esc(x.titulo)}</b><p>${esc(x.generado)}, ${NUM(x.res, 2)} m/px${x.fecha_toma ? i18n(', toma {0}', esc(x.fecha_toma)) : ''}</p><div class="acciones">${x.vista ? `<button class="enlace" data-v="${i},${j}">${i18n('Lámina')}</button><button class="enlace" data-g="${i},${j}">${i18n('Gráfico')}</button>` : ''}${x.esquinas ? `<button class="enlace" data-m="${i},${j}">${i18n('En el mapa')}</button>` : ''}<button class="enlace" data-n="${i},${j}">${i18n('Cifras')}</button></div></div></div>`).join('')}` : ''; }).join('') || `<p class="tenue" style="margin-top:14px">${i18n('Nada con ese texto.')}</p>`;
    const de = s => { const [i, j] = s.split(',').map(Number); return [orden[i].carpeta, orden[i].productos[j]]; };
    $$('[data-car]').forEach(b => { b.onclick = () => abrirRuta(orden[b.dataset.car].carpeta); });
    $$('#r-lista [data-v]').forEach(b => { b.onclick = () => verImagen(...de(b.dataset.v), '2_sheets'); });
    $$('#r-lista [data-g]').forEach(b => { b.onclick = () => verImagen(...de(b.dataset.g), '1_graphics'); });
    $$('#r-lista [data-m]').forEach(b => { b.onclick = () => { const [c, x] = de(b.dataset.m); encimar(x, c); encuadrar(x.caja); avisar(i18n('En el mapa. La opacidad se ajusta en Capas.')); }; });
    $$('#r-lista [data-n]').forEach(b => { b.onclick = () => { const [, x] = de(b.dataset.n); dialogo(x.titulo, `<p class="tenue">${esc(x.texto)}</p><dl class="datos" style="margin-top:12px;max-height:44vh;overflow:auto">${Object.entries(x.stats).map(([k, v]) => `<dt>${esc(k)}</dt><dd class="mono">${typeof v === 'number' ? NUM(v, 3) : esc(v)}</dd>`).join('')}</dl>`, [[i18n('Cerrar'), 'no', 'primario']]); }; });
  };
  $('#r-filtro').value = filtroR; $('#r-filtro').oninput = ev => { filtroR = ev.target.value; pintar(); }; pintar();
}
function verImagen(carpeta, x, cual) {
  const ruta = `${cual}/${x.nombre}.png`;
  if (x.px[0] * x.px[1] > 90e6) { abrirRuta(`${carpeta}/${ruta}`); return; }
  ocupado(i18n('Abriendo la imagen'), async () => { const i = new Image(); i.src = urlRes(carpeta, ruta); await i.decode().catch(() => { throw new Error(i18n('No pude abrir la imagen. Búscala en la carpeta de resultados.')); }); visor(i, x.titulo, i.naturalWidth); });
}

/* Fotos del sitio: se guardan también en sus dos carpetas gemelas. */
async function accionLamina(l, que) {
  if (que === 'x') { E.laminas = E.laminas.filter(x => x !== l); return; }
  if (que === 'ver') { visor(copiaMarcada(l.sinMarco), l.titulo); return; }
  const base = nombreLamina(l, 'png'), carpeta = i18n('Sitio {0}, {1}', l.centro.lat.toFixed(5), l.centro.lon.toFixed(5)), limpia = async () => pngConMetadatos(await canvasBlob(l.sinMarco || l.canvas), l);
  if (que === 'png') {
    const ok = await ocupado(i18n('Guardando el gráfico y la lámina'), async () => { await guardarArchivo(base, await limpia(), 'image/png', { carpeta, grupo: '1_graphics', callado: true }); await guardarArchivo(base, await pngHoja(l), 'image/png', { carpeta, grupo: '2_sheets', callado: true }); return true; });
    if (ok && await dialogo(i18n('Guardado'), `<p>${i18n('El gráfico quedó en 1_graphics y la lámina técnica en 2_sheets.')}</p>`, [[i18n('Cerrar'), 'no'], [i18n('Abrir carpeta'), 'si', 'primario']]) === 'si') abrirRuta(carpeta);
  }
  if (que === 'geo') {
    const c = l.sinMarco || l.canvas, { pgw, prj } = georeferencia(l, c.width, c.height), b = base.replace(/\.png$/, '');
    await conAviso(async () => guardarArchivo(b + '_qgis.zip', zip([[base, new Uint8Array(await (await limpia()).arrayBuffer())], [b + '.pgw', pgw], [b + '.prj', prj]], 'application/zip'), 'application/zip', { carpeta, grupo: '3_data' }));
  }
}

/* ============================================================ ajustes */
function ponerTema(t) { document.documentElement.dataset.tema = t; guardado.poner('tema', t); }
function vistaAjustes() {
  const d = $('#p-ajustes'), I = EST.infra;
  d.innerHTML = `<h2>${i18n('Ajustes')}</h2><h3>${i18n('Carpeta de resultados')}</h3><input type="text" id="j-carpeta" value="${esc(EST.resultados)}" aria-label="${i18n('Carpeta de resultados')}"><div class="fila"><button class="btn" id="j-guardar">${i18n('Guardar carpeta')}</button><button class="btn" id="j-abrir">${i18n('Abrir')}</button></div><p class="nota">${i18n('Quedan {0} GB libres en ese disco.', NUM(EST.libre_gb))}</p>
    <h3>${i18n('Apariencia')}</h3><label class="chk"><input type="radio" name="tema" value="papel" ${document.documentElement.dataset.tema !== 'noche' ? 'checked' : ''}>${i18n('Papel')}</label><label class="chk"><input type="radio" name="tema" value="noche" ${document.documentElement.dataset.tema === 'noche' ? 'checked' : ''}>${i18n('Noche')}</label>
    <h3>${i18n('Trabajos largos')}</h3><label class="campo">${i18n('Animación mientras se calcula')}<select id="j-anim">${[['auto', i18n('Automática: se ajusta a tu gráfica')], ['alta', i18n('Alta')], ['ligera', i18n('Ligera')], ['no', i18n('Apagada')]].map(([k, n]) => `<option value="${k}" ${guardado.leer('animacion', 'auto') === k ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
    <label class="chk"><input type="checkbox" id="j-despierta" ${EST.config.despierta !== 'no' ? 'checked' : ''}>${i18n('No dejar que la computadora se suspenda mientras trabaja')}</label><label class="chk"><input type="checkbox" id="j-avisar" ${EST.config.avisar !== 'no' ? 'checked' : ''}>${i18n('Avisar con una notificación al terminar')}</label>
    <h3>${i18n('Idioma')}</h3><select id="j-idioma" aria-label="${i18n('Idioma')}">${Object.entries(EST.idiomas).map(([k, n]) => `<option value="${k}" ${k === IDIOMA ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select>
    <h3>${i18n('Claves API')}</h3><p class="nota">${i18n('Cada persona usa la suya. Se guarda cifrada en el llavero de tu sistema: no va en los ajustes, los registros, los mapas ni el código.')}</p>
    ${EST.claves.map(c => `<div class="clave-api" data-k="${c.clave}"><p><b>${esc(c.nombre)}</b><br><span class="tenue">${esc(c.para)}</span></p>${c.puesta ? `<p class="nota">${esc(c.donde)}</p>` : `<input type="password" autocomplete="off" spellcheck="false" placeholder="${i18n('Pegar la clave')}" aria-label="${esc(i18n('Clave de {0}', c.nombre))}">`}
      <div class="fila">${c.puesta ? `<button class="btn" data-x="probar">${i18n('Probar')}</button>${c.fija ? '' : `<button class="btn" data-x="borrar">${i18n('Borrar')}</button>`}` : `<button class="btn" data-x="guardar">${i18n('Guardar')}</button><a class="enlace" href="${esc(c.pagina)}" target="_blank" rel="noopener">${i18n('Consigue una gratis')}</a>`}</div></div>`).join('')}
    <h3>${i18n('Base de infraestructura')}</h3><p>${I.lista ? i18n('{0} elementos, corte del {1}.', NUM(I.total), esc(I.corte)) : i18n('Todavía no se ha creado.')}</p><div class="fila"><button class="btn" id="j-infra">${I.lista ? i18n('Actualizar base') : i18n('Crear base')}</button></div>
    <h3>${i18n('Acerca de')}</h3><p>GeoMapLab ${esc(EST.version)}. <a class="enlace" href="${WEB}" target="_blank" rel="noopener">Integrity Research Program</a></p><p class="nota">${i18n('Tierra de la animación: NASA GIBS, con Blue Marble, VIIRS y Black Marble. Satélites modelados en Blender para GeoMapLab. Órbitas: CelesTrak.')}</p>`;
  $('#j-guardar').onclick = () => conAviso(async () => { await api('config', { resultados: $('#j-carpeta').value }); await cargarEstado(); avisar(i18n('Carpeta guardada.')); vistaAjustes(); });
  $('#j-anim').onchange = ev => guardado.poner('animacion', ev.target.value);
  for (const k of ['despierta', 'avisar']) $('#j-' + k).onchange = ev => conAviso(async () => { EST.config = (await api('config', { [k]: ev.target.checked ? 'si' : 'no' })).config; });
  $('#j-idioma').onchange = ev => conAviso(async () => { await api('config', { idioma: ev.target.value }); location.reload(); });
  $$('.clave-api [data-x]', d).forEach(b => { b.onclick = () => conAviso(async () => {
    const caja = b.closest('.clave-api'), proveedor = caja.dataset.k, x = b.dataset.x;
    if (x === 'probar') { await api('claves/probar', { proveedor }); return avisar(i18n('La clave funciona.')); }
    const campo = $('input', caja), valor = campo ? campo.value : '';
    if (campo) campo.value = '';                                      // no se queda en la página
    EST.claves = await api('claves/' + x, x === 'guardar' ? { proveedor, valor } : { proveedor });
    avisar(i18n(x === 'guardar' ? 'Clave guardada.' : 'Clave borrada.')); vistaAjustes(); if (EST.catalogo.length) vistaGenerar();
  }); });
  $('#j-abrir').onclick = () => abrirRuta('');
  $$('[name=tema]', d).forEach(r => { r.onchange = () => ponerTema(r.value); });
  $('#j-infra').onclick = async () => { if (I.lista && await dialogo(i18n('Actualizar la base'), `<p>${i18n('Se descargan otra vez unos 650 MB y tarda varios minutos. Puedes seguir usando la base actual mientras tanto.')}</p>`, [[i18n('Cancelar'), 'no'], [i18n('Actualizar'), 'si', 'primario']]) !== 'si') return; conAviso(async () => seguir(await api('infra/crear', { actualizar: I.lista }), true)); };
}

/* ============================================================ arranque */
const PANELES = window.PANELES = { areas: vistaAreas, generar: vistaGenerar, infra: vistaInfra, capas: vistaCapas, resultados: vistaResultados, ajustes: vistaAjustes };
const cargarEstado = async () => { EST = await api('estado'); $('#version').textContent = EST.version; document.title = `GeoMapLab ${EST.version}`; if (EST.aviso) avisar(EST.aviso); };
$('#splash-mark').setAttribute('d', LOGO);
$$('.mark').forEach(p => p.setAttribute('d', LOGO));
ponerTema(guardado.leer('tema', 'papel'));
/* Al abrir, un tropiezo de un momento no debe dejar la ventana vacía. */
async function insistir(f, veces = 4) { for (let i = 1; ; i++) { try { return await f(); } catch (e) { if (i >= veces) throw e; await new Promise(r => setTimeout(r, 600 * i)); } } }
setInterval(() => fetch('/api/latido').catch(() => null), 10000);
(async () => {
  const minimo = new Promise(r => setTimeout(r, 1700));
  sessionStorage.removeItem('recarga');
  try { await insistir(async () => { await cargarEstado(); await cargarAreas(); }); } catch (e) { avisar(i18n('No hay conexión con el motor de GeoMapLab. Cierra la ventana y vuelve a abrirla.')); console.error(e); }
  vistaCielo(); pintarPines(); pintarRecientes(); abrirIzq('areas');
  irA(E.punto.lat, E.punto.lon, E.punto.nombre, false);
  listoMapa.then(() => { if (baseActual !== 'esri') ponerBase(baseActual); puestasI.forEach(n => ponerINEGI(n, true)); refrescarInfra(); });
  const t = await api('trabajo').catch(() => null);
  if (t?.estado === 'activo') seguir(t, true); else setTimeout(ofrecerLote, 900);
  await minimo;
  $('#splash').classList.add('fuera'); setTimeout(() => $('#splash').remove(), 600);
})();
