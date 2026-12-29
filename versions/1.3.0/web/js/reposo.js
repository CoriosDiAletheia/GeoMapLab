'use strict';
/* Reposo: tras un rato sin tocar nada, o con la ventana oculta, el mapa se cambia por una foto de sí mismo y suelta sus texturas.
   Al primer movimiento del ratón vuelve; las teselas salen de la memoria del navegador, no de la red. */
const Reposo = (() => {
  const ESPERA = 60000;
  let reloj = 0, foto = null, url = '', durmiendo = false, chico = false, tapado = false, tam = '', altura = null;
  const cont = () => map.getContainer();
  const puede = () => mapaListo && !durmiendo && !D.tipo && !map.isMoving() && $('#busy').hidden;
  function programar() { clearTimeout(reloj); reloj = setTimeout(dormir, ESPERA); }
  async function dormir() {
    if (!puede()) { programar(); return; }
    durmiendo = true;
    if (document.hidden) { encoger(); return; }                      // nadie mira: no hace falta la foto
    // el lienzo solo se puede copiar justo al terminar de dibujar
    const b = await new Promise(r => { map.once('render', () => map.getCanvas().toBlob(r, 'image/jpeg', .9)); map.triggerRepaint(); setTimeout(() => r(null), 3000); });
    if (!durmiendo) return;
    if (!b) { durmiendo = false; programar(); return; }
    url = URL.createObjectURL(b);
    foto = Object.assign(new Image(), { id: 'foto-mapa', src: url, alt: '' });
    await foto.decode().catch(() => null);
    if (!durmiendo) { soltarFoto(); return; }
    cont().before(foto);
    encoger();
  }
  function encoger() {
    if (chico) return;
    const c = cont(); chico = true; tam = c.getAttribute('style') || '';
    c.style.cssText = tam + ';width:2px;height:2px;right:auto;bottom:auto;visibility:hidden';
    altura = map.getTerrain() ? map.getCameraTargetElevation() : null; if (altura != null) ponerRelieve(false);      // el relieve 3D es lo que más memoria de video ocupa
    map.resize();
  }
  /* La pantalla de espera tapa todo el mapa: mientras tanto suelta su memoria de video, y mover el ratón no lo despierta. */
  function tapar(si) {
    if (si === tapado || (si && !mapaListo)) return;
    tapado = si;
    if (!si) { despertar(); return; }
    durmiendo = true; encoger();
  }
  function soltarFoto() { foto?.remove(); foto = null; if (url) URL.revokeObjectURL(url); url = ''; }
  function despertar() {
    programar();
    if (!durmiendo || tapado) return;
    durmiendo = false;
    if (!chico) return;
    chico = false; cont().setAttribute('style', tam); map.resize();
    if (altura != null) ponerRelieve(true, altura);
    const f = foto, u = url; foto = null; url = '';
    const quitar = () => { f?.remove(); if (u) URL.revokeObjectURL(u); };
    map.once('idle', quitar); setTimeout(quitar, 2500);
  }
  for (const e of ['pointermove', 'pointerdown', 'wheel', 'keydown', 'focus']) addEventListener(e, despertar, { passive: true, capture: true });
  document.addEventListener('visibilitychange', () => { if (document.hidden) dormir(); else despertar(); });
  // un mapa que termina mientras nadie toca la app tiene que poder encuadrarse: dormido, el lienzo mide 2 píxeles y no cabe nada
  for (const f of ['fitBounds', 'flyTo', 'easeTo']) { const o = map[f].bind(map); map[f] = (...x) => { if (durmiendo) despertar(); return o(...x); }; }
  programar();
  return { dormir, despertar, tapar, get durmiendo() { return durmiendo; } };
})();
