'use strict';
/* Lámina científica: la imagen a resolución completa, con marco de coordenadas, título, leyenda,
   descripción, ficha técnica, escala, norte y créditos. Es lo que se guarda y lo que va en el .zip. */
const HOJA_MIN = 2400;                 // las imágenes chicas se amplían (sin suavizar) hasta este ancho
const PRJ_4326 = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]';
const PRJ_3857 = 'PROJCS["WGS 84 / Pseudo-Mercator",GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Mercator_1SP"],PARAMETER["central_meridian",0],PARAMETER["scale_factor",1],PARAMETER["false_easting",0],PARAMETER["false_northing",0],UNIT["metre",1],AXIS["X",EAST],AXIS["Y",NORTH],EXTENSION["PROJ4","+proj=merc +a=6378137 +b=6378137 +lat_ts=0 +lon_0=0 +x_0=0 +y_0=0 +k=1 +units=m +nadgrids=@null +wktext +no_defs"]]';
const esMercator = l => l.clave === 'mosaico' || l.clave === 'foto_esri';

/* Archivo de mundo (.pgw) y proyección (.prj) para abrir la imagen de datos en QGIS o ArcGIS. */
function georeferencia(l, ancho, alto) {
  const r = l.r;
  if (esMercator(l)) {
    const R = 6378137, X = g => R * rad(g), Y = g => R * Math.log(Math.tan(Math.PI / 4 + rad(g) / 2));
    const px = (X(r.este) - X(r.oeste)) / ancho, py = (Y(r.norte) - Y(r.sur)) / alto;
    return { pgw: [px, 0, 0, -py, X(r.oeste) + px / 2, Y(r.norte) - py / 2].join('\n'), prj: PRJ_3857 };
  }
  const px = (r.este - r.oeste) / ancho, py = (r.norte - r.sur) / alto;
  return { pgw: [px, 0, 0, -py, r.oeste + px / 2, r.norte - py / 2].join('\n'), prj: PRJ_4326 };
}

function _lineas(x, texto, ancho) {
  const salida = [];
  for (const parrafo of String(texto).split('\n')) {
    let linea = '';
    for (const palabra of parrafo.split(/\s+/).filter(Boolean)) {
      const prueba = linea ? linea + ' ' + palabra : palabra;
      if (x.measureText(prueba).width > ancho && linea) { salida.push(linea); linea = palabra; } else linea = prueba;
    }
    salida.push(linea);
  }
  return salida;
}
const _gradoTexto = (v, eje, dec) => `${Math.abs(v).toFixed(dec)}° ${eje === 'lat' ? (v >= 0 ? 'N' : 'S') : (v >= 0 ? 'E' : i18n('O'))}`;
function _pasoGrados(span) {
  for (const p of [.0002, .0005, .001, .002, .0025, .005, .01, .02, .025, .05, .1, .2, .25, .5, 1, 2, 5]) if (span / p <= 5) return p;
  return 10;
}
const _decimales = p => Math.max(0, Math.ceil(-Math.log10(p) - 1e-9) + (String(p).includes('25') ? 1 : 0));
function _pasoMetros(total) {
  for (const m of [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000]) if (m * 4 >= total * .22) return m;
  return 100000;
}

async function hojaCientifica(l) {
  await Promise.all(['600 20px Titulos', '800 20px Titulos', '400 20px Texto', '600 20px Texto', '400 20px Mono'].map(f => document.fonts.load(f).catch(() => null)));
  const fuente = l.sinMarco || l.canvas;
  const f = Math.max(1, Math.ceil(HOJA_MIN / fuente.width));
  const W = fuente.width * f, H = fuente.height * f;
  const u = Math.max(24, W / 140);
  const geo = !!l.r && l.clave !== 'perfil';
  const ml = geo ? 10 * u : 4 * u, mr = ml, mt = 16 * u;
  const ancho = Math.round(ml + W + mr);
  const tinta = '#101210', tenue = '#5b6058', acento = '#1f4b35', linea = 'rgba(16,18,16,.18)';
  const F = { titulo: `800 ${4.4 * u}px Titulos`, sub: `400 ${1.6 * u}px Texto`, cab: `600 ${1.55 * u}px Titulos`, txt: `400 ${1.28 * u}px Texto`, txtB: `600 ${1.28 * u}px Texto`, mono: `400 ${1.12 * u}px Mono`, chico: `400 ${1.05 * u}px Texto` };

  // --- bloque inferior: se mide primero para saber la altura total
  const medidor = document.createElement('canvas').getContext('2d');
  const gap = 3 * u, colL = W * .27, colD = W * .35, colF = W - colL - colD - 2 * gap;
  const desc = (medidor.font = F.txt, _lineas(medidor, l.texto || '', colD));
  const c0 = l.centro || { lat: l.r?.lat ?? 0, lon: l.r?.lon ?? 0 };
  const fuentes = (l.fuentes || []).map(k => FUENTES[k] || [k, '']);
  const ficha = [
    [i18n('Función'), l.titulo.includes('(') ? l.titulo : `${l.titulo} (${CODIGOS[l.clave] || l.clave})`],
    [i18n('Fuente'), fuentes.map(x => x[0]).join('; ') || '—'],
    [i18n('Licencia'), fuentes.map(x => x[1]).join('; ') || '—'],
    [i18n('Fecha de toma'), l.fechaToma || i18n('la fuente no la publica')],
    [i18n('Generado'), l.fechaGen || hoy()],
    [i18n('Centro'), `${c0.lat.toFixed(6)}, ${c0.lon.toFixed(6)}`],
    ...(l.r ? [[i18n('Zona'), `${(+l.r.ancho_km.toFixed(3))} × ${(+l.r.alto_km.toFixed(3))} km`]] : []),
    ...(l.resolucion ? [[i18n('Resolución'), i18n('{0} m por píxel sobre el terreno', (+l.resolucion).toFixed(l.resolucion < 10 ? 3 : 1))]] : []),
    [i18n('Imagen de datos'), `${fuente.width.toLocaleString(LOC)} × ${fuente.height.toLocaleString(LOC)} px${f > 1 ? ` ${i18n('(aquí ampliada ×{0})', f)}` : ''}`],
    ...(geo ? [[i18n('Referencia'), esMercator(l) ? i18n('WGS 84 / Pseudo-Mercator (EPSG:3857); retícula en grados') : i18n('WGS 84, latitud y longitud (EPSG:4326)')]] : []),
    [i18n('Programa'), `GeoMapLab ${VERSION_APP}`],
  ];
  medidor.font = F.txt;
  const etiquetaAncho = colF * .34, valorAncho = colF - etiquetaAncho - u;
  const fichaLineas = ficha.map(([k, v]) => [k, _lineas(medidor, v, valorAncho)]);
  const altoFicha = 2.6 * u + fichaLineas.reduce((s, [, ls]) => s + ls.length * 1.75 * u + .7 * u, 0);
  const bloques = l.leyenda || [];
  const altoLeyenda = 2.6 * u + bloques.reduce((s, b) => s + (b.tipo === 'continua' ? 7.5 * u : (b.items.length * 2.3 * u + 1.2 * u)), 0) + (bloques.length ? 0 : 2 * u);
  const altoDesc = 2.6 * u + desc.length * 1.8 * u;
  const yBloque = mt + H + (geo ? 6 * u : 3 * u);
  const altoBloque = Math.max(altoFicha, altoLeyenda, altoDesc);
  const alto = Math.round(yBloque + altoBloque + 3 * u + (geo ? 9 * u : 5 * u) + 3 * u);

  const c = document.createElement('canvas'); c.width = ancho; c.height = alto;
  const x = c.getContext('2d');
  x.fillStyle = '#fff'; x.fillRect(0, 0, ancho, alto);
  x.textBaseline = 'alphabetic';

  // --- encabezado
  x.fillStyle = tinta; x.font = F.titulo; x.fillText(l.titulo, ml, 6.6 * u);
  x.fillStyle = tenue; x.font = F.sub;
  x.fillText(`${_gradoTexto(c0.lat, 'lat', 5)}, ${_gradoTexto(c0.lon, 'lon', 5)}${l.r ? ` ${i18n('· zona de {0} km', +Math.max(l.r.ancho_km, l.r.alto_km).toFixed(2))}` : ''} · ${l.fechaToma ? `${i18n('toma del')} ` + l.fechaToma : `${i18n('generado el')} ` + (l.fechaGen || hoy())}`, ml, 9.4 * u);
  const marca = new Path2D(LOGO), ml2 = ancho - mr;
  x.save(); x.translate(ml2 - 15 * u, 2.6 * u); x.scale(7 * u / 580.9, 7 * u / 580.9); x.fillStyle = tinta; x.fill(marca); x.restore();
  x.textAlign = 'right';
  x.fillStyle = tinta; x.font = `600 ${2.1 * u}px Titulos`; x.fillText('INTEGRITY', ml2, 4.9 * u);
  x.fillStyle = acento; x.font = `600 ${1.15 * u}px Titulos`; x.fillText('RESEARCH PROGRAM', ml2, 6.6 * u);
  x.fillStyle = tenue; x.font = F.mono; x.fillText(`GeoMapLab ${VERSION_APP}`, ml2, 8.6 * u);
  x.textAlign = 'left';
  x.fillStyle = acento; x.fillRect(ml, 11.2 * u, ancho - ml - mr, .28 * u);

  // --- imagen y marco
  x.imageSmoothingEnabled = f === 1;
  x.drawImage(fuente, ml, mt, W, H);
  x.imageSmoothingEnabled = true;
  x.strokeStyle = tinta; x.lineWidth = .14 * u; x.strokeRect(ml, mt, W, H);
  if (geo) {
    const r = l.r, my = g => Math.log(Math.tan(Math.PI / 4 + rad(g) / 2));
    const px = lon => ml + (lon - r.oeste) / (r.este - r.oeste) * W;
    const py = esMercator(l) ? lat => mt + (my(r.norte) - my(lat)) / (my(r.norte) - my(r.sur)) * H : lat => mt + (r.norte - lat) / (r.norte - r.sur) * H;
    const pLon = _pasoGrados(r.este - r.oeste), pLat = _pasoGrados(r.norte - r.sur);
    const lons = [], lats = [];
    for (let v = Math.ceil(r.oeste / pLon) * pLon; v <= r.este + 1e-12; v += pLon) lons.push(+v.toFixed(8));
    for (let v = Math.ceil(r.sur / pLat) * pLat; v <= r.norte + 1e-12; v += pLat) lats.push(+v.toFixed(8));
    x.lineWidth = .12 * u; x.strokeStyle = tinta;
    for (const v of lons) for (const [y0, y1] of [[mt, mt - u], [mt + H, mt + H + u]]) { x.beginPath(); x.moveTo(px(v), y0); x.lineTo(px(v), y1); x.stroke(); }
    for (const v of lats) for (const [x0, x1] of [[ml, ml - u], [ml + W, ml + W + u]]) { x.beginPath(); x.moveTo(x0, py(v)); x.lineTo(x1, py(v)); x.stroke(); }
    // cruces de la retícula dentro de la imagen
    const s = .9 * u;
    for (const lo of lons) for (const la of lats) {
      for (const [col, ancho2] of [['rgba(0,0,0,.55)', .32 * u], ['rgba(255,255,255,.95)', .13 * u]]) {
        x.strokeStyle = col; x.lineWidth = ancho2; x.beginPath();
        x.moveTo(px(lo) - s, py(la)); x.lineTo(px(lo) + s, py(la)); x.moveTo(px(lo), py(la) - s); x.lineTo(px(lo), py(la) + s); x.stroke();
      }
    }
    x.fillStyle = tinta; x.font = F.mono;
    const dLon = _decimales(pLon), dLat = _decimales(pLat);
    x.textAlign = 'center';
    for (const v of lons) { x.fillText(_gradoTexto(v, 'lon', dLon), px(v), mt + H + 2.6 * u); x.fillText(_gradoTexto(v, 'lon', dLon), px(v), mt - 1.5 * u); }
    x.textAlign = 'right';
    for (const v of lats) x.fillText(_gradoTexto(v, 'lat', dLat), ml - 1.5 * u, py(v) + .4 * u);
    x.textAlign = 'left';
    for (const v of lats) x.fillText(_gradoTexto(v, 'lat', dLat), ml + W + 1.5 * u, py(v) + .4 * u);
  }

  // --- columnas: leyenda, descripción, ficha técnica
  const cab = (t, cx, cy, w) => { x.fillStyle = acento; x.font = F.cab; x.fillText(t.toUpperCase(), cx, cy); x.fillStyle = linea; x.fillRect(cx, cy + .7 * u, w, .1 * u); };
  let cx = ml, cy = yBloque + 1.6 * u;
  cab(i18n('Leyenda'), cx, cy, colL);
  let yl = cy + 2.8 * u;
  if (!bloques.length) { x.fillStyle = tenue; x.font = F.txt; x.fillText(i18n('Color natural, sin escala de valores.'), cx, yl); }
  for (const b of bloques) {
    if (b.tipo === 'continua') {
      x.fillStyle = tinta; x.font = F.txtB; x.fillText(b.nombre + (b.unidad ? ` (${b.unidad})` : ''), cx, yl);
      const by = yl + 1.1 * u, bh = 1.7 * u, g = x.createLinearGradient(cx, 0, cx + colL, 0);
      for (let i = 0; i <= 20; i++) { const [r0, g0, b0] = color(b.paleta, i / 20); g.addColorStop(i / 20, `rgb(${r0},${g0},${b0})`); }
      x.fillStyle = g; x.fillRect(cx, by, colL, bh); x.strokeStyle = tinta; x.lineWidth = .08 * u; x.strokeRect(cx, by, colL, bh);
      x.font = F.mono; x.fillStyle = tinta;
      const dec = b.decimales ?? 2;
      for (let i = 0; i <= 4; i++) {
        const tx = cx + colL * i / 4, v = b.rango[0] + (b.rango[1] - b.rango[0]) * i / 4;
        x.fillRect(tx - .04 * u, by + bh, .08 * u, .6 * u);
        x.textAlign = i === 0 ? 'left' : i === 4 ? 'right' : 'center';
        x.fillText(v.toFixed(dec), tx, by + bh + 2 * u);
      }
      x.textAlign = 'left';
      if (b.nota) { x.fillStyle = tenue; x.font = F.chico; x.fillText(b.nota, cx, by + bh + 3.9 * u); }
      yl += 7.5 * u;
    } else {
      for (const [col, texto, forma] of b.items) {
        x.fillStyle = col; x.strokeStyle = col;
        if (forma === 'linea') { x.lineWidth = .35 * u; x.beginPath(); x.moveTo(cx, yl - .45 * u); x.lineTo(cx + 2.4 * u, yl - .45 * u); x.stroke(); }
        else { x.fillRect(cx, yl - 1.2 * u, 2.4 * u, 1.5 * u); x.strokeStyle = 'rgba(0,0,0,.35)'; x.lineWidth = .06 * u; x.strokeRect(cx, yl - 1.2 * u, 2.4 * u, 1.5 * u); }
        x.fillStyle = tinta; x.font = F.txt; x.fillText(texto, cx + 3.2 * u, yl);
        yl += 2.3 * u;
      }
      yl += 1.2 * u;
    }
  }
  cx = ml + colL + gap;
  cab(i18n('Descripción'), cx, cy, colD);
  x.fillStyle = tinta; x.font = F.txt;
  desc.forEach((t, i) => x.fillText(t, cx, cy + 2.8 * u + i * 1.8 * u));
  cx = ml + colL + colD + 2 * gap;
  cab(i18n('Ficha técnica'), cx, cy, colF);
  let yf = cy + 2.8 * u;
  for (const [k, ls] of fichaLineas) {
    x.fillStyle = tenue; x.font = F.chico; x.fillText(k, cx, yf);
    x.fillStyle = tinta; x.font = F.txt; ls.forEach((t, i) => x.fillText(t, cx + etiquetaAncho + u, yf + i * 1.75 * u));
    yf += ls.length * 1.75 * u + .7 * u;
  }

  // --- escala, norte y créditos
  const yPie = yBloque + altoBloque + 3 * u;
  x.fillStyle = linea; x.fillRect(ml, yPie - 1.5 * u, ancho - ml - mr, .1 * u);
  if (geo) {
    const mpp = l.r.ancho_km * 1000 / W, paso = _pasoMetros(l.r.ancho_km * 1000), seg = paso / mpp, by = yPie + 1.2 * u;
    for (let i = 0; i < 4; i++) { x.fillStyle = i % 2 ? '#fff' : tinta; x.fillRect(ml + i * seg, by, seg, 1.1 * u); }
    x.strokeStyle = tinta; x.lineWidth = .1 * u; x.strokeRect(ml, by, seg * 4, 1.1 * u);
    x.fillStyle = tinta; x.font = F.mono; x.textAlign = 'center';
    const et = m => m >= 1000 ? i18n('{0} km', +(m / 1000).toFixed(2)) : `${m} m`;
    for (let i = 0; i <= 4; i += 2) x.fillText(i ? et(paso * i) : '0', ml + i * seg, by + 3.2 * u);
    x.textAlign = 'left';
    // norte
    const nx = ml + seg * 4 + 5 * u, ny = yPie + .2 * u;
    x.beginPath(); x.moveTo(nx, ny); x.lineTo(nx + 1.3 * u, ny + 3.8 * u); x.lineTo(nx, ny + 3 * u); x.closePath(); x.fillStyle = tinta; x.fill();
    x.beginPath(); x.moveTo(nx, ny); x.lineTo(nx - 1.3 * u, ny + 3.8 * u); x.lineTo(nx, ny + 3 * u); x.closePath(); x.strokeStyle = tinta; x.lineWidth = .1 * u; x.stroke();
    x.font = `600 ${1.5 * u}px Titulos`; x.textAlign = 'center'; x.fillText('N', nx, ny + 5.6 * u); x.textAlign = 'left';
  }
  x.textAlign = 'right'; x.fillStyle = tenue; x.font = F.chico;
  const credito = fuentes.length ? `${i18n('Datos:')} ` + fuentes.map(z => z[0]).join(', ') + '.' : '';
  x.fillText(credito, ancho - mr, yPie + 1.9 * u);
  x.fillText(`Integrity Research Program · ${WEB.replace(/^https?:\/\//, '').replace(/\/$/, '')}`, ancho - mr, yPie + 3.7 * u);
  x.fillText(nombreLamina(l, 'png'), ancho - mr, yPie + 5.5 * u);
  x.textAlign = 'left';
  return c;
}

/* PNG de la lámina científica con metadatos. Libera el lienzo grande al terminar. */
async function pngHoja(l) {
  const c = await hojaCientifica(l);
  try { return await pngConMetadatos(await canvasBlob(c), l); }
  finally { c.width = c.height = 0; }
}
