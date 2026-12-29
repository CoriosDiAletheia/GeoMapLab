'use strict';
/* La interfaz de escritorio, en un teléfono: hojas que suben desde abajo, ubicación, archivos y gestos. */
const Movil = (() => {
  const hoja = matchMedia('(orientation:portrait), (max-width:699px)');
  const enHoja = () => hoja.matches;
  /* ---------------------------------------------------------- hojas con tres alturas */
  const ALTOS = { medio: .52, alto: 1 };
  const alturaMax = () => innerHeight - $('#barra').getBoundingClientRect().bottom - $('#riel').offsetHeight - 10;
  const altura = k => Math.round(k === 'alto' ? alturaMax() : Math.min(alturaMax(), innerHeight * ALTOS.medio));
  function poner(p, k) { p.dataset.alto = k; p.style.setProperty('--alto', altura(k) + 'px'); }
  function preparar(p) {
    const asa = Object.assign(document.createElement('div'), { className: 'asa' }); asa.innerHTML = '<i></i>'; asa.setAttribute('aria-hidden', 'true'); p.prepend(asa); poner(p, 'medio');
    let y0 = 0, h0 = 0, h = 0, t0 = 0, mueve = false;
    const baja = ev => { if (!enHoja()) return; y0 = ev.clientY; h0 = h = p.offsetHeight; t0 = ev.timeStamp; mueve = true; p.classList.add('arrastra'); ev.currentTarget.setPointerCapture(ev.pointerId); };
    const va = ev => { if (!mueve) return; h = Math.max(60, Math.min(alturaMax(), h0 + y0 - ev.clientY)); p.style.setProperty('--alto', h + 'px'); };
    const sube = ev => {
      if (!mueve) return; mueve = false; p.classList.remove('arrastra');
      const v = (y0 - ev.clientY) / Math.max(1, ev.timeStamp - t0), quieto = Math.abs(ev.clientY - y0) < 6, m = altura('medio'), a = altura('alto');
      if (quieto) return poner(p, p.dataset.alto === 'medio' ? 'alto' : 'medio');
      if (v < -.5 && h < m * 1.05 || h < m * .6) { cerrar(p); return poner(p, 'medio'); }
      poner(p, v > .5 || v > -.5 && h > (m + a) / 2 ? 'alto' : 'medio');
    };
    asa.addEventListener('pointerdown', baja); asa.addEventListener('pointermove', va); asa.addEventListener('pointerup', sube); asa.addEventListener('pointercancel', sube);
  }
  const cerrar = p => { if (p.id === 'izq') { if (!izq.classList.contains('cerrado')) abrirIzq(panelIzq); } else cerrarDer(); };
  [izq, der].forEach(preparar);
  addEventListener('resize', () => [izq, der].forEach(p => poner(p, p.dataset.alto)));
  // en una pantalla chica solo cabe una hoja: al abrir una se cierra la otra
  new MutationObserver(() => { if (enHoja() && !der.classList.contains('cerrado') && !izq.classList.contains('cerrado')) { izq.classList.add('cerrado'); document.body.classList.remove('izq-abierto'); $$('#riel button').forEach(b => b.removeAttribute('aria-current')); } }).observe(der, { attributes: true, attributeFilter: ['class'] });
  $$('#riel button').forEach(b => b.addEventListener('click', () => { if (enHoja() && !der.classList.contains('cerrado')) cerrarDer(); }, true));

  // el centro del mapa es el centro de lo que se ve, no de lo que tapa la hoja
  let corrido = 0;
  function recentrar() {
    const p = [izq, der].find(q => !q.classList.contains('cerrado')), b = enHoja() && p ? Math.min(altura(p.dataset.alto), innerHeight * .56) : 0, antes = corrido, fijo = map.getPadding().bottom;
    if (b === antes || D.tipo) return;
    corrido = b;
    if (map.isMoving()) return;                                       // un encuadre en marcha ya cuenta con la hoja
    // el punto que estaba al centro de lo visible pasa al centro de lo que queda visible
    const alto = map.getContainer().clientHeight, medio = q => q ? ($('#barra').getBoundingClientRect().bottom + innerHeight - $('#riel').offsetHeight - q) / 2 : alto / 2, c = map.unproject([innerWidth / 2, medio(antes)]);
    map.easeTo(fijo ? { padding: { top: 0, left: 0, right: 0, bottom: b }, duration: 340 } : { center: c, offset: [0, medio(b) - alto / 2], duration: 340 });
  }
  for (const p of [izq, der]) new MutationObserver(() => setTimeout(recentrar, 20)).observe(p, { attributes: true, attributeFilter: ['class', 'data-alto'] });

  /* ---------------------------------------------------------- botones sobre el mapa */
  const yo = Object.assign(document.createElement('div'), { className: 'yo' }); yo.innerHTML = '<i></i>';
  let marcaYo = null, sigue = false, ultima = null;
  function posicion(p) {
    ultima = { ...p, t: Date.now() };
    marcaYo ||= new maplibregl.Marker({ element: yo }).setLngLat([p.lon, p.lat]).addTo(map);
    marcaYo.setLngLat([p.lon, p.lat]); yo.title = `±${Math.round(p.precision || 0)} m`;
    if (sigue && !map.isMoving()) map.easeTo({ center: [p.lon, p.lat], duration: 600 });
  }
  async function dondeEstoy() { if (ultima && Date.now() - ultima.t < 8000) return ultima; const p = await Nativo.llamar('ubicacion'); posicion(p); return p; }
  async function ubicar() {
    const b = $('#m-yo');
    if (sigue) { sigue = false; b.setAttribute('aria-pressed', false); Nativo.llamar('seguir', false); return; }
    b.classList.add('busca');
    try { const p = await dondeEstoy(); map.flyTo({ center: [p.lon, p.lat], zoom: Math.max(map.getZoom(), 15), duration: 1400, padding: tapan(0) }); sigue = true; b.setAttribute('aria-pressed', true); Nativo.llamar('seguir', true); avisar(i18n('Precisión de tu ubicación: ±{0} m', Math.round(p.precision || 0))); }
    catch (e) { avisar(e.message); } finally { b.classList.remove('busca'); }
  }
  map.on('dragstart', () => { if (sigue) { sigue = false; $('#m-yo').setAttribute('aria-pressed', false); Nativo.llamar('seguir', false); } });
  $('#m-yo').onclick = ubicar;
  $('#m-3d').onclick = () => { $('#btn-3d').click(); $('#m-3d').setAttribute('aria-pressed', $('#btn-3d').getAttribute('aria-pressed')); };
  $('#m-norte').onclick = () => map.easeTo({ bearing: 0, duration: 500 });
  $('#m-sitio').onclick = () => { ver('punto'); der.classList.contains('cerrado') ? abrirPanel() : cerrarDer(); };
  const aguja = () => { $('#m-norte svg').style.transform = `rotate(${-map.getBearing()}deg)`; }; map.on('rotate', aguja); aguja();
  $('#btn-3d').setAttribute('aria-pressed', !!map.getTerrain());
  map.setPixelRatio(Math.min(devicePixelRatio || 1, 2));

  /* ---------------------------------------------------------- dibujar con el dedo */
  $('#dibujo-gps').onclick = async () => { try { const p = await dondeEstoy(); if (!D.tipo) return; D.pts.push([+p.lat.toFixed(7), +p.lon.toFixed(7)]); pintarDibujo(); map.easeTo({ center: [p.lon, p.lat], duration: 400 }); if (['rectangulo', 'circulo'].includes(D.tipo) && D.pts.length === 2) cerrarFigura(); } catch (e) { avisar(e.message); } };
  new MutationObserver(() => document.body.classList.toggle('dibujando', !$('#dibujo-barra').hidden)).observe($('#dibujo-barra'), { attributes: true, attributeFilter: ['hidden'] });

  /* ---------------------------------------------------------- archivos de resultados */
  const VE = /\.(png|jpe?g|webp)$/i, peso = n => n >= 1e6 ? NUM(n / 1e6, 1) + ' MB' : NUM(Math.max(1, n / 1e3)) + ' KB';
  const NOTAS = { '1_graphics': i18n('imágenes limpias'), '2_sheets': i18n('láminas técnicas'), '3_data': i18n('datos para QGIS'), '4_reports': i18n('reportes') };
  let aqui = null;
  async function archivos(ruta) {
    aqui = ruta;
    const v = $('#archivos'), t = await (await Nativo.traer('lista', { raiz: 'resultados' })).json(), pre = ruta ? ruta + '/' : '';
    const dentro = t.filter(([r]) => r.startsWith(pre)), hijos = new Map();
    for (const [r, tam, f] of dentro) { const q = r.slice(pre.length).split('/'), n = q[0]; if (!n || n.startsWith('.') || n === 'previews' || n === 'index.json') continue; const h = hijos.get(n) || { n, tam: 0, f: 0, dir: false, k: 0 }; if (q.length > 1 || tam < 0) h.dir = true; if (tam > 0) { h.tam += tam; h.k++; } h.f = Math.max(h.f, f); hijos.set(n, h); }
    const l = [...hijos.values()].sort((a, b) => b.dir - a.dir || (a.dir ? a.n.localeCompare(b.n) : b.f - a.f));
    $('.a-titulo', v).textContent = ruta ? ruta.split('/').at(-1) : i18n('Resultados');
    $('.a-cuerpo', v).innerHTML = l.length ? l.map((h, i) => `<div class="arch" data-i="${i}"><button class="a-ir">${VE.test(h.n) ? `<img loading="lazy" decoding="async" src="${urlRes(...miniDe(pre + h.n))}" alt="">` : `<svg class="ic" viewBox="0 0 24 24"><path d="${h.dir ? 'M3 6h6l2 2h10v11H3z' : 'M6 3h8l4 4v14H6zM14 3v4h4'}"/></svg>`}<span><b>${esc(h.n)}</b><small>${[NOTAS[h.n], h.dir ? i18n('{0} archivos', h.k) : '', peso(h.tam)].filter(Boolean).join(' · ')}</small></span></button><button class="a-mas" aria-label="${i18n('Opciones de {0}', esc(h.n))}"><svg class="ic" viewBox="0 0 24 24"><path d="M12 5h.01M12 12h.01M12 19h.01" stroke-width="3"/></svg></button></div>`).join('') : `<p class="tenue" style="padding:20px">${i18n('Esta carpeta está vacía.')}</p>`;
    $$('.arch', v).forEach(d => { const h = l[d.dataset.i], r = pre + h.n; $('.a-ir', d).onclick = () => h.dir ? archivos(r) : abrirArchivo(r); $('.a-mas', d).onclick = () => opcionesDe(r, h.dir); $('img', d)?.addEventListener('error', ev => ev.target.remove()); });
    v.hidden = false;
  }
  const miniDe = r => { const p = r.split('/'); return ['1_graphics', '2_sheets'].includes(p[1]) ? [p[0], '3_data/previews/mini', p.at(-1).replace(/\.png$/, '.webp')] : [r]; };
  function abrirArchivo(r) {
    if (!VE.test(r)) return Nativo.llamar('abrir', r).catch(e => avisar(e.message));
    return ocupado(i18n('Abriendo la imagen'), async () => { const i = new Image(); i.src = urlRes(r); await i.decode().catch(() => { throw new Error(i18n('La imagen es muy grande para verla aquí. Compártela o ábrela en otra aplicación.')); }); visor(i, r.split('/').at(-1), i.naturalWidth); });
  }
  async function opcionesDe(r, dir) {
    const nombre = r.split('/').at(-1), android = Nativo.plataforma === 'android';
    const v = await dialogo(nombre, `<p class="tenue">${dir ? i18n('La carpeta se comparte como un solo archivo ZIP.') : ''}</p>`, [[i18n('Borrar'), 'borrar'], ...(android ? [[i18n('Guardar en Descargas'), 'bajar']] : []), ...(dir ? [] : [[i18n('Abrir con…'), 'abrir']]), [i18n('Compartir'), 'compartir', 'primario']]);
    try {
      if (v === 'compartir') await Nativo.llamar('compartir', [r]);
      if (v === 'abrir') await Nativo.llamar('abrir', r);
      if (v === 'bajar') { await Nativo.llamar('descargas', r); avisar(i18n('Guardado en Descargas.')); }
      if (v === 'borrar' && await dialogo(i18n('Borrar'), `<p>${i18n('Se borrará {0} de este teléfono. No se puede deshacer.', `<b>${esc(nombre)}</b>`)}</p>`, [[i18n('Conservar'), 'no'], [i18n('Borrar'), 'si', 'primario']]) === 'si') { await Nativo.traer('orden', { raiz: 'resultados', que: 'borrar', ruta: r, a: '' }); await archivos(aqui); if (panelIzq === 'resultados') vistaResultados(); }
    } catch (e) { avisar(e.message); }
  }
  $('#archivos .a-atras').onclick = () => atrasArchivos();
  $('#archivos .a-cerrar').onclick = () => { $('#archivos').hidden = true; };
  const atrasArchivos = () => { if (aqui) archivos(aqui.split('/').slice(0, -1).join('/')); else $('#archivos').hidden = true; };
  const abrirRuta = async ruta => { const t = await (await Nativo.traer('lista', { raiz: 'resultados' })).json(), e = t.find(([r]) => r === ruta); if (!ruta || !e || e[1] < 0) await archivos(ruta); else await abrirArchivo(ruta); return { ok: true }; };

  /* ---------------------------------------------------------- pellizcar y arrastrar en el visor */
  (() => {
    const v = $('#visor'), cont = $('.v-cont', v), dedos = new Map(); let d0 = 0, w0 = 0, cx = 0, cy = 0;
    const el = () => cont.firstElementChild, dist = () => { const [a, b] = [...dedos.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
    cont.addEventListener('pointerdown', ev => { dedos.set(ev.pointerId, { x: ev.clientX, y: ev.clientY }); if (dedos.size === 2 && el()) { d0 = dist(); w0 = el().offsetWidth; const [a, b] = [...dedos.values()], q = cont.getBoundingClientRect(), mx = (a.x + b.x) / 2 - q.left, my = (a.y + b.y) / 2 - q.top; cx = (cont.scrollLeft + mx) / cont.scrollWidth; cy = (cont.scrollTop + my) / cont.scrollHeight; } });
    cont.addEventListener('pointermove', ev => {
      if (!dedos.has(ev.pointerId)) return; dedos.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (dedos.size !== 2 || !d0 || !el()) return;
      const q = cont.getBoundingClientRect(), [a, b] = [...dedos.values()], real = el().naturalWidth || el().width || w0, w = Math.max(cont.clientWidth, Math.min(real * 4, w0 * dist() / d0));
      el().style.width = Math.round(w) + 'px'; $('.v-zoom', v).textContent = Math.round(w / real * 100) + ' %';
      cont.scrollLeft = cx * cont.scrollWidth - ((a.x + b.x) / 2 - q.left); cont.scrollTop = cy * cont.scrollHeight - ((a.y + b.y) / 2 - q.top);
    });
    for (const e of ['pointerup', 'pointercancel', 'pointerleave']) cont.addEventListener(e, ev => { dedos.delete(ev.pointerId); if (dedos.size < 2) d0 = 0; });
    let toque = 0; cont.addEventListener('click', () => { const t = Date.now(); if (t - toque < 320) $(parseFloat($('.v-zoom', v).textContent) < 95 ? '[data-v="real"]' : '[data-v="menos"]', v).click(); toque = t; });
  })();

  // los iconos de la barra de estado se ven sobre lo que haya debajo
  const barra = () => Nativo.llamar('barra', document.documentElement.dataset.tema !== 'noche' && (!enHoja() || !$('#archivos').hidden) && $('#busy').hidden && $('#visor').hidden).catch(() => null);
  for (const e of ['#archivos', '#busy', '#visor']) new MutationObserver(barra).observe($(e), { attributes: true, attributeFilter: ['hidden'] });
  new MutationObserver(barra).observe(document.documentElement, { attributes: true, attributeFilter: ['data-tema'] });
  hoja.addEventListener('change', barra); barra();

  /* ---------------------------------------------------------- botón Atrás y regreso a la app */
  function atras() {
    const d = $('#dialog');
    if (d.open) { d.close('no'); return true; }
    if (cerrarVisor()) return true;
    if (!$('#archivos').hidden) { atrasArchivos(); return true; }
    if (!$('#busy').hidden) { if (Descarga.remoto && !$('#busy-fondo').hidden) $('#busy-fondo').click(); return true; }
    if (D.tipo) { terminarDibujo(); return true; }
    if (!sug.hidden) { sug.hidden = true; cajaB.blur(); return true; }
    if (!der.classList.contains('cerrado')) { cerrarDer(); return true; }
    if (!izq.classList.contains('cerrado')) { cerrar(izq); return true; }
    return false;
  }
  // el campo que se está llenando queda a la vista cuando sale el teclado; solo se mueve su hoja, nunca la pantalla entera
  const quieta = () => { for (const e of [document.scrollingElement, document.body, $('#app'), izq, der]) if (e.scrollTop) e.scrollTop = 0; };
  document.addEventListener('scroll', quieta, true);
  const escribe = e => e?.matches?.('input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=file]),textarea');
  document.addEventListener('focusin', ev => {
    if (!escribe(ev.target)) return;
    const p = ev.target.closest('.panel'), h = ev.target.closest('.hoja');
    if (p && enHoja()) poner(p, 'alto');
    if (h) setTimeout(() => { const r = ev.target.getBoundingClientRect(), q = h.getBoundingClientRect(); h.scrollTo({ top: h.scrollTop + r.top - q.top - q.height * .3, behavior: 'smooth' }); }, 380);
  });
  return { tapan: m => enHoja() ? { top: m + $('#barra').getBoundingClientRect().bottom, bottom: m + $('#riel').offsetHeight + ([izq, der].find(p => !p.classList.contains('cerrado'))?.offsetHeight || 0), left: m, right: m + 46 } : null,
    enHoja, abrirRuta, archivos, atras, posicion, dondeEstoy, encoger: () => { for (const p of [izq, der]) poner(p, 'medio'); }, compartir: rutas => Nativo.llamar('compartir', rutas).catch(e => avisar(e.message)) };
})();
/* La ubicación la da el teléfono, no el navegador. */
async function ubicacion() { const p = await Movil.dondeEstoy(); return { coords: { latitude: p.lat, longitude: p.lon, altitude: p.alt ?? null, accuracy: p.precision ?? null } }; }
/* Al entrar a «Mapas» el motor de cálculo se va abriendo, si el teléfono tiene memoria de sobra. */
$('#riel [data-p=generar]').addEventListener('click', () => { if (motorListo && E.areas.length && (EST.movil?.memoria_mb || 0) > 5000) Motor.calentar(); });
/* Cuando el motor termina de abrir, el estado rápido se cambia por el completo. */
Motor.ligero('GET', 'estado', {}).then(e => { motorListo = true; guardado.poner('claves-puestas', e.claves); const primera = !EST.catalogo.length; EST = e; if (primera) PANELES[panelIzq]?.(); refrescarInfra(); }).catch(e => { console.error(e); dialogo(i18n('El motor no pudo abrir'), `<p>${i18n('Este teléfono necesita un navegador del sistema más nuevo. Actualiza «Android System WebView» y «Chrome» en Play Store y vuelve a abrir la app.')}</p><p class="nota mono">${esc(String(e.message).slice(-240))}</p>`, [[i18n('Cerrar'), 'no', 'primario']]); });
