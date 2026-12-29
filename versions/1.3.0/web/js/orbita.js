'use strict';
/* Pantalla de espera de las descargas: simulación de cómo un satélite toma las imágenes de la zona.
   El dibujo lo hace js/orbita-motor.js en un Worker (OffscreenCanvas + WebGL): así sigue fluido aunque
   la página esté ocupada leyendo y calculando. Aquí solo se le pasan el punto, la misión y el progreso real. */
const MISIONES = {
  s2: { nombre: 'SENTINEL-2', alt: 786, vel: 7.45, inc: 98.6, sensor: i18n('MSI multiespectral'), gsd: 10 },
  landsat: { nombre: 'LANDSAT 9', alt: 705, vel: 7.50, inc: 98.2, sensor: i18n('TIRS térmico'), gsd: 100 },
  dem: { nombre: 'TanDEM-X', alt: 514, vel: 7.60, inc: 97.4, sensor: i18n('radar SAR banda X'), gsd: 12 },
  wc: { nombre: 'SENTINEL-1 / SENTINEL-2', alt: 693, vel: 7.50, inc: 98.2, sensor: i18n('radar C-SAR y MSI'), gsd: 10 },
  esri: { nombre: 'ESRI WORLD IMAGERY', alt: 617, vel: 7.60, inc: 97.2, sensor: i18n('cámara pancromática y RGB'), gsd: .5 },
};
const BANDAS_TXT = {
  ndvi: i18n('B04 rojo · B08 infrarrojo'), ndwi: i18n('B03 verde · B08 infrarrojo'), oxidos: i18n('B02 azul · B04 rojo'),
  arcillas: i18n('B11 · B12 onda corta'), ferrosos: 'B8A · B11', temp: i18n('B10 térmica'), cobertura: i18n('11 clases de cobertura'), mosaico: i18n('RGB color natural'), foto_s2: i18n('B04 · B03 · B02 color natural'),
};

const Orbita = (() => {
  let listo = null, enviar = null, activo = false, reloj = 0, ultimo = '', obrero = null, cierre = 0;
  const el = id => document.getElementById(id);
  const reducido = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  function medidas() {
    const p = el('busy-panel'), H = innerHeight, arriba = p && el('busy').classList.contains('orbita') ? p.getBoundingClientRect().top : H * .62;
    return { w: innerWidth, h: H, dpr: devicePixelRatio || 1, visible: Math.max(.45, Math.min(1, arriba / H)) };
  }
  const cargarScript = src => new Promise((ok, mal) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = mal; document.head.appendChild(s); });

  function preparar() {
    if (listo) return listo;
    listo = (async () => {
      const gl = el('orb-gl'), hud = el('orb-hud'), m = medidas();
      if (gl.transferControlToOffscreen && typeof OffscreenCanvas !== 'undefined' && typeof Worker !== 'undefined') {
        try {
          // el Worker se crea desde un Blob: así carga igual en la app (archivos servidos por la propia app) que en el navegador
          const codigo = (await Promise.all(['/idioma.js', 'js/orbita-motor.js'].map(async u => (await fetch(u)).text()))).join('\n');
          const w = obrero = new Worker(URL.createObjectURL(new Blob([codigo], { type: 'text/javascript' })));
          const fuentes = await Promise.all(['fonts/ibm-plex-mono-400.ttf', 'fonts/ibm-plex-mono-500.ttf'].map(u => fetch(u).then(r => r.arrayBuffer()).catch(() => null)));
          const og = gl.transferControlToOffscreen(), oh = hud.transferControlToOffscreen();
          w.onmessage = e => { if (e.data?.tipo === 'error') console.warn('orbita:', e.data.texto); else if (e.data?.tipo === 'fps') { (window.__orbitaFps ||= []).push([Math.round(performance.now()), Math.round(e.data.v), e.data.calidad]); if (window.__orbitaFps.length > 60) window.__orbitaFps.shift(); } };
          w.postMessage({ tipo: 'init', gl: og, hud: oh, base: location.href, ...m, fuentes }, [og, oh, ...fuentes.filter(Boolean)]);
          enviar = msg => w.postMessage(msg);
        } catch (e) { console.warn('orbita: sin Worker, se dibuja en la página', e); enviar = null; }
      }
      if (!enviar) {
        await cargarScript('js/orbita-motor.js');
        const recibir = OrbitaMotor.crear();
        recibir({ tipo: 'init', gl, hud, ...m });
        enviar = recibir;
      }
      enviar({ tipo: 'precarga' });
    })().catch(e => { console.warn('orbita', e); listo = null; throw e; });
    return listo;
  }
  /* Al terminar se cierra todo: el obrero, sus texturas y los dos lienzos. En reposo la animación no ocupa memoria de video. */
  function apagar() {
    if (activo) return;
    if (obrero) {
      obrero.terminate(); obrero = null;
      for (const id of ['orb-gl', 'orb-hud']) { const v = el(id), n = v.cloneNode(false); n.width = n.height = 1; v.replaceWith(n); }
      listo = null; enviar = null;
    }
  }
  const mandar = msg => preparar().then(() => enviar(msg)).catch(() => null);

  let visto = 0;
  function bombear() {
    const m = medidas();                 // el panel de abajo crece cuando aparece la lista del lote
    if (Math.abs(m.visible - visto) > .015) { visto = m.visible; mandar({ tipo: 'medir', ...m }); }
    // el progreso real de la descarga; si la página está ocupada simplemente llega más tarde
    const d = Descarga, estado = { tipo: 'progreso', teselas: d.teselas, total: d.teselasTotal, bytes: d.bytes, f: d.fraccion(), sat: d.satelite || '' };
    const clave = JSON.stringify(estado);
    if (clave !== ultimo) { ultimo = clave; mandar(estado); }
  }

  return {
    disponible: () => !reducido() && guardado.leer('animacion', 'auto') !== 'no',
    iniciar({ lat, lon, lado }) {
      const modo = guardado.leer('animacion', 'auto');
      if (reducido() || modo === 'no') return;
      clearTimeout(cierre); activo = true; ultimo = ''; visto = 0;
      el('orbita').hidden = false; el('busy').classList.add('orbita');
      const nivel = E.esriClave === claveEsri() && E.esri ? E.esri.nivel : 0;
      mandar({ tipo: 'medir', ...medidas() });
      mandar({ tipo: 'iniciar', modo, lat, lon, r: region(lat, lon, lado), nivel, fecha: window.__horaPrueba || Date.now() });
      clearInterval(reloj); reloj = setInterval(bombear, 150);
    },
    mision(k, titulo, r) {
      if (!activo) return;
      const estilo = FUNCIONES[k]?.fuente || 's2', base = { ...(MISIONES[estilo] || MISIONES.s2) };
      if (estilo === 'esri' && E.ficha?.esri?.proveedor) base.nombre = String(E.ficha.esri.proveedor).toUpperCase();
      mandar({ tipo: 'progreso', teselas: 0, total: 0, bytes: 0, f: 0, sat: Descarga.satelite || '' }); ultimo = '';   // que no herede el satélite de la función anterior
      mandar({ tipo: 'mision', k, titulo, r, base, bandas: BANDAS_TXT[k] || i18n('banda X · interferometría'), estilo });
    },
    detener() {
      if (!activo) return;
      activo = false; clearInterval(reloj);
      mandar({ tipo: 'detener' });
      el('orbita').hidden = true; el('busy').classList.remove('orbita');
      cierre = setTimeout(apagar, 4000);
    },
    medir() { if (listo) mandar({ tipo: 'medir', ...medidas() }); },
  };
})();
addEventListener('resize', () => Orbita.medir());
