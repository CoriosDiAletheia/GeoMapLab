"""Cambios puntuales a la página de escritorio. Cada uno debe encontrar su texto exactamente una vez; si no, build.py se detiene."""
SVG = '<svg class="ic" viewBox="0 0 24 24">'
CAMBIOS = {
    'index.html': [
        ('<meta name="viewport" content="width=device-width,initial-scale=1">', '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">\n<meta name="color-scheme" content="light dark">'),
        ('<link rel="stylesheet" href="css/escritorio.css">', '<link rel="stylesheet" href="css/escritorio.css">\n<link rel="stylesheet" href="css/movil.css">'),
        ('placeholder="Lugar, coordenadas o enlace de Google Maps"', 'placeholder="Lugar o coordenadas" enterkeyhint="search"'),
        ('<section id="izq" class="panel"', '<section id="izq" class="panel cerrado"'),
        ('  <div id="lectura"', f'''  <div id="m-botones">
    <button id="m-yo" aria-pressed="false" aria-label="Mi ubicación">{SVG}<circle cx="12" cy="12" r="3.500"/><circle cx="12" cy="12" r="7.500"/><path d="M12 1.500v3M12 19.500v3M1.500 12h3M19.500 12h3"/></svg></button>
    <button id="m-3d" aria-pressed="true" aria-label="Vista 3D">3D</button>
    <button id="m-norte" aria-label="Girar al norte">{SVG}<path d="m12 3 4 9H8z" fill="currentColor"/><path d="m12 21 4-9H8z"/></svg></button>
    <button id="m-sitio" aria-label="Ficha del punto">{SVG}<path d="M12 21s7-6.500 7-11.500a7 7 0 0 0-14 0C5 14.500 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.500"/></svg></button>
  </div>
  <section id="archivos" hidden><header><button class="a-atras" aria-label="Volver">{SVG}<path d="M15 5l-7 7 7 7"/></svg></button><b class="a-titulo"></b><button class="a-cerrar">Cerrar</button></header><div class="a-cuerpo"></div></section>
  <div id="lectura"'''),
        ('<button class="btn" id="dibujo-atras">', '<button class="btn" id="dibujo-gps">Usar mi ubicación</button><button class="btn" id="dibujo-atras">'),
        ('<script src="/idioma.js"></script>', '''<script>
  // el idioma elegido, o el del teléfono
  document.write('<script src="idioma.' + (localStorage.getItem('idioma') || (/^es/i.test(navigator.language) ? 'es' : 'en')) + '.js"><\\/script>');
</script>
<script src="js/nativo.js"></script>'''),
        ('<script src="js/core.js"></script>', '<script src="js/core.js"></script>\n<script src="js/puente.js"></script>'),
        ('<script src="js/paneles.js"></script>', '<script src="js/paneles.js"></script>\n<script src="js/movil.js"></script>'),
    ],
    'js/orbita-motor.js': [
        ("18, H * vis + 4, { tam: 8.5, col: 'rgba(207,233,217,.38)', max: W * .7 }", "18, H * vis + (W < 600 ? -9 : 4), { tam: 8.5, col: 'rgba(207,233,217,.38)', max: W < 600 ? W - 36 : W * .7 }"),
        ("tam: 8.5, alin: 'right', col: 'rgba(207,233,217,.55)' }", "tam: 8.5, alin: 'right', col: 'rgba(207,233,217,.55)', max: W - 36 }"),
        ("EN ESTA COMPUTADORA · SOL", "HORA LOCAL · SOL"),
        ("Procesando en esta computadora…", "Procesando en este teléfono…"),
        ("dibujarLog(18, H * vis - 22, false", "dibujarLog(18, H * vis - (W < 600 ? 32 : 22), false"),
    ],
    'js/orbita.js': [("const p = el('busy-panel'), H = innerHeight,", "const p = el('busy-panel'), H = el('orbita').clientHeight || innerHeight,"), ("'/idioma.js'", '`idioma.${IDIOMA}.js`')],
    'js/core.js': [('async function api(ruta, cuerpo) {', 'async function _apiEscritorio(ruta, cuerpo) {'), ('async function guardarArchivo(', 'async function _guardarEscritorio(')],
    'js/mapa.js': [
        ("const tapan = m => ({", "const tapan = m => (typeof Movil !== 'undefined' && Movil.tapan(m)) || ({"),
        ("poligono: i18n('Marca los vértices. Doble clic para cerrar.')", "poligono: i18n('Marca los vértices con el dedo y pulsa Terminar.')"),
        ("corredor: i18n('Marca la línea de la franja. Doble clic para terminar.')", "corredor: i18n('Marca la línea de la franja y pulsa Terminar.')"),
        ("rectangulo: i18n('Marca dos esquinas opuestas.')", "rectangulo: i18n('Toca dos esquinas opuestas.')"),
        ("circulo: i18n('Marca el centro y luego la orilla.')", "circulo: i18n('Toca el centro y luego la orilla.')"),
        ("txt = i18n('{0}. Doble clic para terminar.',", "txt = i18n('{0}. Pulsa Terminar al acabar.',"),
        ("const r = 5, f = map.queryRenderedFeatures", "const r = 14, f = map.queryRenderedFeatures"),
        ("function ubicacion() {", "function _ubicacionEscritorio() {"),
        ("map.on('mousemove', ev => { if (!D.tipo) map.getCanvas()", "map.on('nunca', ev => { if (!D.tipo) map.getCanvas()"),
        ("map.on('mousemove', ev => { if (D.tipo && D.pts.length)", "map.on('nunca', ev => { if (D.tipo && D.pts.length)"),
        ("map.on('mousemove', ev => { $('#lec-pos')", "map.on('nunca', ev => { $('#lec-pos')"),
        ("maxTileCacheSize: 60,", "maxTileCacheSize: 40, dragRotate: true, touchPitch: true, fadeDuration: 150,"),
    ],
    'js/telefono.js': [("i18n('Se guarda en esta computadora.')", "i18n('Se guarda en este teléfono.')")],
    'js/paneles.js': [
        ("setInterval(() => fetch('/api/latido').catch(() => null), 10000);\n", ''),
        ("const minimo = new Promise(r => setTimeout(r, 1700));", "const minimo = new Promise(r => setTimeout(r, 1300));"),
        ("Se quedan en esta computadora y salen", "Se quedan en este teléfono y salen"),
        ("""<h3>${i18n('Carpeta de resultados')}</h3><input type="text" id="j-carpeta" value="${esc(EST.resultados)}" aria-label="${i18n('Carpeta de resultados')}"><div class="fila"><button class="btn" id="j-guardar">${i18n('Guardar carpeta')}</button><button class="btn" id="j-abrir">${i18n('Abrir')}</button></div><p class="nota">${i18n('Quedan {0} GB libres en ese disco.', NUM(EST.libre_gb))}</p>""",
         """<h3>${i18n('Resultados')}</h3><p>${i18n('Los mapas se guardan en este teléfono. Quedan {0} GB libres.', NUM(EST.libre_gb))} ${i18n('En la app Archivos aparecen dentro de «GeoMapLab».')}</p><div class="fila"><button class="btn" id="j-abrir">${i18n('Ver archivos')}</button></div>"""),
        ("Se guarda cifrada en el llavero de tu sistema: no va en", "Se guarda cifrada en este teléfono: no va en"),
        ("""<p>${I.lista ? i18n('{0} elementos, corte del {1}.', NUM(I.total), esc(I.corte)) : i18n('Todavía no se ha creado.')}</p><div class="fila"><button class="btn" id="j-infra">${I.lista ? i18n('Actualizar base') : i18n('Crear base')}</button></div>""",
         """<p>${i18n('{0} elementos, corte del {1}. Viene con la app y funciona sin conexión.', NUM(I.total), esc(I.corte))}</p>"""),
        ("""<p>GeoMapLab ${esc(EST.version)}. <a""", """<p>GeoMapLab ${esc(EST.version)}. ${i18n('Es una edición para teléfono: hace los mismos mapas que la de escritorio, con un tamaño que cabe en la memoria del teléfono.')} <a"""),
        ("""  $('#j-guardar').onclick = () => conAviso(async () => { await api('config', { resultados: $('#j-carpeta').value }); await cargarEstado(); avisar(i18n('Carpeta guardada.')); vistaAjustes(); });\n""", ''),
        ('<p>${i18n(\'Hay que crear la base una vez: descarga unos 650 MB de OpenStreetMap y tarda varios minutos.\')}</p><div class="fila"><button class="btn primario" id="i-crear">${i18n(\'Crear base\')}</button></div>`;\n    $(\'#i-crear\').onclick = () => conAviso(async () => seguir(await api(\'infra/crear\', {}), true)); return;', "<p>${i18n('Esta edición ligera no incluye la base de infraestructura de México. Está en la edición completa.')}</p>`; return;"),
        ("  $('#j-infra').onclick = async", "  if (false) $('#j-infra').onclick = async"),
        ("""data-n="${i},${j}">${i18n('Cifras')}</button>""", """data-n="${i},${j}">${i18n('Cifras')}</button><button class="enlace" data-s="${i},${j}">${i18n('Compartir')}</button>"""),
        ("""    $$('#r-lista [data-n]')""", """    $$('#r-lista [data-s]').forEach(b => { b.onclick = () => { const [c, x] = de(b.dataset.s); Movil.compartir([`${c}/2_sheets/${x.nombre}.png`].filter(() => x.vista).concat(x.vista ? [] : x.archivos.map(q => `${c}/${q}`))); }; });\n    $$('#r-lista [data-n]')"""),
        ("vistaCielo(); pintarPines(); pintarRecientes(); abrirIzq('areas');", "vistaCielo(); pintarPines(); pintarRecientes(); if (!Movil.enHoja() || !E.areas.length) abrirIzq('areas');"),
    ],
}
