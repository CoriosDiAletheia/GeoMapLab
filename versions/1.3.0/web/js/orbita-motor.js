/* Motor de la simulación satelital de la pantalla de espera (WebGL propio, sin MapLibre).
   Corre en un Worker con OffscreenCanvas: sigue fluido aunque la página esté ocupada calculando.
   Si el teléfono no lo permite, corre en la página con el mismo código.
   Imagen y relieve reales de la zona; órbita, estrellas, nubes y encuadres salen de la coordenada.
   El sol es el de verdad a la hora de esta computadora: de noche se encienden las ciudades y la cámara pasa a infrarrojo.
   El satélite no se queda quieto: cruza el cielo, se pierde tras el horizonte y otro toma el relevo. */
(function () {
'use strict';
const R = 6371, PI = Math.PI;
const ahora = () => performance.now();
/* En el Worker el reloj es propio: el requestAnimationFrame de los workers se frena cuando la página
   está bloqueada, y justo entonces es cuando más se ve esta pantalla. El lienzo se entrega solo al terminar cada tarea. */
let siguiente = 0;
const pedirCuadro = typeof document === 'undefined' || typeof requestAnimationFrame !== 'function'
  ? f => { const t = ahora(); siguiente = Math.max(t, siguiente + 1000 / 60); setTimeout(() => f(ahora()), siguiente - t); }
  : f => requestAnimationFrame(f);
const ESRI = (z, x, y) => `https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`;
const LUCES = (z, x, y) => `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/2016-01-01/GoogleMapsCompatible_Level8/${z}/${y}/${x}.png`;
const TERRARIUM = (z, x, y) => `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${z}/${x}/${y}.png`;

/* ------------------------------------------------------------------ matemática (doble precisión) */
const sum = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], res = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const esc = (a, s) => [a[0] * s, a[1] * s, a[2] * s], pp = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cruz = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const largo = a => Math.hypot(a[0], a[1], a[2]), uni = a => esc(a, 1 / (largo(a) || 1));
const mezcla = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const lerp = (a, b, t) => a + (b - a) * t, sat = x => Math.min(1, Math.max(0, x));
const suave = t => { t = sat(t); return t * t * (3 - 2 * t); };
const rad = g => g * PI / 180, grad = r => r * 180 / PI;
const dirLL = (lat, lon) => { const p = rad(lat), l = rad(lon); return [Math.cos(p) * Math.cos(l), Math.cos(p) * Math.sin(l), Math.sin(p)]; };
const giro = (v, e, a) => { const c = Math.cos(a), s = Math.sin(a); return sum(sum(esc(v, c), esc(cruz(e, v), s)), esc(e, pp(e, v) * (1 - c))); };
function slerp(a, b, t) {
  const d = Math.min(1, Math.max(-1, pp(a, b))), w = Math.acos(d);
  if (w < 1e-6) return uni(mezcla(a, b, t));
  const s = Math.sin(w);
  return sum(esc(a, Math.sin((1 - t) * w) / s), esc(b, Math.sin(t * w) / s));
}
function azar(semilla) {
  let a = semilla >>> 0;
  return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}
const semillaDe = (lat, lon) => { let h = 2166136261; for (const c of `${lat.toFixed(5)},${lon.toFixed(5)}`) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
const mercX = lon => (lon + 180) / 360;
const mercY = lat => { const l = rad(Math.max(-85.0511, Math.min(85.0511, lat))); return .5 - Math.log(Math.tan(PI / 4 + l / 2)) / (2 * PI); };
const latDeY = y => grad(2 * Math.atan(Math.exp((.5 - y) * 2 * PI)) - PI / 2);

/* Dirección del Sol vista desde la Tierra en ese instante (error menor a medio grado). */
function solEn(ms) {
  const d = ms / 864e5 - 10957.5, g = rad(357.529 + .98560028 * d), L = rad(280.459 + .98564736 * d + 1.915 * Math.sin(g) + .02 * Math.sin(2 * g)), e = rad(23.439 - 3.6e-7 * d);
  const ra = grad(Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L))), dec = grad(Math.asin(Math.sin(e) * Math.sin(L)));
  const lon = ra - (18.697374558 + 24.06570982441908 * d) % 24 * 15;
  return dirLL(dec, ((lon + 540) % 360 + 360) % 360 - 180);
}

function tiempoSideral(ms) { return rad((280.46061837 + 360.98564736629 * (ms / 864e5 - 10957.5)) % 360); }
function persp(fovH, asp, n, f, desp) {
  const t = 1 / Math.tan(fovH / 2), m = new Float64Array(16);
  m[0] = t; m[5] = t * asp; m[9] = -desp; m[10] = (f + n) / (n - f); m[11] = -1; m[14] = 2 * f * n / (n - f);
  return m;
}
function rotVista(f, u0) {
  const s = uni(cruz(f, u0)), u = cruz(s, f), m = new Float64Array(16);
  m[0] = s[0]; m[4] = s[1]; m[8] = s[2]; m[1] = u[0]; m[5] = u[1]; m[9] = u[2]; m[2] = -f[0]; m[6] = -f[1]; m[10] = -f[2]; m[15] = 1;
  return m;
}
function mul(a, b) {
  const r = new Float64Array(16);
  for (let c = 0; c < 4; c++) for (let f = 0; f < 4; f++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + f] * b[c * 4 + k]; r[c * 4 + f] = s; }
  return r;
}
function modelo(o, X, Y, Z) {
  const m = new Float64Array(16);
  m[0] = X[0]; m[1] = X[1]; m[2] = X[2]; m[4] = Y[0]; m[5] = Y[1]; m[6] = Y[2]; m[8] = Z[0]; m[9] = Z[1]; m[10] = Z[2];
  m[12] = o[0]; m[13] = o[1]; m[14] = o[2]; m[15] = 1;
  return m;
}
const mover = o => modelo(o, [1, 0, 0], [0, 1, 0], [0, 0, 1]);
function proyectar(PV, rel) {
  const [x, y, z] = rel, w = PV[3] * x + PV[7] * y + PV[11] * z + PV[15];
  if (w <= 1e-9) return null;
  return [(PV[0] * x + PV[4] * y + PV[8] * z + PV[12]) / w, (PV[1] * x + PV[5] * y + PV[9] * z + PV[13]) / w];
}
/* ¿La Tierra tapa el segmento entre la cámara y el punto? */
function tapado(cam, p, margen = .999) {
  const d = res(p, cam), L = largo(d), u = esc(d, 1 / L), t = Math.max(0, Math.min(L, -pp(cam, u)));
  return largo(sum(cam, esc(u, t))) < R * margen;
}

/* ------------------------------------------------------------------ sombreadores */
const PREC = '#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n';
const VS_TIERRA = `attribute vec3 aP; attribute vec2 aUV; uniform mat4 uMVP; uniform float uRadio;
varying vec3 vP; varying vec2 vUV;
void main(){ vP = aP; vUV = aUV; gl_Position = uMVP * vec4(aP * uRadio, 1.0); }`;
/* Aire: profundidad óptica vertical por color. La luz que cruza más aire (ocaso, horizonte) pierde primero el azul. */
const AIRE = `const vec3 BETA = vec3(0.050, 0.115, 0.265);
vec3 solT(float mu){ return exp(-BETA * 1.05 / (max(mu, 0.0) + 0.065)); }
vec3 revela(vec3 c){ return sqrt(1.0 - exp(-c * 2.1)); }
`;
const FS_TIERRA = PREC + `varying vec3 vP; varying vec2 vUV;
uniform sampler2D uG, uD0, uD1, uD2, uCap, uRui, uLuzZ;
uniform vec4 uB0, uB1, uB2, uBL, uListo;
uniform vec3 uSol, uCam, uObj; uniform float uR, uNubes, uRotNub, uClaro, uT, uHayLuz, uLejos, uGrano;
float azar(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
const float PI = 3.14159265;
${AIRE}vec2 merc(vec3 n){ float lat = clamp(asin(clamp(n.z, -1.0, 1.0)), -1.4844, 1.4844);
  return vec2(atan(n.y, n.x) / (2.0 * PI) + 0.5, 0.5 - log(tan(PI * 0.25 + lat * 0.5)) / (2.0 * PI)); }
float azul(vec3 c){ return smoothstep(0.02, 0.10, c.b - c.r) * (1.0 - smoothstep(0.34, 0.6, c.r)); }
vec4 capa(sampler2D t, vec4 b, vec2 m, float mar){ vec2 q = (m - b.xy) / (b.zw - b.xy);
  float e = min(min(q.x, 1.0 - q.x), min(q.y, 1.0 - q.y));
  vec3 c = texture2D(t, clamp(q, 0.0, 1.0)).rgb;
  return vec4(mix(c, c * vec3(0.22, 0.38, 0.44), azul(c) * mar), smoothstep(0.0, 0.12, e)); }      // el mar de los mosaicos trae pintado el fondo: se oscurece al tono real
void main(){
  vec3 n = normalize(vP); vec2 m = merc(n);
  float lat = asin(clamp(n.z, -1.0, 1.0)); vec2 eq = vec2(vUV.x, 0.5 - lat / PI);
  vec3 base = mix(vec3(0.02, 0.05, 0.11), texture2D(uG, eq).rgb, uListo.x), cap = texture2D(uCap, eq).rgb;
  float agua = cap.g;
  vec4 d = capa(uD0, uB0, m, 0.9); float k = d.a * uListo.y; base = mix(base, d.rgb, k * (1.0 - 0.8 * cap.g));
  d = capa(uD1, uB1, m, 0.75); k = d.a * uListo.z; base = mix(base, d.rgb, k); agua = mix(agua, azul(d.rgb), k);
  d = capa(uD2, uB2, m, 0.35); k = d.a * uListo.w; base = mix(base, d.rgb, k); agua = mix(agua, azul(d.rgb), k);
  base *= base;                                                 // a luz lineal
  vec3 V = normalize(uCam - n * uR);
  float ndl = dot(n, uSol), mu = max(dot(n, V), 0.0), dia = smoothstep(-0.10, 0.12, ndl);
  vec3 T = solT(ndl), directa = T * (pow(max(ndl, 0.0), 0.75) * 1.55), cielo = vec3(0.045, 0.075, 0.13) * dia;
  float nu = 0.0; vec3 nube = vec3(0.0);
#ifndef CERCA
  if (uNubes > 0.01) {
    vec2 qn = vec2(eq.x + uRotNub, eq.y); float cl = max(cos(lat), 0.12);
    vec3 st = uSol - n * ndl, es = vec3(-n.y, n.x, 0.0) / cl;
    vec2 ds = vec2(dot(st, es) / (cl * 2.0 * PI), -dot(st, cross(n, es)) / PI) * 0.0034 / max(ndl, 0.22);      // hacia el sol: de ahí viene la sombra
    float det = (texture2D(uRui, qn * vec2(310.0, 155.0)).r - 0.5) * 0.36 + (texture2D(uRui, qn * vec2(74.0, 37.0)).r - 0.5) * 0.34;
    float c0 = texture2D(uCap, qn).r, cs = texture2D(uCap, qn + ds).r;
    float claro = uNubes * smoothstep(uClaro, uClaro * 3.2, distance(n, uObj));
    nu = smoothstep(0.20, 1.02, c0 + det * smoothstep(0.10, 0.45, c0) * (1.15 - 0.8 * c0)); nu = nu * (1.35 - 0.35 * nu) * claro;
    float som = smoothstep(0.32, 0.9, cs + det * 0.3) * claro * dia;
    directa *= 1.0 - 0.72 * som;
    float bulto = clamp((c0 - cs) * 1.5 + det * 0.5, -0.42, 0.34);
    nube = T * (pow(max(ndl, 0.0), 0.65) * 1.25 * (0.86 + bulto)) + cielo * 2.2 + vec3(0.004, 0.005, 0.009);
    vec2 celda = floor(vUV * vec2(90.0, 60.0));                 // tormentas: relámpagos sueltos en las nubes del lado oscuro
    nube += vec3(0.55, 0.65, 0.9) * step(0.9985, azar(celda + floor(uT * 7.0))) * (1.0 - dia) * smoothstep(0.7, 0.0, length(fract(vUV * vec2(90.0, 60.0)) - 0.5) * 1.6);
  }
#endif
  vec3 col = base * (directa + cielo + vec3(0.006, 0.008, 0.014));
  float nh = max(dot(n, normalize(uSol + V)), 0.0), fres = 0.03 + 0.97 * pow(1.0 - mu, 5.0);
  col += T * agua * dia * (pow(nh, 26.0) * 0.055 + pow(nh, 150.0) * 0.20) * (0.8 + 3.0 * fres) * (1.0 - nu);
  vec4 lz = capa(uLuzZ, uBL, m, 0.0); float luz = cap.b * cap.b * 0.85;
#ifndef CERCA
  vec2 qc = vec2(eq.x, eq.y * 0.5); float grano = texture2D(uRui, qc * 760.0).r * texture2D(uRui, qc * 2300.0 + 0.3).g;      // de cerca, una ciudad son muchos puntos y no una mancha
  luz *= mix(1.0, smoothstep(0.20, 0.52, grano) * 2.1, uGrano);
#endif
  luz = mix(luz, smoothstep(0.25, 0.9, lz.r), lz.a * uHayLuz);
  col += luz * vec3(1.25, 0.72, 0.30) * uLejos * (1.0 - smoothstep(-0.14, 0.03, ndl));
  col = mix(col, nube, nu * 0.95);
  vec3 paso = BETA / (mu + 0.10);                               // el aire entre la cámara y el suelo: apaga y agrega azul
  col = col * exp(-paso * 0.55) + vec3(0.30, 0.60, 1.0) * (1.0 - exp(-paso * 0.62)) * mix(T, vec3(1.0), 0.35) * dia * (0.15 + 0.85 * smoothstep(-0.05, 0.45, ndl)) * 0.50;
  gl_FragColor = vec4(revela(col), 1.0);
}`;
const FS_AIRE = PREC + `varying vec3 vP; varying vec2 vUV; uniform vec3 uCam, uSol; uniform float uR, uH, uGrosor;
${AIRE}void main(){
  vec3 P = normalize(vP) * (uR + uH), d = normalize(P - uCam);
  vec3 c = uCam + d * (-dot(uCam, d)); float p = length(c), h = p - uR;
  if (h < 0.0) { gl_FragColor = vec4(0.0, 0.0, 0.0, 1.0); return; }      // sobre el disco, el aire ya va en el suelo
  float s = dot(c / p, uSol), borde = smoothstep(uH, uH * 0.55, h);
  vec3 tau = BETA * (26.0 * exp(-h / uGrosor) + 1.6 * exp(-h / (uGrosor * 2.6)));
  vec3 luz = mix(solT(s + 0.03), vec3(1.0), 0.45 * smoothstep(0.0, 0.5, s)) * smoothstep(-0.16, 0.10, s);
  vec3 col = (1.0 - exp(-tau)) * luz * vec3(0.50, 0.72, 1.0) * 0.80 * borde;
  vec3 noche = vec3(0.10, 0.34, 0.2) * exp(-pow((h - uH * 0.80) / (uH * 0.10), 2.0)) * 0.014 * smoothstep(0.1, -0.3, s);      // resplandor nocturno de la alta atmósfera
  gl_FragColor = vec4(revela(col + noche), 1.0);
}`;
const VS_ESTRELLAS = `attribute vec3 aP; attribute vec4 aE; uniform mat4 uVP; uniform float uEsc, uT; varying vec4 vC;
void main(){ gl_Position = uVP * vec4(aP * 100.0, 1.0); gl_Position.z = gl_Position.w * 0.9999;
  float tw = 0.7 + 0.3 * sin(uT * (1.0 + aE.w * 3.0) + aE.w * 50.0);
  gl_PointSize = max(1.0, aE.x * uEsc);
  vC = vec4(mix(vec3(0.68, 0.78, 1.0), vec3(1.0, 0.84, 0.66), aE.z), aE.y * tw); }`;
const FS_ESTRELLAS = PREC + `varying vec4 vC; void main(){ float a = smoothstep(0.5, 0.0, length(gl_PointCoord - 0.5)); gl_FragColor = vec4(vC.rgb * vC.a * a, 1.0); }`;
/* La red de satélites. Cada vértice lleva su órbita y la gráfica calcula dónde va: 16 mil puntos y sus enlaces salen en dos dibujos.
   aO: semieje (km), excentricidad, inclinación, nodo. aQ: perigeo, anomalía media, movimiento (rad/s), tipo. */
const VS_RED = `attribute vec4 aO; attribute vec4 aQ; uniform mat4 uVP; uniform vec3 uCam, uObj; uniform float uT, uGiro, uEsc, uAlfa, uBusca, uLinea; varying vec4 vC;
void main(){
  float m = aQ.y + aQ.z * uT, e = aO.y, nu = m + 2.0 * e * sin(m) + 1.25 * e * e * sin(2.0 * m), u = aQ.x + nu, r = aO.x * (1.0 - e * e) / (1.0 + e * cos(nu)), O = aO.w - uGiro;
  vec3 p = r * vec3(cos(O) * cos(u) - sin(O) * sin(u) * cos(aO.z), sin(O) * cos(u) + cos(O) * sin(u) * cos(aO.z), sin(u) * sin(aO.z));
  vec3 d = p - uCam; float D = length(d); d /= D; float b = dot(uCam, d), c = dot(uCam, uCam) - 6371.0 * 6371.0, q = b * b - c;
  float tapa = q > 0.0 && b < 0.0 && -b - sqrt(q) < D ? 0.0 : 1.0;
  float sobre = smoothstep(0.0, 0.10, dot(normalize(p - uObj * 6371.0), uObj));      // por encima del horizonte del objetivo
  gl_Position = uVP * vec4(p - uCam, 1.0); gl_Position.z = 0.0;
  vec3 col = aQ.w < 0.5 ? vec3(1.0, 0.80, 0.50) : aQ.w < 1.5 ? vec3(0.42, 0.86, 0.72) : vec3(0.55, 0.72, 1.0);
  float luz = mix(aQ.w < 0.5 ? 0.85 : 0.55, 1.0, sobre * uBusca) * mix(1.0, 0.55, uBusca * (1.0 - sobre));
  gl_PointSize = (aQ.w < 0.5 ? 3.0 : 2.6) * uEsc * (1.0 + 0.7 * sobre * uBusca);
  vC = vec4(mix(col, vec3(0.80, 1.0, 0.88), sobre * uBusca * 0.8) * luz, uAlfa * tapa * mix(1.0, 0.10 + 0.12 * sobre * uBusca, uLinea));
}`;
const FS_RED = PREC + `varying vec4 vC; uniform float uLinea; void main(){ float r = length(gl_PointCoord - 0.5), a = vC.a * mix(smoothstep(0.5, 0.30, r), 1.0, uLinea); gl_FragColor = vec4(vC.rgb * a, a * (1.0 - uLinea)); }`;
const VS_VELO = 'attribute vec3 aP; void main(){ gl_Position = vec4(aP, 1.0); }', FS_VELO = PREC + 'uniform float uA; void main(){ gl_FragColor = vec4(0.0, 0.0, 0.0, uA); }';
const VS_PARCHE = `attribute vec3 aP; attribute vec3 aN; attribute vec2 aUV; uniform mat4 uMVP; varying vec3 vN; varying vec2 vUV;
void main(){ vN = aN; vUV = aUV; gl_Position = uMVP * vec4(aP, 1.0); }`;
const FS_PARCHE = PREC + `varying vec3 vN; varying vec2 vUV;
uniform sampler2D uTex, uLuzZ; uniform vec3 uSol, uArriba; uniform vec4 uZona, uCaja, uBL; uniform float uBarrido, uAlfa, uDir, uLuz, uAltSol, uIR, uRadar, uT, uBruma, uHayLuz;
float azar(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
vec3 hierro(float t){ t = clamp(t, 0.0, 1.0);                  // la paleta clásica de las cámaras térmicas
  return clamp(vec3(1.9 * t - 0.12, 2.1 * t * t - 0.42 * t - 0.1, 0.9 * sin(3.1416 * min(t * 1.75, 1.0)) + pow(max(t - 0.8, 0.0) * 5.0, 2.0) * 0.8) + vec3(0.02, 0.01, 0.09), 0.0, 1.0); }
void main(){
  vec3 c = texture2D(uTex, vUV).rgb, crudo = c, N = normalize(vN);
  float sh = clamp(dot(N, uSol), 0.0, 1.0), lum = dot(crudo, vec3(0.3, 0.59, 0.11));
  c *= mix(1.0, (0.45 + 0.75 * sh) / (0.45 + 0.75 * uLuz), 0.85 * smoothstep(-0.02, 0.12, uAltSol));
  float dia = smoothstep(-0.14, 0.2, uAltSol);
  c *= mix(vec3(0.045, 0.06, 0.12), mix(vec3(1.18, 0.78, 0.5), vec3(1.0), smoothstep(0.05, 0.4, uAltSol)), dia);
  vec2 lq = (mix(uCaja.xy, uCaja.zw, vUV) - uBL.xy) / (uBL.zw - uBL.xy);
  vec3 lz = texture2D(uLuzZ, clamp(lq, 0.0, 1.0)).rgb; float urbano = smoothstep(0.25, 0.75, lz.r) * uHayLuz;
  float punto = step(0.86, azar(floor(vUV * 1400.0))) * smoothstep(0.3, 0.6, lum);
  c += vec3(1.0, 0.72, 0.36) * (urbano * (0.12 + punto * 0.9)) * (1.0 - dia);
  // infrarrojo: de noche el agua y lo construido guardan calor; el monte y las laderas altas se enfrían (ilustrativo)
  float agua = smoothstep(-0.02, 0.05, crudo.b - crudo.r) * (1.0 - smoothstep(0.18, 0.4, lum));
  float verde = smoothstep(0.0, 0.08, crudo.g - max(crudo.r, crudo.b));
  float calor = 0.3 + 0.62 * lum + 0.3 * agua - 0.16 * verde + 0.12 * urbano + 0.18 * (dot(N, uArriba) - 0.9) + (azar(vUV * 911.0 + floor(uT * 12.0)) - 0.5) * 0.035;
  calor = clamp((calor - 0.5) * 1.55 + 0.46, 0.02, 0.98);
  c = mix(c, hierro(calor), uIR);
  float mota = azar(floor(vUV * 1040.0)) * azar(floor(vUV * 1040.0) + 7.7);
  float cara = clamp((dot(N, normalize(uArriba + normalize(cross(uArriba, vec3(0.3, 0.2, 1.0))) * 0.75)) - 0.62) * 2.6, 0.0, 1.0);      // las laderas que miran al radar brillan; las otras quedan en sombra
  float eco = clamp((0.1 + 0.55 * lum + 0.75 * cara * cara) * (0.72 + 0.62 * mota) * (1.0 - 0.8 * agua), 0.0, 1.0);
  c = mix(c, vec3(0.86, 1.0, 0.93) * eco, uRadar);
  vec2 q = (vUV - uZona.xy) / (uZona.zw - uZona.xy);
  float dentro = step(0.0, q.x) * step(q.x, 1.0) * step(0.0, q.y) * step(q.y, 1.0);
  float a = uDir > 0.0 ? q.y : 1.0 - q.y;
  float hecho = step(a, uBarrido);
  vec3 gris = vec3(dot(c, vec3(0.3, 0.59, 0.11)));
  vec3 espera = mix(mix(c, gris, 0.5) * 0.66, vec3(0.5, 0.78, 0.72) * pow(calor, 1.5) * 0.62, uIR);      // lo que falta por barrer: gris frío
  vec3 col = mix(espera, c * 1.07, dentro * hecho);
  vec2 g = abs(fract(q * 8.0) - 0.5);
  col = mix(col, vec3(0.55, 1.0, 0.75), (1.0 - smoothstep(0.0, 0.035, 0.5 - max(g.x, g.y))) * dentro * (1.0 - hecho) * 0.3);
  vec2 bq = min(q, 1.0 - q);
  col = mix(col, vec3(0.62, 1.0, 0.8), dentro * (1.0 - smoothstep(0.0, 0.01, min(bq.x, bq.y))) * 0.9);
  col += vec3(0.4, 1.0, 0.68) * exp(-abs(a - uBarrido) * 80.0) * dentro * step(uBarrido, 0.999) * 0.85;
  col = mix(col, mix(vec3(0.03, 0.05, 0.09), vec3(0.6, 0.72, 0.9), dia), 0.07 + uBruma * 0.5 * (1.0 - 0.7 * uIR));
  float e = min(min(vUV.x, 1.0 - vUV.x), min(vUV.y, 1.0 - vUV.y));
  gl_FragColor = vec4(col, uAlfa * smoothstep(0.0, 0.06, e));
}`;
/* Satélites hechos en Blender. El material va por vértice: color y brillo salen de una tabla en el sombreador de vértices. */
const VS_SAT = `attribute vec3 aP; attribute vec3 aN; attribute vec4 aM; uniform mat4 uMVP; uniform mat3 uRot; uniform vec4 uColor[15]; uniform vec4 uBrillo[15];
varying vec3 vN, vPo, vNo; varying vec4 vC, vB, vM;
void main(){ int i = int(aM.x + 0.5); vC = uColor[i]; vB = uBrillo[i]; vM = aM; vNo = aN; vN = uRot * aN; vPo = aP; gl_Position = uMVP * vec4(aP, 1.0); }`;
const FS_SAT = PREC + `varying vec3 vN, vPo, vNo; varying vec4 vC, vB, vM; uniform sampler2D uLamina, uCeldas; uniform mat3 uRot;
uniform vec3 uSol, uVista, uArriba; uniform float uAlfa, uLuzSat, uDiaSuelo;
/* Lo que se refleja: arriba el negro del espacio, abajo la Tierra con su borde azul. */
vec3 entorno(vec3 d, float r){
  float b = -dot(d, uArriba), t = smoothstep(0.44 - r, 0.50 + r, b);
  vec3 suelo = mix(vec3(0.10, 0.20, 0.36), vec3(0.42, 0.44, 0.44), 0.30 + 0.22 * sin(d.x * 9.0 + 2.0 * sin(d.y * 7.0)) * (1.0 - r));
  suelo = mix(suelo, vec3(0.35, 0.60, 0.95), smoothstep(0.62, 0.46, b) * 0.8);
  return vec3(0.004, 0.005, 0.008) + suelo * t * (0.03 + 0.97 * uDiaSuelo); }
void main(){
  vec3 no = normalize(vNo), base = vC.rgb; float metal = vC.a, rug = vB.x, brillo = vB.w, ao = vM.w;
  if (vB.y > 0.0) {                                               // lámina arrugada: facetas planas, proyectadas por la cara dominante
    vec3 a = abs(no); vec2 q = a.x > a.y && a.x > a.z ? vPo.yz : a.y > a.z ? vPo.xz : vPo.xy;
    vec4 f = texture2D(uLamina, q * 0.62), g = texture2D(uLamina, q * 1.9 + 0.37);
    no = normalize(no + ((f.xyz - 0.5) * 0.62 + (g.xyz - 0.5) * 0.34) * vB.y);
    base *= 0.82 + 0.30 * f.a; }
  if (vB.z > 0.0) { vec4 k = texture2D(uCeldas, vM.yz); base = k.rgb; metal = k.a * 0.6; rug = 0.16; }
  vec3 n = normalize(uRot * no), V = -uVista; if (dot(n, V) < 0.0) n = normalize(n - 1.02 * dot(n, V) * V);
  float nl = max(dot(n, uSol), 0.0), nv = max(dot(n, V), 0.02);
  vec3 H = normalize(uSol + V), F0 = mix(vec3(0.045), base, metal), F = F0 + (1.0 - F0) * pow(1.0 - nv, 5.0) * (1.0 - rug * 0.8);
  float a2 = rug * rug; a2 *= a2; float nh = max(dot(n, H), 0.0), den = nh * nh * (a2 - 1.0) + 1.0;
  float D = min(a2 / (3.1416 * den * den), 60.0) / (4.0 * (0.25 + 0.75 * nv));
  float sombra = mix(1.0, smoothstep(0.10, 0.55, ao), 0.85);
  vec3 sol = vec3(1.0, 0.965, 0.90) * 2.6 * uLuzSat * nl * sombra;
  vec3 dif = base * (1.0 - metal);
  vec3 tierra = vec3(0.17, 0.26, 0.40) * (0.5 - 0.5 * dot(n, uArriba)) * (0.03 + 0.97 * uDiaSuelo);
  vec3 col = dif * (sol * 0.32 + tierra * ao + 0.006) + F * D * sol + F * entorno(reflect(-V, n), rug * 0.5) * ao * brillo;
  col += base * vec3(0.05, 0.065, 0.10) * (1.0 - uLuzSat) * pow(max(dot(n, normalize(uArriba + vec3(0.35, 0.2, 0.1))), 0.0), 2.0) * 1.6 * ao + base * 0.010 * ao * nv;      // en la sombra de la Tierra queda la luz de la luna
  gl_FragColor = vec4(sqrt(1.0 - exp(-col * 2.2)), uAlfa);
}`;
/* color y metal; rugosidad, arrugas, celdas, reflejo. Mismo orden que MATERIALES en exportar.py */
const MAT_SAT = [
  [.95, .56, .13, 1, .26, 1, 0, 1.25], [.86, .85, .83, .62, .34, .8, 0, 1], [.010, .010, .012, 0, .62, 0, 0, .6], [.78, .79, .78, 0, .32, 0, 0, .8], [.88, .89, .91, 1, .09, 0, 0, 1],
  [.62, .63, .65, 1, .32, 0, 0, 1], [.36, .34, .32, 1, .38, 0, 0, 1], [.022, .023, .026, 0, .34, 0, 0, 1], [.015, .02, .045, .6, .05, 0, 0, 1.4], [.62, .26, .09, .1, .5, 0, 0, .8],
  [.80, .46, .12, 1, .38, 0, 0, 1], [.76, .76, .74, 0, .45, 0, 0, .8], [.03, .05, .14, .3, .16, 0, 1, 1.1], [.055, .056, .062, 1, .36, 1, 0, 1.2], [.55, .55, .51, .18, .5, .45, 0, .8]];

/* ------------------------------------------------------------------ geometría */
function esfera(nLat, nLon) {
  const P = [], UV = [], I = [];
  for (let i = 0; i <= nLat; i++) {
    const lat = 90 - 180 * i / nLat;
    for (let j = 0; j <= nLon; j++) { const lon = -180 + 360 * j / nLon; P.push(...dirLL(lat, lon)); UV.push(j / nLon, mercY(lat)); }
  }
  for (let i = 0; i < nLat; i++) for (let j = 0; j < nLon; j++) {
    const a = i * (nLon + 1) + j, b = a + nLon + 1;
    I.push(a, b, a + 1, a + 1, b, b + 1);
  }
  return { aP: new Float32Array(P), aUV: new Float32Array(UV), I: new Uint16Array(I) };
}
function estrellas(rnd) {
  const P = [], E = [], n = 1700;
  const plano = uni([rnd() - .5, rnd() - .5, rnd() - .5]);          // vía láctea, distinta para cada punto
  for (let i = 0; i < n; i++) {
    let d = uni([rnd() * 2 - 1, rnd() * 2 - 1, rnd() * 2 - 1]);
    const banda = i < n * .45;
    if (banda) { d = uni(sum(d, esc(plano, -pp(d, plano) * (.85 + rnd() * .14)))); }
    const m = Math.pow(rnd(), banda ? 5 : 3.2);
    P.push(...d); E.push(.9 + m * 3.4, banda ? .25 + m * .7 : .35 + m * .65, rnd(), rnd());
  }
  return { aP: new Float32Array(P), aE: new Float32Array(E) };
}
/* Lee un .sat (los escribe exportar.py desde Blender): metros, X adelante, Y a un lado, Z hacia arriba (cenit). La cámara mira hacia -Z. */
function leerSat(a) {
  const v = new DataView(a), n = v.getUint32(4, true), m = JSON.parse(new TextDecoder().decode(new Uint8Array(a, 8, n)));
  let o = 8 + n;
  m.partes = m.partes.map(({ pivote, vertices: k, indices }) => {
    const p = new Int16Array(a, o, k * 4), b = new Int8Array(a, o + k * 8, k * 4), s = new Uint8Array(a, o + k * 8, k * 4), u = new Int16Array(a, o + k * 12, k * 2), I = new Uint16Array(a, o + k * 16, indices);
    o += k * 16 + Math.ceil(indices / 2) * 4;
    const aP = new Float32Array(k * 3), aN = new Float32Array(k * 3), aM = new Float32Array(k * 4);
    for (let i = 0; i < k; i++) {
      for (let j = 0; j < 3; j++) { aP[i * 3 + j] = p[i * 4 + j] / 1000; aN[i * 3 + j] = b[i * 4 + j] / 127; }
      aM[i * 4] = p[i * 4 + 3]; aM[i * 4 + 1] = u[i * 2] / 328; aM[i * 4 + 2] = u[i * 2 + 1] / 168; aM[i * 4 + 3] = s[i * 4 + 3] / 255;      // el dibujo de celdas mide 32.8 x 16.8 cm
    }
    return { pivote, datos: { aP, aN, aM, I } };
  });
  return m;
}
/* Elementos orbitales de CelesTrak (los empaca motor/orbitas.py) llevados a este momento con la deriva media por el achatamiento de la Tierra.
   Los enlaces son dibujo: unen vecinos del mismo plano y del plano de al lado, que se mueven juntos y por eso la red no se rompe. */
function leerRed(a, ms) {
  const v = new DataView(a), n = v.getUint32(4, true), P = 2 * PI, mod = x => ((x % P) + P) % P;
  if (v.getUint32(0, true) !== 0x314f4d47 || a.byteLength < 8 + n * 36) throw new Error('órbitas');
  const O = new Float32Array(n * 4), Q = new Float32Array(n * 4), S = [];
  for (let i = 0, o = 8; i < n; i++, o += 36) {
    const dt = ms / 1000 - v.getFloat64(o, true), w = v.getFloat32(o + 8, true) * P / 86400, e = v.getFloat32(o + 12, true), inc = rad(v.getFloat32(o + 16, true));
    const sa = Math.cbrt(398600.4418 / (w * w)), k = 1.5 * 1.08262668e-3 * (6378.137 / (sa * (1 - e * e))) ** 2 * w, ci = Math.cos(inc), si2 = 1 - ci * ci;
    const nodo = mod(rad(v.getFloat32(o + 20, true)) - k * ci * dt), per = mod(rad(v.getFloat32(o + 24, true)) + k * (2 - 2.5 * si2) * dt), M = mod(rad(v.getFloat32(o + 28, true)) + w * dt), tipo = v.getUint8(o + 32);
    O.set([sa, e, inc, nodo], i * 4); Q.set([per, M, w + k * (2 - 2.5 * si2), tipo], i * 4);
    S.push({ i, sa, inc, nodo, u: mod(per + M) });
  }
  const capas = new Map(), I = [], salto = rad(2.5), dif = (x, y) => { const d = mod(x - y); return d > PI ? d - P : d; };
  for (const s of S) { const c = Math.round(grad(s.inc) * 2) + '|' + Math.round(s.sa / 15), g = capas.get(c) || capas.set(c, new Map()).get(c), p = Math.floor(s.nodo / salto); (g.get(p) || g.set(p, []).get(p)).push(s); }
  for (const g of capas.values()) for (const [p, l] of g) {
    l.sort((x, y) => x.u - y.u);
    if (l.length > 2) l.forEach((s, j) => { const q = l[(j + 1) % l.length], d = mod(q.u - s.u); if (d > .004 && d < .45) I.push(s.i, q.i); });
    for (let k = 1; k <= 4; k++) {                                    // el plano vecino más próximo de la misma capa
      const w = g.get((p + k) % 144); if (!w) continue;
      for (const s of l) { let mejor = null, m = .22; for (const q of w) { const d = Math.abs(dif(q.u, s.u)); if (d < m) { m = d; mejor = q; } } if (mejor) I.push(s.i, mejor.i); }
      break;
    }
  }
  return { n, O, Q, I: new Uint32Array(I), t0: ms };
}
/* Lámina arrugada: celdas de Voronoi, cada una con su inclinación. Se repite sin costura. */
function laminaRepetible(rnd, n = 256) {
  const datos = new Uint8Array(n * n * 4), capas = [[7, .62], [17, .38]].map(([k, peso]) => ({ k, peso, p: Array.from({ length: k * k }, () => [rnd(), rnd(), rnd(), rnd(), rnd(), rnd()]) }));
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const s = [0, 0, 0, 0];
    for (const { k, peso, p } of capas) {
      const x = i * k / n, y = j * k / n, xi = x | 0, yi = y | 0; let d0 = 9, q = null;
      for (let b = -1; b <= 1; b++) for (let a = -1; a <= 1; a++) { const c = p[((yi + b + k) % k) * k + (xi + a + k) % k], d = (xi + a + c[0] - x) ** 2 + (yi + b + c[1] - y) ** 2; if (d < d0) { d0 = d; q = c; } }
      for (let c = 0; c < 4; c++) s[c] += q[c + 2] * peso;
    }
    datos.set(s.map(v => v * 255), (j * n + i) * 4);
  }
  return { datos, ancho: n, alto: n };
}
/* 4 x 4 celdas solares con su tono, sus dedos de plata y el pasillo entre ellas. Alfa: qué tan metálico es. */
function celdasRepetibles(rnd, n = 256) {
  const datos = new Uint8Array(n * n * 4), tono = Array.from({ length: 16 }, () => .75 + rnd() * .55), t = n / 4;
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const x = i % t, y = j % t, k = tono[(j / t | 0) * 4 + (i / t | 0)], linea = x < 1.6 || y < 2.6, esq = Math.min(x, t - x) + Math.min(y, t - y) * .5 < 6, dedo = x % 8 < 1.1, barra = Math.abs(y - t / 2) < 1.2;
    const c = linea || esq ? [96, 98, 104, 160] : dedo || barra ? [44, 50, 78, 150] : [5 * k, 9 * k, 33 * k, 70];
    datos.set(c, (j * n + i) * 4);
  }
  return { datos, ancho: n, alto: n };
}
/* Ruido que se repite sin costura: el detalle fino de las nubes. */
function ruidoRepetible(rnd, n = 256) {
  const s = new Float32Array(n * n); let a = .5;
  for (let p = 8; p <= 128; p *= 2, a *= .55) {
    const g = Float32Array.from({ length: p * p }, rnd), l = (x, y) => g[(y % p) * p + x % p];
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      const x = i * p / n, y = j * p / n, xi = x | 0, yi = y | 0, u = suave(x - xi), v = suave(y - yi);
      s[j * n + i] += a * lerp(lerp(l(xi, yi), l(xi + 1, yi), u), lerp(l(xi, yi + 1), l(xi + 1, yi + 1), u), v);
    }
  }
  let lo = 1e9, hi = -1e9; for (const x of s) { lo = Math.min(lo, x); hi = Math.max(hi, x); }
  const datos = new Uint8Array(n * n * 4);
  for (let i = 0; i < s.length; i++) { const v = (s[i] - lo) / (hi - lo) * 255; datos[i * 4] = datos[i * 4 + 1] = datos[i * 4 + 2] = v; datos[i * 4 + 3] = 255; }
  return { datos, ancho: n, alto: n };
}

/* ------------------------------------------------------------------ carga de teselas */
const lienzo = (w, h) => { if (typeof OffscreenCanvas !== 'undefined') return new OffscreenCanvas(w, h); const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
let enVuelo = 0; const cola = [];
async function turno(fn) {
  if (enVuelo >= 6) await new Promise(r => cola.push(r));
  enVuelo++;
  try { return await fn(); } finally { enVuelo--; cola.shift()?.(); }
}
const bitmap = async url => turno(async () => {
  const r = await fetch(url, { mode: 'cors' });
  if (!r.ok) throw new Error(r.status);
  return createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
});
/* Mosaico de nx×ny teselas desde (x0, y0) al nivel z. Una tesela que falla se toma ampliada del nivel anterior. */
async function mosaico(z, x0, y0, nx, ny, url, leer = false, fondo = '') {
  const n = 2 ** z, c = lienzo(nx * 256, ny * 256), g = c.getContext('2d', leer ? { willReadFrequently: true } : undefined);
  g.fillStyle = fondo || (leer ? '#800000' : '#0b1a2a'); g.fillRect(0, 0, c.width, c.height);
  let buenas = 0;
  await Promise.all(Array.from({ length: nx * ny }, async (_, k) => {
    const tx = ((x0 + k % nx) % n + n) % n, ty = y0 + Math.floor(k / nx);
    if (ty < 0 || ty >= n) return;
    for (let d = 0; d <= 3 && z - d >= 0; d++) {
      try {
        const img = await bitmap(url(z - d, tx >> d, ty >> d)), lado = 256 / 2 ** d;
        g.imageSmoothingEnabled = !leer;
        g.drawImage(img, (tx - ((tx >> d) << d)) * lado, (ty - ((ty >> d) << d)) * lado, lado, lado, (k % nx) * 256, Math.floor(k / nx) * 256, 256, 256);
        img.close?.(); buenas++; return;
      } catch { /* se intenta el nivel anterior */ }
    }
  }));
  return buenas ? c : null;
}
function cajaTeselas(lat, lon, z, nx, ny = nx) {
  const N = 2 ** z, fx = mercX(lon) * N, fy = mercY(lat) * N;
  const x0 = Math.round(fx) - nx / 2, y0 = Math.max(0, Math.min(N - ny, Math.round(fy) - ny / 2));
  return { z, x0, y0, caja: [x0 / N, y0 / N, (x0 + nx) / N, (y0 + ny) / N] };
}

/* ------------------------------------------------------------------ motor */
function crearMotor() {
  let gl = null, hud = null, g2 = null, W = 1, H = 1, dpr = 1, vis = .62, calidad = 1, dprGL = 1;
  let prog = {}, buf = {}, tex = {}, ext = null, corriendo = false, gen = 0, tUltimo = 0, tiempos = [], tCalidad = 0;
  const MINIMA = .35;                                                // menos resolución que esta ya se nota demasiado
  let modo = 'auto', tHud = 0, vallas = [], techo = 1, tSubida = -1e9;
  let precarga = null, velo = null, cuadros = 0, tFps = 0, base = '', nieve = null;
  const S = { log: [] };
  const rnd0 = azar(7);

  /* ---------- WebGL */
  function compilar(vs, fs) {
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; };
    const p = gl.createProgram();
    gl.attachShader(p, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {}, a = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const x = gl.getActiveUniform(p, i); u[x.name.replace('[0]', '')] = gl.getUniformLocation(p, x.name); }
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_ATTRIBUTES); i++) { const x = gl.getActiveAttrib(p, i); a[x.name] = gl.getAttribLocation(p, x.name); }
    return { p, u, a };
  }
  function malla(datos) {
    const m = { b: {}, n: datos.I ? datos.I.length : 0 };
    for (const [k, v] of Object.entries(datos)) {
      if (k === 'I') { m.i = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, m.i); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, v, gl.STATIC_DRAW); continue; }
      const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, v, gl.STATIC_DRAW);
      m.b[k] = { b, n: v.length };
    }
    m.cuenta = datos.aP.length / 3;
    return m;
  }
  const tamanos = { aO: 4, aQ: 4, aP: 3, aN: 3, aUV: 2, aM: 4, aE: 4 };
  let activos = new Set();
  function usar(p, m) {
    gl.useProgram(p.p);
    const nuevos = new Set();
    for (const [k, loc] of Object.entries(p.a)) {
      const b = m.b[k]; if (!b) continue;
      gl.bindBuffer(gl.ARRAY_BUFFER, b.b); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, tamanos[k], gl.FLOAT, false, 0, 0); nuevos.add(loc);
    }
    for (const l of activos) if (!nuevos.has(l)) gl.disableVertexAttribArray(l);
    activos = nuevos;
    if (m.i) gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, m.i);
  }
  function textura(fuente, { repetir = false, alto = false, crudo = null } = {}) {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    if (crudo) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, crudo.ancho, crudo.alto, 0, gl.RGBA, gl.UNSIGNED_BYTE, crudo.datos);
    else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, fuente);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    const w = repetir ? gl.REPEAT : gl.CLAMP_TO_EDGE;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, w); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, alto ? gl.REPEAT : gl.CLAMP_TO_EDGE);
    if (ext) gl.texParameterf(gl.TEXTURE_2D, ext.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(ext.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
    return t;
  }
  function vacia(color = [11, 26, 42, 255]) {
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(color));
    return t;
  }
  function iniciarGL(canvas) {
    const op = { antialias: true, alpha: false, depth: true, powerPreference: 'high-performance', desynchronized: true, preserveDrawingBuffer: false };
    gl = canvas.getContext('webgl2', op) || canvas.getContext('webgl', op);      // WebGL 2 por sus vallas: dicen cuándo terminó la gráfica
    if (!gl) throw new Error('Sin WebGL');
    ext = gl.getExtension('EXT_texture_filter_anisotropic') || gl.getExtension('WEBKIT_EXT_texture_filter_anisotropic');
    prog.tierra = compilar(VS_TIERRA, FS_TIERRA);
    prog.cerca = compilar(VS_TIERRA, '#define CERCA\n' + FS_TIERRA);   // sin nubes ni tormentas: de cerca nunca se ven
    prog.aire = compilar(VS_TIERRA, FS_AIRE);
    prog.estrellas = compilar(VS_ESTRELLAS, FS_ESTRELLAS);
    prog.parche = compilar(VS_PARCHE, FS_PARCHE);
    prog.sat = compilar(VS_SAT, FS_SAT);
    prog.red = compilar(VS_RED, FS_RED); prog.velo = compilar(VS_VELO, FS_VELO); buf.velo = malla({ aP: new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]) });
    buf.esfera = malla(esfera(90, 180));
    tex.lamina = textura(null, { repetir: true, alto: true, crudo: laminaRepetible(azar(31)) }); tex.celdas = textura(null, { repetir: true, alto: true, crudo: celdasRepetibles(azar(12)) });
    tex.vacia = vacia(); tex.negra = vacia([0, 0, 0, 255]);
  }

  /* La superficie viene comprimida para la gráfica (BC1): ocupa 22 MB en vez de 180. Se sube de lo chico a lo grande, un nivel por turno. */
  async function superficie(de) {
    const x = gl.fenceSync && (gl.getExtension('WEBGL_compressed_texture_s3tc') || gl.getExtension('WEBKIT_WEBGL_compressed_texture_s3tc'));
    if (!x || gl.getParameter(gl.MAX_TEXTURE_SIZE) < 8192) throw new Error('sin BC1');
    const r = await fetch(de('superficie.bc1')); if (!r.ok) throw new Error(r.status);
    const a = await r.arrayBuffer(), v = new DataView(a), w = v.getUint32(4, true), h = v.getUint32(8, true), n = v.getUint32(12, true), t = gl.createTexture(), ini = [];
    for (let i = 0, o = 16; i < n; i++) { ini.push(o); o += Math.max(1, (w >> i) + 3 >> 2) * Math.max(1, (h >> i) + 3 >> 2) * 8; }
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texStorage2D(gl.TEXTURE_2D, n, x.COMPRESSED_RGB_S3TC_DXT1_EXT, w, h);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAX_LEVEL, n - 1); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (ext) gl.texParameterf(gl.TEXTURE_2D, ext.TEXTURE_MAX_ANISOTROPY_EXT, 4);
    for (let i = n - 1; i >= 0; i--) {
      const wi = w >> i, hi = h >> i, fila = Math.max(1, wi + 3 >> 2) * 8, tramo = i ? hi : 1024;             // el nivel mayor, en cuatro partes
      for (let y = 0; y < hi; y += tramo) {
        gl.bindTexture(gl.TEXTURE_2D, t);
        gl.compressedTexSubImage2D(gl.TEXTURE_2D, i, 0, y, wi, Math.min(tramo, hi - y), x.COMPRESSED_RGB_S3TC_DXT1_EXT, new Uint8Array(a, ini[i] + (y >> 2) * fila, fila * Math.max(1, Math.min(tramo, hi - y) + 3 >> 2)));
        if (i < 2) await new Promise(k => setTimeout(k, 20));
      }
    }
    tex.global = t;
  }
  /* ---------- recursos que no dependen del punto (se precargan una vez) */
  function precargar() {
    if (precarga) return precarga;
    precarga = (async () => {
      const t0 = ahora(), de = n => new URL('tierra/' + n, base || self.location.href).href;
      tex.ruido = textura(null, { repetir: true, alto: true, crudo: ruidoRepetible(azar(99)) });
      const red = traerRed().catch(e => console.warn('orbita red', e));    // sin ella queda la búsqueda sencilla
      const cap = bitmap(de('capas.jpg')).then(b => { tex.capas = textura(b, { repetir: true }); b.close?.(); });
      await superficie(de).catch(async () => { const b = await bitmap(de('superficie.jpg')); tex.global = textura(b, { repetir: true }); b.close?.(); });
      tex.tGlobal = ahora();
      await cap; await red;
      return ahora() - t0;
    })().catch(e => { precarga = null; throw e; });
    return precarga;
  }

  /* ---------- recursos del punto */
  let zonaClave = '', capas = {}, parche = null;
  async function prepararZona(o, r, nivel) {
    const clave = `${o.lat.toFixed(5)},${o.lon.toFixed(5)},${r.ancho_km.toFixed(3)},${nivel}`;
    if (clave === zonaClave) return;
    zonaClave = clave;
    for (const c of Object.values(capas)) if (c.tex) gl.deleteTexture(c.tex);
    capas = {}; parche = null;
    const lado = Math.max(r.ancho_km, r.alto_km);
    const zL = Math.max(4, Math.min(nivel || 17, 18, Math.round(Math.log2(40075 * Math.cos(rad(o.lat)) / (lado * .8)))));
    const NX = 8, NY = gl.fenceSync ? 6 : 8;                           // lo nítido cubre la pantalla entera, también en monitores anchos
    const pedir = async (nombre, z, nx = 4, ny = 4) => {
      const c = cajaTeselas(o.lat, o.lon, Math.max(3, z), nx, ny);
      const img = await mosaico(c.z, c.x0, c.y0, nx, ny, ESRI);
      if (img && clave === zonaClave) capas[nombre] = { tex: textura(img), caja: c.caja, t: ahora(), z: c.z };
    };
    const terreno = (async () => {
      const zT = Math.min(14, zL - 1), N = 2 ** zT, c = cajaTeselas(o.lat, o.lon, zL, NX, NY);
      const x0 = Math.floor(c.caja[0] * N), y0 = Math.floor(c.caja[1] * N), x1 = Math.ceil(c.caja[2] * N), y1 = Math.ceil(c.caja[3] * N);
      const img = await mosaico(zT, x0, y0, x1 - x0, y1 - y0, TERRARIUM, true);
      if (!img) return null;
      const px = img.getContext('2d').getImageData(0, 0, img.width, img.height).data, alt = new Float32Array(img.width * img.height);
      for (let i = 0; i < alt.length; i++) alt[i] = px[i * 4] * 256 + px[i * 4 + 1] + px[i * 4 + 2] / 256 - 32768;
      return { alt, w: img.width, h: img.height, caja: [x0 / N, y0 / N, x1 / N, y1 / N] };
    })().catch(() => null);
    if (S.altSol < .12) (async () => {                                // luces de las ciudades cercanas: solo hacen falta de noche
      const L = cajaTeselas(o.lat, o.lon, Math.max(4, Math.min(8, zL - 2)), 4), img = await mosaico(L.z, L.x0, L.y0, 4, 4, LUCES, false, '#000');
      if (img && clave === zonaClave) capas.luz = { tex: textura(img), caja: L.caja, t: ahora() };
    })().catch(() => null);
    await Promise.all([pedir('d0', Math.min(5, zL - 5)), pedir('d1', zL - 4), pedir('local', zL, NX, NY), pedir('d2', zL - 2)].map(p => p.catch(() => null)));
    const dem = await terreno;
    if (clave !== zonaClave || !capas.local) return;
    parche = construirParche(capas.local.caja, dem, r, o);
    parche.caja = capas.local.caja; parche.malla = malla(parche.datos); parche.datos = null; parche.t = ahora();
  }
  function construirParche(caja, dem, r, o) {
    const N = 176, M = 132, [x0, y0, x1, y1] = caja;
    const altura = (mx, my) => {
      if (!dem) return 0;
      const fx = (mx - dem.caja[0]) / (dem.caja[2] - dem.caja[0]) * (dem.w - 1), fy = (my - dem.caja[1]) / (dem.caja[3] - dem.caja[1]) * (dem.h - 1);
      const i = Math.max(0, Math.min(dem.w - 2, Math.floor(fx))), j = Math.max(0, Math.min(dem.h - 2, Math.floor(fy))), u = sat(fx - i), v = sat(fy - j);
      const a = dem.alt, k = j * dem.w + i;
      return Math.max(-500, lerp(lerp(a[k], a[k + 1], u), lerp(a[k + dem.w], a[k + dem.w + 1], u), v));
    };
    const h0 = altura(mercX(o.lon), mercY(o.lat));
    // exageración según el desnivel de la zona: lo plano se realza, la alta montaña queda casi real
    let lo = 1e9, hi = -1e9;
    for (let j = 0; j <= 16; j++) for (let i = 0; i <= 16; i++) { const h = altura(lerp(mercX(r.oeste), mercX(r.este), i / 16), lerp(mercY(r.norte), mercY(r.sur), j / 16)); lo = Math.min(lo, h); hi = Math.max(hi, h); }
    const ex = Math.max(1, Math.min(2.4, .16 * Math.max(r.ancho_km, r.alto_km) * 1000 / Math.max(1, hi - lo)));
    const centro = esc(dirLL(o.lat, o.lon), R + h0 * ex / 1000);
    const pos = new Float64Array((N + 1) * (M + 1) * 3), P = new Float32Array(pos.length), Nn = new Float32Array(pos.length), UV = new Float32Array((N + 1) * (M + 1) * 2);
    let hMin = 1e9, hMax = -1e9;
    for (let j = 0; j <= M; j++) for (let i = 0; i <= N; i++) {
      const mx = lerp(x0, x1, i / N), my = lerp(y0, y1, j / M), h = altura(mx, my), k = j * (N + 1) + i;
      hMin = Math.min(hMin, h); hMax = Math.max(hMax, h);
      const p = res(esc(dirLL(latDeY(my), mx * 360 - 180), R + h * ex / 1000), centro);
      pos[k * 3] = p[0]; pos[k * 3 + 1] = p[1]; pos[k * 3 + 2] = p[2];
      UV[k * 2] = i / N; UV[k * 2 + 1] = j / M;
    }
    const en = k => [pos[k * 3], pos[k * 3 + 1], pos[k * 3 + 2]];
    for (let j = 0; j <= M; j++) for (let i = 0; i <= N; i++) {
      const k = j * (N + 1) + i;
      const dx = res(en(j * (N + 1) + Math.min(N, i + 1)), en(j * (N + 1) + Math.max(0, i - 1)));
      const dy = res(en(Math.min(M, j + 1) * (N + 1) + i), en(Math.max(0, j - 1) * (N + 1) + i));
      const n = uni(cruz(dy, dx));
      P.set(en(k), k * 3); Nn.set(n, k * 3);
    }
    const I = new Uint16Array(N * M * 6);
    let q = 0;
    for (let j = 0; j < M; j++) for (let i = 0; i < N; i++) { const a = j * (N + 1) + i, b = a + N + 1; I.set([a, b, a + 1, a + 1, b, b + 1], q); q += 6; }
    const zona = [(mercX(r.oeste) - x0) / (x1 - x0), (mercY(r.norte) - y0) / (y1 - y0), (mercX(r.este) - x0) / (x1 - x0), (mercY(r.sur) - y0) / (y1 - y0)];
    const arriba = uni(centro);
    return { datos: { aP: P, aN: Nn, aUV: UV, I }, centro, zona, arriba, hMin, hMax, h0, ex };
  }

  /* ---------- escena */
  /* Órbita heliosíncrona (98°) que pasa a un lado del punto. Cada relevo es otro paso: otro lado, otro rumbo, otra cámara. */
  function nuevoPaso(o, rnd, previo) {
    const desc = previo ? (rnd() < .6 ? !previo.desc : previo.desc) : rnd() < .75, cosLat = Math.max(.15, Math.cos(rad(o.lat)));
    const az0 = Math.asin(Math.max(-1, Math.min(1, Math.cos(rad(98)) / cosLat))), rumbo = desc ? PI - az0 : az0;
    const d = uni(sum(esc(o.norte, Math.cos(rumbo)), esc(o.este, Math.sin(rumbo))));
    return { desc, d, lado: previo ? -previo.lado : rnd() < .5 ? -1 : 1, fueraNadir: rad(12 + rnd() * 13), persecucion: { lado: 0, toma: TOMAS[S.iToma = (S.iToma == null ? Math.floor(rnd() * TOMAS.length) : S.iToma + 1 + Math.floor(rnd() * (TOMAS.length - 1))) % TOMAS.length] } };
  }
  /* Cuánto del paso sirve: hasta que la cámara tendría que mirar a más de 38° de la vertical. En radianes de órbita a cada lado. */
  function medioPaso(alt) {
    const lim = Math.asin(Math.min(1, (R + alt) / R * Math.sin(rad(38)))) - rad(38), cruce = alt * Math.tan(S.esc.fueraNadir) / R;
    return Math.sqrt(Math.max(.02 ** 2, lim * lim - cruce * cruce));
  }
  const ACEL = 3;                                                     // el paso real dura casi tres minutos; aquí, uno
  const omega = () => (S.mision?.base.vel || 7.5) / (R + S.alt) * ACEL / 1000;     // radianes por milisegundo
  function nuevaEscena(m) {
    const rnd = azar(semillaDe(m.lat, m.lon));
    const o = { lat: m.lat, lon: m.lon, dir: dirLL(m.lat, m.lon) };
    o.este = uni(cruz([0, 0, 1], o.dir)); if (!isFinite(o.este[0])) o.este = [0, 1, 0];
    o.norte = cruz(o.dir, o.este);
    const sol = solEn(m.fecha);                                       // el sol de este momento, con la hora de la computadora
    const paso = nuevoPaso(o, rnd);
    const estrellasRnd = azar(semillaDe(m.lon, m.lat));
    if (buf.estrellas) { for (const b of Object.values(buf.estrellas.b)) gl.deleteBuffer(b.b); }
    buf.estrellas = malla(estrellas(estrellasRnd));
    return {
      o, sol, rnd, ...paso,
      inicio: uni(giro(giro(o.dir, [0, 0, 1], -(.9 + rnd() * .7)), o.este, (rnd() - .5) * .6)),
      candidatas: Array.from({ length: 5 }, () => ({ n: uni([rnd() - .5, rnd() - .5, rnd() - .5]), fase: rnd() * PI * 2, vel: .00009 + rnd() * .00006, alt: 500 + rnd() * 700 })),
      rotNub: rnd(),
    };
  }
  function orbita(alt) {
    const E = S.esc, ag = E.lado * (alt * Math.tan(E.fueraNadir)) / R;
    const a = uni(sum(esc(E.o.dir, Math.cos(ag)), esc(cruz(E.d, E.o.dir), Math.sin(ag))));
    return { a, b: E.d, r: R + alt };
  }
  function satEn(th, alt) {
    const ob = orbita(alt);
    const P = esc(sum(esc(ob.a, Math.cos(th)), esc(ob.b, Math.sin(th))), ob.r);
    const T = uni(sum(esc(ob.a, -Math.sin(th)), esc(ob.b, Math.cos(th))));
    const U = uni(P);
    return { P, T, U, Y: cruz(U, T) };
  }
  const theta = t => S.th0 + omega() * (t - S.tTh);                  // el satélite nunca se detiene
  function acomodar(faltan) { S.th0 = -medioPaso(S.alt) * .94 - omega() * faltan; S.tTh = ahora(); }     // llega al alcance justo cuando la cámara enciende
  function objetivo() { return parche ? sum(parche.centro, [0, 0, 0]) : esc(S.esc.o.dir, R); }

  /* ---------- poses de cámara */
  function poseAmplia(t) {
    const E = S.esc, k = suave((t - S.t0) / 6500);
    const d = slerp(E.inicio, uni(sum(E.o.dir, esc(E.o.norte, -.25))), k);
    return { pos: esc(d, R * 4.7), fwd: esc(d, -1), up: [0, 0, 1], fov: rad(36) };
  }
  /* Tomas: ángulo alrededor del satélite (0 atrás, giro en radianes), altura y distancia en radios del modelo, de principio a fin. */
  const TOMAS = [
    { a: [.75, 1.25], h: [.50, .36], d: [2.5, 2.1], f: 58 },          // tres cuartos por detrás, acercándose
    { a: [2.35, 1.75], h: [.62, .30], d: [2.7, 2.2], f: 54 },         // tres cuartos por delante
    { a: [1.55, 1.95], h: [-.10, .42], d: [2.3, 2.5], f: 60 },        // sube desde abajo de costado
    { a: [.35, .95], h: [1.15, .60], d: [2.6, 2.2], f: 56 },          // grúa: baja desde arriba
    { a: [2.75, 2.15], h: [.20, .46], d: [1.9, 2.6], f: 64 },         // pasa de frente y se aleja
    { a: [1.15, .55], h: [.34, .50], d: [3.3, 2.0], f: 48 },          // teleobjetivo que cierra
  ];
  function posePersecucion(t, s) {
    const c = S.esc.persecucion, q = c.toma, k = suave((t - S.tToma) / 9000), va = v => lerp(v[0], v[1], k);
    const rad_ = Math.max(5.4, Math.min(9.5, S.radioSat || 6)), a = va(q.a) + (t - S.tToma) * .000012, d = va(q.d) * rad_;
    if (!c.lado) {                                                    // del lado que da el sol, para que se vean los materiales
      const sol = S.esc.sol, y = pp(sol, s.Y); c.lado = Math.abs(y) < .12 ? (S.esc.rnd() < .5 ? -1 : 1) : Math.sign(y);
    }
    const off = sum(sum(esc(s.T, -Math.cos(a) * d), esc(s.Y, Math.sin(a) * d * c.lado)), esc(s.U, va(q.h) * rad_));
    const pos = sum(s.P, esc(off, .001));
    const fwd = uni(mezcla(uni(res(s.P, pos)), uni(res(objetivo(), pos)), .13));
    return { pos, fwd, up: s.U, fov: rad(q.f) };
  }
  function enfoque(pos) {
    const r = S.zona, ob = objetivo(), dist = largo(res(ob, pos));
    const w = r.ancho_km * .5 * 1.38, h = r.alto_km * .5 * 1.38, asp = W / (H * vis);
    return 2 * Math.atan(Math.max(w, h * asp * .9) / dist);
  }
  function posePOV(t, s) {
    const pos = sum(s.P, esc(s.U, -.0015)), ob = objetivo();
    let fov = enfoque(pos);
    if (S.rezoom >= 0) { const k = sat((t - S.rezoom) / 3600); fov *= 1 + 5 * Math.sin(PI * k) ** 2; if (k >= 1) S.rezoom = -1; }
    return { pos, fwd: uni(res(ob, pos)), up: S.esc.o.norte, fov };
  }
  function mezclarPose(A, B, k, retrasoFov = 0, giroAntes = 1) {
    const kp = 1 - (Math.exp(-5.5 * sat(k)) - Math.exp(-5.5)) / (1 - Math.exp(-5.5));
    const s = suave(k * giroAntes), sf = suave((k - retrasoFov) / (1 - retrasoFov));
    return {
      pos: sum(B.pos, esc(res(A.pos, B.pos), 1 - kp)),
      fwd: slerp(uni(A.fwd), uni(B.fwd), s), up: slerp(uni(A.up), uni(B.up), s),
      fov: Math.exp(lerp(Math.log(A.fov), Math.log(B.fov), sf)),
    };
  }
  function camara(t, s) {
    const f = S.fase, k = (t - S.tf);
    if (f === 'busqueda' || f === 'encontrado') return poseAmplia(t);
    if (f === 'acercar') return mezclarPose(poseAmplia(t), posePersecucion(t, s), k / S.dur.acercar);
    if (f === 'enlace') return posePersecucion(t, s);
    if (f === 'picada') return mezclarPose(posePersecucion(t, s), posePOV(t, s), k / S.dur.picada, .3, 1.7);
    if (f === 'salida') return mezclarPose(poseAmplia(t), S.poseFija, 1 - k / S.dur.salida);
    if (f === 'relevo') return poseAmplia(t);
    return posePOV(t, s);
  }

  /* ---------- dibujo */
  /* Qué parte del cielo entra en el encuadre: si todo es suelo despejado junto al objetivo, sobran las nubes y la atmósfera. */
  function encuadre(pose, w, h) {
    const d = largo(pose.pos), medio = Math.atan(Math.tan(pose.fov / 2) * Math.hypot(1, h / w) * (1 + Math.abs(1 - vis)));
    const a = Math.acos(Math.max(-1, Math.min(1, pp(pose.fwd, esc(pose.pos, -1 / d))))) + medio;
    if (a > 1.2 || d * Math.sin(a) > R * .8) return { cerca: false, aire: true };
    const suelo = Math.asin(d / R * Math.sin(a)) - a, aObj = Math.acos(Math.max(-1, Math.min(1, pp(uni(pose.pos), S.esc.o.dir))));
    return { cerca: suelo >= 0 && 2 * medio * (d - R) / R / Math.cos(a) ** 2 < .04 && aObj < .3, aire: false };
  }
  function dibujarTierra(PV, cam, conParche, t, alfaParche, fov, enc) {
    const p = enc.cerca ? prog.cerca : prog.tierra; usar(p, buf.esfera);
    const E = S.esc;
    gl.uniformMatrix4fv(p.u.uMVP, false, new Float32Array(mul(PV, mover(esc(cam, -1)))));
    gl.uniform1f(p.u.uRadio, R);
    const listo = c => c ? sat((t - c.t) / 700) : 0;
    const ligar = (u, unidad, c) => { gl.activeTexture(gl.TEXTURE0 + unidad); gl.bindTexture(gl.TEXTURE_2D, c ? c.tex : tex.vacia); gl.uniform1i(u, unidad); };
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex.global || tex.vacia); gl.uniform1i(p.u.uG, 0);
    ligar(p.u.uD0, 1, capas.d0); ligar(p.u.uD1, 2, capas.d1); ligar(p.u.uD2, 3, capas.d2);
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, tex.capas || tex.negra); gl.uniform1i(p.u.uCap, 4);
    if (p.u.uRui) { gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, tex.ruido || tex.negra); gl.uniform1i(p.u.uRui, 5); }
    gl.activeTexture(gl.TEXTURE6); gl.bindTexture(gl.TEXTURE_2D, capas.luz?.tex || tex.negra); gl.uniform1i(p.u.uLuzZ, 6);
    gl.uniform4fv(p.u.uBL, capas.luz?.caja || [0, 0, 1, 1]); gl.uniform1f(p.u.uHayLuz, listo(capas.luz)); gl.uniform1f(p.u.uT, (t * .001) % 1000); gl.uniform1f(p.u.uLejos, suave((fov - .03) / .15));      // de cerca, las luces de 500 m por píxel serían manchas
    const caja = c => c ? c.caja : [0, 0, 1, 1];
    gl.uniform4fv(p.u.uB0, caja(capas.d0)); gl.uniform4fv(p.u.uB1, caja(capas.d1)); gl.uniform4fv(p.u.uB2, caja(capas.d2));
    gl.uniform4f(p.u.uListo, tex.global ? sat((t - tex.tGlobal) / 700) : 0, listo(capas.d0), listo(capas.d1), listo(capas.d2));
    gl.uniform3fv(p.u.uSol, E.sol); gl.uniform3fv(p.u.uCam, cam); gl.uniform3fv(p.u.uObj, E.o.dir); gl.uniform1f(p.u.uR, R);
    const altCam = largo(cam) - R;
    gl.uniform1f(p.u.uNubes, tex.capas ? sat((altCam - 60) / 900) : 0);
    gl.uniform1f(p.u.uRotNub, E.rotNub + t * 2e-7); gl.uniform1f(p.u.uClaro, .045); gl.uniform1f(p.u.uGrano, 1 - suave((altCam - 1500) / 9000));
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.disable(gl.BLEND); gl.enable(gl.CULL_FACE); gl.cullFace(gl.BACK); gl.frontFace(gl.CCW);
    gl.drawElements(gl.TRIANGLES, buf.esfera.n, gl.UNSIGNED_SHORT, 0);
    // atmósfera
    if (enc.aire) {
    const a = prog.aire; usar(a, buf.esfera);
    gl.uniformMatrix4fv(a.u.uMVP, false, new Float32Array(mul(PV, mover(esc(cam, -1)))));
    gl.uniform1f(a.u.uRadio, R + 110); gl.uniform1f(a.u.uR, R); gl.uniform1f(a.u.uH, 110); gl.uniform1f(a.u.uGrosor, 7.5 + 22 * suave((altCam - 1500) / 12000));     // de lejos el aire real mediría menos de un píxel
    gl.uniform3fv(a.u.uCam, cam); gl.uniform3fv(a.u.uSol, E.sol);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.depthMask(false);
    gl.drawElements(gl.TRIANGLES, buf.esfera.n, gl.UNSIGNED_SHORT, 0);
    gl.depthMask(true);
    }
    if (conParche && parche && alfaParche > .01) {
      gl.clear(gl.DEPTH_BUFFER_BIT);
      const q = prog.parche; usar(q, parche.malla);
      gl.uniformMatrix4fv(q.u.uMVP, false, new Float32Array(mul(PV, mover(res(parche.centro, cam)))));
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, capas.local.tex); gl.uniform1i(q.u.uTex, 0);
      gl.uniform3fv(q.u.uSol, E.sol); gl.uniform4fv(q.u.uZona, parche.zona);
      gl.uniform1f(q.u.uLuz, Math.max(0, pp(parche.arriba, E.sol)));
      gl.uniform1f(q.u.uBarrido, S.barrido); gl.uniform1f(q.u.uDir, S.sentido);
      gl.uniform1f(q.u.uAlfa, alfaParche * sat((t - parche.t) / 600));
      gl.activeTexture(gl.TEXTURE6); gl.bindTexture(gl.TEXTURE_2D, capas.luz?.tex || tex.negra); gl.uniform1i(q.u.uLuzZ, 6);
      gl.uniform4fv(q.u.uBL, capas.luz?.caja || [0, 0, 1, 1]); gl.uniform4fv(q.u.uCaja, parche.caja); gl.uniform1f(q.u.uHayLuz, listo(capas.luz));
      gl.uniform3fv(q.u.uArriba, parche.arriba); gl.uniform1f(q.u.uAltSol, S.altSol); gl.uniform1f(q.u.uIR, S.ir); gl.uniform1f(q.u.uRadar, S.radar);
      gl.uniform1f(q.u.uT, (t * .001) % 1000); gl.uniform1f(q.u.uBruma, S.bruma);
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.CULL_FACE);
      gl.drawElements(gl.TRIANGLES, parche.malla.n, gl.UNSIGNED_SHORT, 0);
    }
  }
  function dibujarEstrellas(P, V, t) {
    if (!buf.estrellas) return;
    const p = prog.estrellas; usar(p, buf.estrellas);
    gl.uniformMatrix4fv(p.u.uVP, false, new Float32Array(mul(P, V)));
    gl.uniform1f(p.u.uEsc, dprGL * calidad); gl.uniform1f(p.u.uT, t * .001);
    gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    gl.drawArrays(gl.POINTS, 0, buf.estrellas.cuenta);
    gl.enable(gl.DEPTH_TEST);
  }
  const RAPIDO = 25;                                                  // a velocidad real casi no se notaría que se mueven
  async function traerRed() {
    if (buf.red || !gl.fenceSync) return;                             // los enlaces piden índices de 32 bits (WebGL 2)
    const r = await fetch(new URL('/api/orbitas', base || self.location.href).href); if (!r.ok) throw new Error(r.status);
    const d = leerRed(await r.arrayBuffer(), S.fecha0 || Date.now()), m = { b: {}, n: d.I.length, cuenta: d.n, t0: ahora() };
    for (const [k, v] of [['aO', d.O], ['aQ', d.Q]]) { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, v, gl.STATIC_DRAW); m.b[k] = { b, n: v.length }; }
    m.i = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, m.i); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, d.I, gl.STATIC_DRAW);
    m.datos = d; m.giro = tiempoSideral(d.t0); buf.red = m;
  }
  /* Cuántos están por encima del horizonte del punto en este momento. */
  function sobreElPunto() {
    const { n, O, Q } = buf.red.datos, o = S.esc.o.dir; let c = 0;
    for (let i = 0; i < n; i++) {
      const a = O[i * 4], e = O[i * 4 + 1], q = O[i * 4 + 2], N = O[i * 4 + 3] - buf.red.giro, M = Q[i * 4 + 1], u = Q[i * 4] + M + 2 * e * Math.sin(M), r = a * (1 - e * Math.cos(M)), cu = Math.cos(u), su = Math.sin(u), ci = Math.cos(q);
      if (r * ((Math.cos(N) * cu - Math.sin(N) * su * ci) * o[0] + (Math.sin(N) * cu + Math.cos(N) * su * ci) * o[1] + su * Math.sin(q) * o[2]) > R) c++;
    }
    return c;
  }
  /* Se ve mientras se busca satélite, el primero y cada relevo; al acercarse al elegido se apaga. */
  function alfaRed(t) {
    if (!buf.red) return 0;
    const f = S.fase, k = t - S.tf, entra = suave((t - Math.max(S.t0, buf.red.t0)) / 1400);
    return f === 'busqueda' ? entra : f === 'encontrado' ? entra * (1 - .55 * suave(k / 900)) : f === 'acercar' ? entra * .45 * (1 - suave(k / S.dur.acercar * 1.6)) : f === 'salida' ? .6 * suave(k / S.dur.salida * 1.5 - .5) : f === 'relevo' ? .6 : 0;
  }
  function dibujarRed(PV, cam, t) {
    const a = alfaRed(t); if (a < .01) return;
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    usar(prog.velo, buf.velo); gl.uniform1f(prog.velo.u.uA, .55 * a); gl.drawArrays(gl.TRIANGLES, 0, 3);      // la Tierra se atenúa para que los puntos se lean también de día
    const p = prog.red, T = (t - buf.red.t0) / 1000 * RAPIDO; usar(p, buf.red);
    gl.uniformMatrix4fv(p.u.uVP, false, new Float32Array(PV)); gl.uniform3fv(p.u.uCam, cam); gl.uniform3fv(p.u.uObj, S.esc.o.dir);
    gl.uniform1f(p.u.uT, T); gl.uniform1f(p.u.uGiro, buf.red.giro + 7.2921159e-5 * T); gl.uniform1f(p.u.uEsc, Math.max(1, dprGL * calidad)); gl.uniform1f(p.u.uAlfa, a);
    gl.uniform1f(p.u.uBusca, S.fase === 'busqueda' ? suave((t - S.tf - 2300) / 1500) : 1);
    if (calidad > .5) { gl.uniform1f(p.u.uLinea, 1); gl.drawElements(gl.LINES, buf.red.n, gl.UNSIGNED_INT, 0); }
    gl.uniform1f(p.u.uLinea, 0); gl.drawArrays(gl.POINTS, 0, buf.red.cuenta);
    gl.enable(gl.DEPTH_TEST);
  }
  function marcoSat(s, t) {
    // la cámara apunta al nadir y gira hacia el objetivo durante el enlace
    const ob = objetivo(), haciaObj = uni(res(ob, s.P)), nadir = esc(s.U, -1);
    const k = S.fase === 'busqueda' || S.fase === 'encontrado' || S.fase === 'acercar' ? 0 : S.fase === 'enlace' ? suave((t - S.tf) / 1800) : 1;
    const mira = uni(slerp(nadir, haciaObj, k));
    const Z = esc(mira, -1), X = uni(res(s.T, esc(Z, pp(s.T, Z)))), Y = cruz(Z, X);
    return { X, Y, Z };
  }
  function dibujarSat(PV, cam, s, t, alfa) {
    if (!buf.sat || alfa < .01) return;
    const E = S.esc, { X, Y, Z } = marcoSat(s, t), o = res(s.P, cam), k = .001;
    const al = pp(s.P, E.sol), luzSat = al > 0 ? 1 : suave((largo(res(s.P, esc(E.sol, al))) - R + 20) / 90);     // ¿está en la sombra de la Tierra?
    const p = prog.sat, dia = suave((pp(s.U, E.sol) + .12) / .5);
    gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE);
    if (alfa < .99) { gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); } else gl.disable(gl.BLEND);
    // las alas giran sobre su eje para mirar al sol
    const fi = Math.atan2(pp(E.sol, X), pp(E.sol, Z)), Zp = uni(sum(esc(Z, Math.cos(fi)), esc(X, Math.sin(fi)))), Xp = cruz(Y, Zp);
    buf.sat.partes.forEach((m, i) => {
      const X2 = i ? Xp : X, Z2 = i ? Zp : Z, q = m.pivote, o2 = sum(o, esc(sum(sum(esc(X, q[0]), esc(Y, q[1])), esc(Z, q[2])), k));
      usar(p, m.malla);
      gl.uniformMatrix4fv(p.u.uMVP, false, new Float32Array(mul(PV, modelo(o2, esc(X2, k), esc(Y, k), esc(Z2, k)))));
      gl.uniformMatrix3fv(p.u.uRot, false, new Float32Array([...X2, ...Y, ...Z2]));
      if (!i) {
        gl.uniform4fv(p.u.uColor, MAT_SAT.flatMap(m => m.slice(0, 4))); gl.uniform4fv(p.u.uBrillo, MAT_SAT.flatMap(m => m.slice(4)));
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex.lamina); gl.uniform1i(p.u.uLamina, 0);
        gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, tex.celdas); gl.uniform1i(p.u.uCeldas, 1);
        gl.uniform3fv(p.u.uSol, E.sol); gl.uniform3fv(p.u.uVista, uni(o)); gl.uniform3fv(p.u.uArriba, s.U); gl.uniform1f(p.u.uAlfa, alfa); gl.uniform1f(p.u.uLuzSat, luzSat); gl.uniform1f(p.u.uDiaSuelo, dia);
      }
      gl.drawElements(gl.TRIANGLES, m.malla.n, gl.UNSIGNED_SHORT, 0);
    });
  }
  /* El modelo que corresponde al satélite que tiene el enlace. Cada uno se baja una vez. */
  const MODELOS = [[/SENTINEL-1/, 'sentinel1'], [/SENTINEL-2/, 'sentinel2'], [/LANDSAT/, 'landsat9'], [/TANDEM|TERRASAR/, 'tandemx']];
  const modeloDe = nombre => (MODELOS.find(([r]) => r.test(String(nombre).toUpperCase())) || [0, 'worldview3'])[1];
  const satelites = {};
  function traerSat(n) {
    return satelites[n] ||= (async () => {
      const r = await fetch(new URL(`satelites/${n}.sat`, base || self.location.href).href); if (!r.ok) throw new Error(r.status);
      const m = leerSat(await r.arrayBuffer());
      m.partes = m.partes.map(p => ({ pivote: p.pivote, malla: malla(p.datos) }));
      return m;
    })().catch(e => { delete satelites[n]; throw e; });
  }
  function ponerSat(nombre) {
    const n = modeloDe(nombre);
    if (S.modelo === n && buf.sat) return;
    S.modelo = n;
    traerSat(n).then(m => { if (S.modelo === n) { buf.sat = m; S.radioSat = m.radio; } }).catch(e => console.warn('orbita satélite', e));
  }
  function matrices(pose, ancho, alto, desp, cerca, lejos) {
    const V = rotVista(pose.fwd, pose.up), P = persp(pose.fov, ancho / alto, cerca, lejos, desp);
    return { V, P, PV: mul(P, V) };
  }
  function escena(pose, t, s, vp, desp, conParche, alfaSat, alfaParche) {
    const [x, y, w, h] = vp;
    gl.viewport(x, y, w, h); gl.scissor(x, y, w, h);
    gl.clearColor(.004, .008, .02, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const altCam = largo(pose.pos) - R;
    const cerca = Math.max(.02, altCam * .35), lejos = largo(pose.pos) + R * 1.2;
    const m = matrices(pose, w, h, desp, cerca, lejos);
    dibujarEstrellas(persp(pose.fov, w / h, .1, 1000, desp), m.V, t);
    dibujarTierra(m.PV, pose.pos, conParche, t, alfaParche, pose.fov, encuadre(pose, w, h));
    if (conParche) dibujarRed(m.PV, pose.pos, t);
    const ms = matrices(pose, w, h, desp, .0004, 3);
    dibujarSat(ms.PV, pose.pos, s, t, alfaSat);
    return m;
  }

  /* ---------- HUD */
  const fuente = (tam, peso = 400) => `${peso} ${tam}px Mono, ui-monospace, monospace`;
  function texto(t, x, y, { col = '#cfe9d9', tam = 11, peso = 400, alin = 'left', max } = {}) {
    g2.font = fuente(tam, peso); g2.textAlign = alin; g2.fillStyle = col;
    max ? g2.fillText(t, x, y, max) : g2.fillText(t, x, y);
  }
  const aPantalla = (n, vp) => n && [vp[0] + (n[0] * .5 + .5) * vp[2], vp[1] + (1 - (n[1] * .5 + .5)) * vp[3]];
  function log(t, tipo = '') { S.log.push({ t, tipo, t0: ahora() }); if (S.log.length > 6) S.log.shift(); }
  function dibujarLog(x, yBase, arriba, t, ancho = W - x * 2, max = 6) {
    g2.font = fuente(11.5); g2.textAlign = 'left';
    const lineas = S.log.slice(-max);
    lineas.forEach((b, i) => {
      const n = Math.min(b.t.length, Math.floor((t - b.t0) / 15));
      const linea = '› ' + b.t.slice(0, n) + (n < b.t.length && (t / 220 | 0) % 2 ? '▌' : '');
      const edad = lineas.length - 1 - i, y = arriba ? yBase + i * 17 : yBase - edad * 17;
      g2.fillStyle = 'rgba(0,0,0,.55)'; g2.fillText(linea, x + 1, y + 1, ancho);
      g2.fillStyle = b.tipo === 'ok' ? `rgba(143,255,190,${1 - edad * .12})` : b.tipo === 'tenue' ? `rgba(207,233,217,${.62 - edad * .08})` : `rgba(240,238,230,${1 - edad * .12})`;
      g2.fillText(linea, x, y, ancho);
    });
  }
  function velo0() {
    // viñeta y líneas de barrido del sensor, dibujadas una sola vez por tamaño
    velo = lienzo(Math.ceil(W * dpr), Math.ceil(H * dpr));
    const v = velo.getContext('2d');
    v.scale(dpr, dpr);
    const g = v.createRadialGradient(W / 2, H * vis / 2, Math.min(W, H) * .25, W / 2, H * vis / 2, Math.max(W, H) * .75);
    g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,10,5,.72)');
    v.fillStyle = g; v.fillRect(0, 0, W, H);
    v.fillStyle = 'rgba(0,0,0,.09)';
    for (let y = 0; y < H; y += 3) v.fillRect(0, y, W, 1);
  }
  function orbitaHUD(PV, cam, vp, fn, n, estilo) {
    let previo = null;
    for (let i = 0; i <= n; i++) {
      const p = fn(i / n), q = proyectar(PV, res(p, cam)), sp = q && !tapado(cam, p) ? aPantalla(q, vp) : null;
      if (sp && previo) { g2.strokeStyle = estilo(i / n); g2.beginPath(); g2.moveTo(previo[0], previo[1]); g2.lineTo(sp[0], sp[1]); g2.stroke(); }
      previo = sp;
    }
  }
  function marcaObjetivo(sp, t, fuerte) {
    for (let i = 0; i < 3; i++) {
      const q = ((t * .0006) + i / 3) % 1;
      g2.strokeStyle = `rgba(255,122,89,${(fuerte ? .9 : .6) * (1 - q)})`; g2.lineWidth = 1.5;
      g2.beginPath(); g2.arc(sp[0], sp[1], 5 + q * 40, 0, 7); g2.stroke();
    }
    g2.fillStyle = '#ff7a59'; g2.beginPath(); g2.arc(sp[0], sp[1], 3.2, 0, 7); g2.fill();
  }
  function destello(PV, cam, vp) {
    const E = S.esc, p = sum(cam, esc(E.sol, 5e5));
    if (tapado(cam, p, 1.012)) return;
    const q = proyectar(PV, res(p, cam)); if (!q) return;
    const [x, y] = aPantalla(q, vp);
    if (x < -W * .5 || x > W * 1.5 || y < -H * .5 || y > H * 1.5) return;
    const g = g2.createRadialGradient(x, y, 0, x, y, W * .42);
    g.addColorStop(0, 'rgba(255,252,240,.95)'); g.addColorStop(.06, 'rgba(255,240,200,.55)'); g.addColorStop(.25, 'rgba(255,200,140,.12)'); g.addColorStop(1, 'rgba(255,200,140,0)');
    g2.globalCompositeOperation = 'lighter';
    g2.fillStyle = g; g2.fillRect(x - W, y - W, W * 2, W * 2);
    const cx = W / 2, cy = H * vis / 2;
    [[.4, 14, 'rgba(120,200,255,.13)'], [.75, 26, 'rgba(255,170,90,.1)'], [1.3, 10, 'rgba(160,255,200,.14)'], [1.7, 40, 'rgba(120,140,255,.07)']].forEach(([k, r, c]) => {
      g2.fillStyle = c; g2.beginPath(); g2.arc(x + (cx - x) * k, y + (cy - y) * k, r, 0, 7); g2.fill();
    });
    g2.globalCompositeOperation = 'source-over';
  }
  function hudAmplio(m, pose, t, s, vp) {
    const E = S.esc, cam = pose.pos, f = S.fase, enc = f !== 'busqueda';
    g2.lineWidth = 1.2;
    // el que se va: sigue su órbita y se apaga
    const v = S.saliente;
    if (v && t - v.t < 9000) {
      const a = 1 - (t - v.t) / 9000, en = q => esc(sum(esc(v.a, Math.cos(q)), esc(v.b, Math.sin(q))), v.r), th = v.th + v.w * (t - v.t), p = en(th), q = proyectar(m.PV, res(p, cam));
      orbitaHUD(m.PV, cam, vp, k => en(th + (k - .85) * 1.6), 50, k => `rgba(255,138,138,${.5 * a * k})`);
      if (q && !tapado(cam, p)) { const [x, y] = aPantalla(q, vp); g2.fillStyle = `rgba(255,138,138,${a})`; g2.beginPath(); g2.arc(x, y, 3, 0, 7); g2.fill(); texto(i18n('{0} · sin señal', v.nombre), x + 9, y + 14, { tam: 9.5, col: `rgba(255,170,170,${a})` }); }
    }
    // satélites candidatos en sus órbitas
    const aCand = f === 'busqueda' ? 1 : f === 'encontrado' ? sat(1 - (t - S.tf) / 1200) : 0;
    if (aCand > 0 && !buf.red) for (const c of E.candidatas) {
      const u = uni(cruz(c.n, [0, 0, 1])), v = cruz(c.n, u), r = R + c.alt;
      orbitaHUD(m.PV, cam, vp, k => esc(sum(esc(u, Math.cos(k * 2 * PI)), esc(v, Math.sin(k * 2 * PI))), r), 90, () => `rgba(150,190,210,${.22 * aCand})`);
      const a = c.fase + t * c.vel, p = esc(sum(esc(u, Math.cos(a)), esc(v, Math.sin(a))), r), q = proyectar(m.PV, res(p, cam));
      if (q && !tapado(cam, p)) { const [x, y] = aPantalla(q, vp); g2.fillStyle = `rgba(200,230,240,${.8 * aCand})`; g2.beginPath(); g2.arc(x, y, 2.2, 0, 7); g2.fill(); }
    }
    const aRed = alfaRed(t);
    if (aRed > .02 && (f === 'busqueda' || f === 'encontrado')) {
      const x = 16, y = H * vis - 170, n = v => v.toLocaleString(LOC), c = (a, k = 1) => `rgba(${a},${aRed * k})`;
      if (S.sobre == null) { S.sobre = sobreElPunto(); const l = [0, 0, 0]; for (let i = 0; i < buf.red.cuenta; i++) l[buf.red.datos.Q[i * 4 + 3]]++; S.cuentas = l; }
      texto(n(buf.red.cuenta), x, y, { tam: 25, peso: 500, col: c('207,233,217') });
      texto(i18n('satélites activos en órbita baja'), x, y + 17, { tam: 11, col: c('207,233,217', .85) });
      [['107,219,184', i18n('{0} Starlink', n(S.cuentas[1]))], ['140,184,255', i18n('{0} de otras constelaciones', n(S.cuentas[2]))], ['255,204,128', i18n('{0} de ciencia, observación y otros', n(S.cuentas[0]))]]
        .forEach(([q, s], i) => { g2.fillStyle = c(q); g2.beginPath(); g2.arc(x + 3, y + 35 + i * 15, 2.4, 0, 7); g2.fill(); texto(s, x + 12, y + 38 + i * 15, { tam: 10, col: c('190,214,202', .9) }); });
      texto(i18n('{0} sobre el horizonte del objetivo', n(S.sobre)), x, y + 88, { tam: 10.5, peso: 500, col: `rgba(143,255,190,${aRed * suave((t - S.tf - 2300) / 900 + (f === 'busqueda' ? 0 : 9))})` });
      texto(i18n('Órbitas: CelesTrak · movimiento ×{0}', RAPIDO), W - 16, H * vis - 14, { tam: 9, col: c('190,214,202', .6), alin: 'right' });
    }
    // la órbita elegida
    const ob = orbita(S.alt), th = theta(t);
    orbitaHUD(m.PV, cam, vp, k => esc(sum(esc(ob.a, Math.cos(th + (k - .5) * 2 * PI)), esc(ob.b, Math.sin(th + (k - .5) * 2 * PI))), ob.r), 160,
      k => enc ? `rgba(255,210,90,${.12 + .7 * Math.max(0, 1 - Math.abs(k - .56) * 2.2)})` : 'rgba(150,190,210,.22)');
    const ob2 = res(objetivo(), cam), qo = proyectar(m.PV, ob2);
    if (qo && pp(E.o.dir, uni(res(cam, objetivo()))) > 0) {
      const sp = aPantalla(qo, vp); marcaObjetivo(sp, t, enc);
      if (f === 'busqueda') { const a = t * .004; g2.fillStyle = 'rgba(143,255,190,.15)'; g2.beginPath(); g2.moveTo(sp[0], sp[1]); g2.arc(sp[0], sp[1], 60, a, a + .8); g2.closePath(); g2.fill(); }
      { const et = `${Math.abs(E.o.lat).toFixed(3)}°${E.o.lat >= 0 ? 'N' : 'S'} ${Math.abs(E.o.lon).toFixed(3)}°${E.o.lon >= 0 ? 'E' : i18n('O')}`, izq = sp[0] > W * .55;
        texto(et, sp[0] + (izq ? -10 : 10), sp[1] + 22, { tam: 10, col: '#ffb49f', alin: izq ? 'right' : 'left' }); }
    }
    const qs = proyectar(m.PV, res(s.P, cam));
    if (qs && !tapado(cam, s.P)) {
      const [x, y] = aPantalla(qs, vp), pulso = 4 + 2 * Math.sin(t * .008);
      g2.fillStyle = enc ? '#ffd25a' : 'rgba(200,230,240,.8)'; g2.beginPath(); g2.arc(x, y, enc ? pulso : 2.4, 0, 7); g2.fill();
      if (enc) {
        const iz = x > W * .55 ? -1 : 1, al = iz < 0 ? 'right' : 'left';
        g2.strokeStyle = 'rgba(255,210,90,.6)'; g2.beginPath(); g2.moveTo(x + 6 * iz, y - 6); g2.lineTo(x + 22 * iz, y - 22); g2.lineTo(x + 30 * iz, y - 22); g2.stroke();
        texto(S.nombre, x + 33 * iz, y - 19, { tam: 10.5, peso: 500, col: '#ffe08a', alin: al });
        texto(i18n('{0} km', Math.round(S.alt)), x + 33 * iz, y - 6, { tam: 9.5, col: 'rgba(255,224,138,.75)', alin: al });
      }
    }
  }
  function haz(desde, hasta, t) {
    const [sx, sy] = desde, [tx, ty] = hasta;
    const gr = g2.createLinearGradient(sx, sy, tx, ty);
    gr.addColorStop(0, 'rgba(143,255,190,.95)'); gr.addColorStop(1, 'rgba(143,255,190,.3)');
    if (S.enlazado) {
      g2.strokeStyle = 'rgba(143,255,190,.18)'; g2.lineWidth = 9; g2.beginPath(); g2.moveTo(sx, sy); g2.lineTo(tx, ty); g2.stroke();
      g2.strokeStyle = gr; g2.lineWidth = 2.2 + Math.sin(t * .012); g2.setLineDash([]);
    } else { g2.strokeStyle = gr; g2.lineWidth = 1.5; g2.setLineDash([7, 6]); g2.lineDashOffset = -t * .06; }
    g2.beginPath(); g2.moveTo(sx, sy); g2.lineTo(tx, ty); g2.stroke(); g2.setLineDash([]);
    const n = S.enlazado ? 6 : 3;
    for (let i = 0; i < n; i++) {
      const q = (t * .0008 + i / n) % 1, sube = i % 2;
      const x = sube ? tx + (sx - tx) * q : sx + (tx - sx) * q, y = sube ? ty + (sy - ty) * q : sy + (ty - sy) * q;
      g2.fillStyle = sube ? '#ffd25a' : '#b6ffd2'; g2.beginPath(); g2.arc(x, y, 2.4, 0, 7); g2.fill();
    }
  }
  /* Datos públicos de cada satélite. */
  const FICHAS = {
    'SENTINEL-2A': ['ESA · Copernicus', 2015], 'SENTINEL-2B': ['ESA · Copernicus', 2017], 'SENTINEL-2C': ['ESA · Copernicus', 2024], 'SENTINEL-1A': ['ESA · Copernicus', 2014], 'SENTINEL-1C': ['ESA · Copernicus', 2024], 'SENTINEL-1D': ['ESA · Copernicus', 2025],
    'LANDSAT 8': ['NASA · USGS', 2013], 'LANDSAT 9': ['NASA · USGS', 2021], 'TANDEM-X': ['DLR · Airbus', 2010], 'TERRASAR-X': ['DLR · Airbus', 2007], 'WORLDVIEW-3': ['Maxar', 2014], 'WORLDVIEW-2': ['Maxar', 2009], 'GEOEYE-1': ['Maxar', 2008], 'LEGION 1': ['Maxar', 2024],
    'SENTINEL-2': ['ESA · Copernicus', 2015], 'SENTINEL-1': ['ESA · Copernicus', 2014],
  };
  const DATOS_SAT = {
    sentinel2: () => [i18n('MSI, 13 bandas'), i18n('10 m por píxel'), i18n('franja de 290 km'), i18n('cuerpo de 3.4 × 1.8 × 2.4 m')], landsat9: () => [i18n('OLI y TIRS, 11 bandas'), i18n('30 m, térmico 100 m'), i18n('franja de 185 km'), i18n('cuerpo de 4.6 × 3 × 3 m')],
    sentinel1: () => [i18n('radar C-SAR'), i18n('ve de noche y con nubes'), i18n('franja de 250 km'), i18n('antena de 12.3 m')], tandemx: () => [i18n('radar SAR banda X'), i18n('mide el relieve en pareja'), i18n('franja de 30 km'), i18n('cuerpo de 4.9 × 2.4 m')],
    worldview3: () => [i18n('telescopio óptico'), i18n('menos de 50 cm por píxel'), i18n('foto comercial'), i18n('unos 5.7 m de alto')],
  };
  function fichaSat(t, x, y) {
    const k = suave((t - S.tToma - 2600) / 900) * (S.fase === 'picada' ? 1 - suave((t - S.tf) / 500) : 1); if (k <= .01) return;
    const n = String(S.nombre).toUpperCase(), f = FICHAS[n], l = [f ? f[0] + ' · ' + i18n('lanzado en {0}', f[1]) : '', ...(DATOS_SAT[S.modelo]?.() || [])].filter(Boolean), an = 236, al = 34 + l.length * 16;
    x = Math.max(12, Math.min(W - an - 12, x)); y = Math.max(76, Math.min(H * vis - al - 14, y));
    g2.save(); g2.globalAlpha = k; g2.fillStyle = 'rgba(4,14,10,.62)'; g2.fillRect(x, y, an, al); g2.fillStyle = '#ffd25a'; g2.fillRect(x, y, 2.5, al * k);
    texto(S.nombre, x + 14, y + 20, { tam: 13, peso: 500, col: '#ffe08a', max: an - 24 });
    l.forEach((r, i) => { const q = sat(k * (l.length + 1) - i); g2.globalAlpha = k * q; texto(r, x + 14, y + 40 + i * 16, { tam: 10, col: i ? 'rgba(207,233,217,.88)' : '#b6ffd2', max: an - 24 }); });
    g2.restore();
  }
  function hudPersecucion(m, pose, t, s, vp) {
    const E = S.esc, cam = pose.pos;
    destello(m.PV, cam, vp);
    const ob = objetivo(), qo = proyectar(m.PV, res(ob, cam)), qs = proyectar(m.PV, res(sum(s.P, esc(marcoSat(s, t).Z, -.0015)), cam));
    const so = qo && !tapado(cam, ob, .9995) ? aPantalla(qo, vp) : null, ss = qs ? aPantalla(qs, vp) : null;
    if (so) marcaObjetivo(so, t, true);
    if (ss && so && (S.fase === 'enlace' || S.fase === 'picada')) haz(ss, so, t);
    if (ss && S.fase !== 'picada') {
      const [x, y] = ss;
      g2.strokeStyle = 'rgba(255,210,90,.55)'; g2.lineWidth = 1; g2.beginPath(); const fx = W - 262, fy = Math.max(84, y - 150); g2.globalAlpha = suave((t - S.tToma - 2600) / 900); g2.moveTo(x + 10, y - 10); g2.lineTo(fx - 26, fy + 14); g2.lineTo(fx, fy + 14); g2.stroke(); g2.globalAlpha = 1;
      fichaSat(t, fx, fy);
    }
    // señal
    const x0 = W - 18, y0 = 24, fuerza = S.enlazado ? 4 : 1 + Math.floor((t / 300) % 4);
    for (let i = 0; i < 4; i++) { g2.fillStyle = i < fuerza ? '#8fffbe' : 'rgba(143,255,190,.2)'; g2.fillRect(x0 - (4 - i) * 6, y0 - 4 - i * 3, 4, 4 + i * 3); }
    texto(S.enlazado ? i18n('ENLACE OK') : i18n('ENLAZANDO'), x0 - 30, y0, { tam: 10, alin: 'right', col: S.enlazado ? '#8fffbe' : '#ffe08a' });
    texto(i18n('BANDA X · {0} dBm', (-92 + fuerza * 6 + Math.sin(t * .003) * 1.5).toFixed(1)), x0, y0 + 15, { tam: 9, alin: 'right', col: 'rgba(207,233,217,.65)' });
  }
  /* Altura del satélite sobre el horizonte visto desde el punto. */
  function elevacion(s) { const a = parche ? parche.arriba : S.esc.o.dir; return grad(Math.asin(Math.max(-1, Math.min(1, pp(uni(res(s.P, objetivo())), a))))); }
  function senal(x, y, el) {
    const f = S.enlazado ? Math.max(0, Math.min(1, (el - 42) / 26)) * (1 - S.ruido) : 0, n = Math.round(1 + f * 4);
    for (let i = 0; i < 5; i++) { g2.fillStyle = i < n && S.enlazado ? (n < 3 ? '#ffc08a' : '#8fffbe') : 'rgba(143,255,190,.2)'; g2.fillRect(x + i * 6, y - 3 - i * 2.4, 4, 3 + i * 2.4); }
    texto(S.enlazado ? `${(-101 + f * 22).toFixed(0)} dBm` : i18n('SIN SEÑAL'), x + 36, y, { tam: 9, col: S.enlazado ? 'rgba(207,233,217,.7)' : '#ff8a8a' });
  }
  /* Nieve de una señal que se pierde. */
  function estatica(t, k) {
    if (k <= .01) return;
    if (!nieve) { nieve = lienzo(256, 256); const c = nieve.getContext('2d'), d = c.createImageData(256, 256); for (let i = 0; i < d.data.length; i += 4) { const v = rnd0() * 255; d.data[i] = v * .85; d.data[i + 1] = v; d.data[i + 2] = v * .92; d.data[i + 3] = rnd0() < .55 ? 255 : 0; } c.putImageData(d, 0, 0); }
    const dx = Math.floor(rnd0() * 256), dy = Math.floor(rnd0() * 256);
    g2.save(); g2.globalAlpha = Math.min(1, k) * .8; g2.imageSmoothingEnabled = false;
    for (let y = -dy; y < H * vis; y += 512) for (let x = -dx; x < W; x += 512) g2.drawImage(nieve, x, y, 512, 512);
    g2.globalAlpha = k * .5; g2.fillStyle = '#04120b';
    for (let i = 0; i < 7; i++) { const y = ((t * (.13 + i * .021) + i * 137) % (H * vis + 80)) - 40; g2.fillRect(0, y, W, 6 + (i % 3) * 14); }
    g2.restore();
  }
  function hudCamara(m, pose, t, s, vp, pip) {
    const E = S.esc, Hv = H * vis, cx = W / 2, cy = Hv / 2;
    estatica(t, S.ruido);
    if (velo) g2.drawImage(velo, 0, 0, W, H);
    g2.strokeStyle = 'rgba(182,255,210,.85)'; g2.lineWidth = 1.3;
    g2.beginPath(); g2.arc(cx, cy, 30, 0, 7); g2.stroke();
    for (const [a, b, c, d] of [[cx - 54, cy, cx - 36, cy], [cx + 36, cy, cx + 54, cy], [cx, cy - 54, cx, cy - 36], [cx, cy + 36, cx, cy + 54]]) { g2.beginPath(); g2.moveTo(a, b); g2.lineTo(c, d); g2.stroke(); }
    const L = 24, mg = 14;
    for (const [a, b, sx, sy] of [[mg, mg, 1, 1], [W - mg, mg, -1, 1], [mg, Hv - mg, 1, -1], [W - mg, Hv - mg, -1, -1]]) { g2.beginPath(); g2.moveTo(a, b + sy * L); g2.lineTo(a, b); g2.lineTo(a + sx * L, b); g2.stroke(); }
    const base = S.mision?.base || { sensor: 'MSI', alt: S.alt, vel: 7.5, inc: 98.6, gsd: 10 };
    const modo = S.radar > .5 ? i18n('RADAR, NO NECESITA LUZ') : S.ir > .5 ? i18n('INFRARROJO, COLOR ILUSTRATIVO') : S.altSol < 0 ? i18n('VISIBLE, SIN LUZ') : 'VISIBLE';
    texto(`CAM-1 · ${base.sensor.toUpperCase()} · ${modo}`, 24, 34, { tam: 10.5, peso: 500, col: S.ir > .5 ? '#ffc08a' : '#b6ffd2', max: W * .6 });
    texto(S.mision?.bandas || '', 24, 49, { tam: 9.5, col: 'rgba(182,255,210,.75)', max: W * .6 });
    if ((t / 600 | 0) % 2) { g2.fillStyle = '#ff4d4d'; g2.beginPath(); g2.arc(W - 66, 30, 4.5, 0, 7); g2.fill(); }
    texto('REC', W - 24, 34, { tam: 10.5, alin: 'right', col: '#ff8a8a', peso: 500 });
    const nad = grad(Math.acos(Math.max(-1, Math.min(1, pp(uni(res(objetivo(), s.P)), esc(s.U, -1))))));
    const el = elevacion(s), falta = Math.max(0, (medioPaso(S.alt) - theta(t)) / omega() / 1000);
    const filas = [S.nombre, i18n('PASO {0}:{1} · ×{2}', String(Math.floor(falta / 60)).padStart(2, '0'), String(Math.floor(falta % 60)).padStart(2, '0'), ACEL), `ELEV ${el.toFixed(1)}°`, `ALT ${(S.alt + Math.sin(t * .0003) * .3).toFixed(1)} km`, i18n('VEL {0} km/s', (base.vel + Math.sin(t * .0007) * .003).toFixed(3)),
      `INC ${base.inc.toFixed(1)}°`, `NADIR ${nad.toFixed(1)}°`, `GSD ${base.gsd} m`, `LAT ${E.o.lat.toFixed(5)}`, `LON ${E.o.lon.toFixed(5)}`, i18n('FOTO {0}', String(S.capturas).padStart(4, '0'))];
    filas.forEach((f, i) => texto(f, W - 24, 58 + i * 14, { tam: 9.5, alin: 'right', col: !i ? '#ffe08a' : i === 1 && falta < 12 ? ((t / 300 | 0) % 2 ? '#ff8a8a' : '#ffc2a8') : 'rgba(207,233,217,.85)', max: W * .5 }));
    senal(24, 74, el);
    const pct = Math.round(S.barrido * 100);
    texto(S.procesando ? i18n('PROCESANDO EN ESTA COMPUTADORA') : S.prog.f > 0 ? i18n('BARRIDO {0} %', pct) : i18n('BARRIDO'), cx, cy + 74, { tam: 10, alin: 'center', col: '#b6ffd2' });
    if (S.flash > .05) texto(i18n('CAPTURA {0}', String(S.capturas).padStart(4, '0')), cx, cy - 64, { tam: 10.5, alin: 'center', peso: 500, col: `rgba(255,255,255,${S.flash})` });
    if (pip) {
      const [x, y, w, h] = pip;
      g2.strokeStyle = 'rgba(182,255,210,.7)'; g2.lineWidth = 1; g2.strokeRect(x + .5, y + .5, w - 1, h - 1);
      texto(i18n('VISTA EXTERNA'), x + 4, y - 5, { tam: 8.5, col: 'rgba(182,255,210,.75)' });
      if (pip.m) {
        const ob = objetivo(), cam = pip.pose.pos, qs = proyectar(pip.m.PV, res(s.P, cam)), qo = proyectar(pip.m.PV, res(ob, cam));
        if (qs && qo) {
          g2.save(); g2.beginPath(); g2.rect(x, y, w, h); g2.clip();
          const vp2 = [x, y, w, h]; haz(aPantalla(qs, vp2), aPantalla(qo, vp2), t); g2.restore();
        }
      }
    }
  }

  /* ---------- cuadro */
  function cuadro(t) {
    if (!corriendo) return;
    pedirCuadro(cuadro);
    if (atrasada(t) || (calidad < .65 && t - tUltimo < 30)) return;      // con la gráfica muy cargada bastan 30 cuadros: el resto es para la ventana
    const dt = Math.min(100, t - (tUltimo || t)); tUltimo = t;
    tiempos.push(dt); if (tiempos.length > 40) tiempos.shift();
    ajustarCalidad(t);
    cuadros++;
    if (t - tFps > 2000) { const v = cuadros * 1000 / (t - tFps); cuadros = 0; tFps = t; if (typeof document === 'undefined') self.postMessage({ tipo: 'fps', v, calidad }); else self.__orbitaFps = v; }
    const E = S.esc; if (!E) return;
    S.alt = lerp(S.alt, S.mision?.base.alt || S.alt, Math.min(1, dt / 900));
    const th = theta(t), s = satEn(th, S.alt);
    // luz real en el objetivo, modo de la cámara y calidad del enlace según lo bajo que esté el satélite
    if (t - S.tSol > 1000) { S.tSol = t; E.sol = solEn(S.fecha0 + (t - S.t0)); S.altSol = pp(E.o.dir, E.sol); }
    const quiereIR = S.verIR && !S.esRadar ? 1 : 0;
    S.ir += (quiereIR - S.ir) * Math.min(1, dt / 420); S.radar += ((S.esRadar ? 1 : 0) - S.radar) * Math.min(1, dt / 420);
    const lejos = sat(Math.abs(th) / medioPaso(S.alt)); S.bruma = .55 * lejos ** 4;
    if (S.fase === 'camara' && !S.perdiendo) S.ruido += (Math.max(0, lejos - .92) * 2 - S.ruido) * Math.min(1, dt / 300);
    // progreso de la toma
    const p = S.prog;
    if (p.teselas > S.vistas) { if (S.fase === 'camara') { S.capturas += p.teselas - S.vistas; S.flash = Math.min(1, S.flash + .4); if (t - S.tLog > 900) { log(i18n('Fotografía {0} de {1} recibida{2}', p.teselas, Math.max(p.teselas, p.total), p.bytes ? ` · ${(p.bytes / 1048576).toFixed(1)} MB` : ''), 'tenue'); S.tLog = t; } } }
    S.vistas = p.teselas;
    const meta = p.f > 0 ? p.f : ((t - S.tCam) / 7000) % 1;
    S.barrido += (meta - S.barrido) * Math.min(1, dt / 160); if (meta < S.barrido - .3) S.barrido = meta;
    if (S.fase === 'camara' && p.f >= 1 && !S.procesando) { S.procesando = true; log(i18n('Imágenes recibidas. Procesando en esta computadora…'), 'ok'); }
    if (p.f < 1) S.procesando = false;
    S.flash *= Math.pow(.9, dt / 16);

    const pose = camara(t, s);
    const anchoGL = gl.drawingBufferWidth, altoGL = gl.drawingBufferHeight;
    gl.enable(gl.SCISSOR_TEST);
    const desp = 1 - vis;
    if (S.fase === 'camara') S.poseFija = pose;
    const alfaSat = S.fase === 'salida' || S.fase === 'relevo' ? 0 : S.fase === 'picada' ? 1 - suave(((t - S.tf) / S.dur.picada - .12) / .25) : S.fase === 'camara' ? 0 : 1;
    const alfaParche = S.fase === 'camara' ? 1 : S.fase === 'salida' ? 1 - suave((t - S.tf) / S.dur.salida * 1.7) : S.fase === 'picada' ? suave(((t - S.tf) / S.dur.picada - .45) / .4) : 0;
    const m = escena(pose, t, s, [0, 0, anchoGL, altoGL], desp, true, alfaSat, alfaParche);
    let pip = null;
    if (S.fase === 'camara') {
      const lado = Math.round(Math.min(124, W * .31)), x = W - 16 - lado, y = H * vis - 16 - lado - 28, k = anchoGL / W;
      const c = S.esc.persecucion, a = .9 + t * .00002, q = Math.max(5.4, Math.min(9.5, S.radioSat || 6)) * 3.4;
      const off = sum(sum(esc(s.T, -Math.cos(a) * q), esc(s.Y, Math.sin(a) * q * (c.lado || 1))), esc(s.U, q * .42));
      const pp2 = sum(s.P, esc(off, .001)), pose2 = { pos: pp2, fwd: uni(mezcla(uni(res(s.P, pp2)), uni(res(objetivo(), pp2)), .2)), up: s.U, fov: rad(58) };
      const m2 = escena(pose2, t, s, [Math.round(x * k), Math.round(altoGL - (y + lado) * k), Math.round(lado * k), Math.round(lado * k)], 0, false, 1, 0);
      pip = [x, y, lado, lado]; pip.m = m2; pip.pose = pose2;
    }
    gl.disable(gl.SCISSOR_TEST);
    if (gl.fenceSync) { vallas.push({ s: gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0), t }); gl.flush(); }
    // HUD: es una capa de pantalla completa y cuesta tanto como la escena. En la cámara casi todo son números: basta con 15 por segundo
    if (t - tHud < (S.fase === 'camara' && S.ruido < .02 ? 64 : 31)) return;
    tHud = t;
    g2.setTransform(dpr, 0, 0, dpr, 0, 0); g2.clearRect(0, 0, W, H);
    g2.textBaseline = 'alphabetic';
    const vp = [0, 0, W, H];
    if (S.fase === 'salida' || S.fase === 'relevo') {
      g2.globalAlpha = S.fase === 'relevo' ? 1 : suave((t - S.tf) / S.dur.salida * 1.6 - .5); hudAmplio(m, pose, t, s, vp); g2.globalAlpha = 1;
      if (S.fase === 'salida') estatica(t, .55 * (1 - sat((t - S.tf) / 500)));
      texto(i18n('RED DE SEGUIMIENTO · RELEVO DE SATÉLITE'), 18, 24, { tam: 9.5, col: 'rgba(207,233,217,.55)' });
      dibujarLog(18, 46, true, t);
    } else if (S.fase === 'busqueda' || S.fase === 'encontrado' || S.fase === 'acercar') {
      if (S.fase !== 'acercar') hudAmplio(m, pose, t, s, vp); else { g2.globalAlpha = sat(1 - (t - S.tf) / 900); hudAmplio(m, pose, t, s, vp); g2.globalAlpha = 1; }
      texto(i18n('RED DE SEGUIMIENTO · GEOMAPLAB'), 18, 24, { tam: 9.5, col: 'rgba(207,233,217,.55)' });
      dibujarLog(18, 46, true, t);
    } else if (S.fase === 'enlace' || S.fase === 'picada') {
      hudPersecucion(m, pose, t, s, vp);
      dibujarLog(18, 64, true, t);
      if (S.fase === 'picada') { const k = (t - S.tf) / S.dur.picada; if (k > .5) texto(i18n('ENFOCANDO · {0}°', grad(pose.fov).toFixed(k > .8 ? 3 : 1)), W / 2, H * vis / 2 + 70, { tam: 10.5, alin: 'center', col: `rgba(182,255,210,${suave((k - .5) * 4)})` }); }
    } else {
      hudCamara(m, pose, t, s, vp, pip);
      dibujarLog(18, H * vis - 22, false, t, pip ? W - pip[2] - 52 : W - 36, 4);
    }
    if (S.flash > .01) { g2.fillStyle = `rgba(230,255,240,${S.flash * .2})`; g2.fillRect(0, 0, W, H); }
    texto(i18n('SIMULACIÓN ILUSTRATIVA · imagen y relieve reales de la zona'), 18, H * vis + 4, { tam: 8.5, col: 'rgba(207,233,217,.38)', max: W * .7 });
    const reloj = new Date(S.fecha0 + (t - S.t0)), alt = grad(Math.asin(Math.max(-1, Math.min(1, S.altSol)))), dos = v => String(v).padStart(2, '0');
    texto(i18n('{0}:{1}:{2} EN ESTA COMPUTADORA · SOL {3}{4}° EN EL OBJETIVO, {5}', dos(reloj.getHours()), dos(reloj.getMinutes()), dos(reloj.getSeconds()), alt >= 0 ? '+' : '−', Math.abs(alt).toFixed(0), alt > 6 ? i18n('DÍA') : alt > -6 ? i18n('CREPÚSCULO') : i18n('NOCHE')), W - 18, H * vis + 4, { tam: 8.5, alin: 'right', col: 'rgba(207,233,217,.55)' });
  }
  /* La gráfica trabaja por su cuenta: mandarle cuadros más rápido de lo que los dibuja llena su cola y traba toda la ventana.
     Con dos cuadros sin terminar se salta este; así el tiempo entre cuadros es el de verdad y la calidad se ajusta con él. */
  function atrasada(t) {
    if (!gl.fenceSync) return false;
    while (vallas.length) {
      const v = vallas[0], e = gl.clientWaitSync(v.s, 0, 0);
      if (e === gl.TIMEOUT_EXPIRED && t - v.t < 15000) break;         // aunque tarde, no se encola más
      gl.deleteSync(v.s); vallas.shift();
    }
    return vallas.length >= 2;
  }
  function ajustarCalidad(t) {
    if (modo === 'ligera') { if (calidad !== .5) { calidad = .5; dimensionarGL(); } return; }
    if (tiempos.length < 7) return;
    const media = [...tiempos].sort((a, b) => a - b)[tiempos.length >> 1], grave = media > 55;     // la mediana: un tirón suelto no cuenta
    if (!grave && (t - tCalidad < 2500 || tiempos.length < 30)) return;                // si va muy lenta se actúa a los cinco cuadros
    const meta = calidad < .65 ? 36 : 18;                             // lo que debe tardar un cuadro al ritmo actual
    let q = calidad;
    if (media > meta * 1.25 && q > MINIMA) {
      if (t - tSubida < 6000) techo = Math.max(MINIMA, q - .1);      // esta subida no aguantó: no se vuelve a intentar
      q = Math.max(MINIMA, q - (grave ? .35 : .1));
    } else if (media < meta && q < techo && t - tSubida > 5000) { q = Math.min(techo, q + .1); tSubida = t; }
    if (modo === 'alta') q = Math.max(.8, q);
    if (t - tSubida > 60000) techo = Math.min(1, techo + .1);         // cada minuto se da otra oportunidad: la gráfica integrada cambia de velocidad sola
    tCalidad = t;
    if (q !== calidad) { calidad = Math.round(q * 100) / 100; tiempos = []; dimensionarGL(); }
  }
  function dimensionarGL() {
    const w = Math.max(2, Math.round(W * dprGL * calidad)), h = Math.max(2, Math.round(H * dprGL * calidad));
    if (gl.canvas.width !== w) gl.canvas.width = w;
    if (gl.canvas.height !== h) gl.canvas.height = h;
  }
  function dimensionar() {
    if (!gl) return;
    dimensionarGL();
    hud.width = Math.round(W * dpr); hud.height = Math.round(H * dpr);
    velo0();
  }

  /* ---------- guion */
  /* Si la descarga va rápida (archivos en caché, zona chica) la introducción se acelera para llegar a la cámara a tiempo. */
  const ritmo = () => S.prog.f > .25 ? .45 : S.prog.teselas > 0 ? .75 : 1;
  const espera = (ms, g) => new Promise((ok, mal) => setTimeout(() => (g === gen && corriendo ? ok() : mal(new Error('fin'))), ms * ritmo()));
  function fase(f) { S.fase = f; S.tf = ahora(); S.dur = { acercar: 3000 * ritmo(), picada: 4000 * ritmo(), salida: 2800 }; }
  /* Con quién sigue el enlace cuando un satélite se pierde de vista. */
  const FLOTA = { s2: ['SENTINEL-2A', 'SENTINEL-2B', 'SENTINEL-2C'], landsat: ['LANDSAT 8', 'LANDSAT 9'], dem: ['TanDEM-X', 'TerraSAR-X'], wc: ['SENTINEL-1A', 'SENTINEL-1C', 'SENTINEL-1D'], esri: ['WORLDVIEW-3', 'GEOEYE-1', 'WORLDVIEW-2', 'LEGION 1'] };
  function siguiente() {
    const l = FLOTA[S.mision.estilo] || FLOTA.s2, i = l.indexOf(S.nombre);
    return i >= 0 ? l[(i + 1) % l.length] : l[Math.floor(S.esc.rnd() * l.length)];
  }
  function modoCamara() { S.esRadar = S.mision.estilo === 'dem' || S.mision.estilo === 'wc'; S.verIR = false; }
  /* De la vista amplia a la cámara: igual para el primero y para cada relevo. */
  async function conectar(g, m = S.mision) {
    fase('acercar'); S.tToma = ahora(); S.esc.persecucion.lado = 0; ponerSat(S.nombre);
    await espera(S.dur.acercar, g);
    fase('enlace');
    log(i18n('Enlazando con el satélite…'));
    await espera(1700, g);
    S.enlazado = true;
    log(i18n('Enlace establecido con {0}', S.nombre), 'ok');
    await espera(2600, g);
    modoCamara(); S.ir = 0; S.ruido = 0; S.perdiendo = false;
    fase('picada');
    log(i18n('Apuntando la cámara al objetivo · {0}', m.bandas));
    await espera(S.dur.picada, g);
    S.tCam = ahora(); fase('camara'); S.flash = 1;
    log(S.relevos ? i18n('Se reanuda la captura') : i18n('Capturando fotografías'), 'ok');
    luz(g);
  }
  /* De noche la cámara abre a oscuras y a los dos segundos cambia de banda. */
  async function luz(g) {
    const alt = grad(Math.asin(S.altSol));
    if (S.esRadar) { if (alt < 0) log(i18n('Es de noche: el radar trabaja igual'), 'tenue'); return; }
    if (alt >= 0) return;
    try {
      await espera(1500, g);
      log(i18n('Sin luz solar en el objetivo (sol a −{0}°)', Math.abs(alt).toFixed(0)), 'tenue');
      await espera(700, g);
      S.verIR = true; S.flash = .5; log(i18n('Cámara en infrarrojo'), 'ok');
    } catch { /* terminó */ }
  }
  async function relevo(g) {
    const ob = orbita(S.alt), th = theta(ahora());
    S.perdiendo = true; S.enlazado = false; S.relevos++;
    log(i18n('{0} sale del alcance. Señal perdida', S.nombre));
    const t0 = ahora();
    while (ahora() - t0 < 1500) { S.ruido = .25 + .75 * sat((ahora() - t0) / 1200); await espera(60, g); }
    S.saliente = { a: ob.a, b: ob.b, r: ob.r, th: theta(ahora()), w: omega(), t: ahora(), nombre: S.nombre };
    Object.assign(S.esc, nuevoPaso(S.esc.o, S.esc.rnd, S.esc));
    S.nombre = siguiente(); ponerSat(S.nombre); acomodar(2800 + 1700 + (3000 + 1700 + 2600 + 4000) * ritmo());
    fase('salida'); log(i18n('Buscando el siguiente satélite…'), 'tenue');
    await espera(S.dur.salida / ritmo(), g);
    fase('relevo');
    log(i18n('Relevo: {0}, paso {1}', S.nombre, S.esc.desc ? i18n('descendente') : i18n('ascendente')), 'ok');
    await espera(1700 / ritmo(), g);
    await conectar(g);
  }
  async function guion(g) {
    const E = S.esc;
    fase('busqueda');
    log(i18n('Buscando satélites cerca de {0}, {1}…', E.o.lat.toFixed(5), E.o.lon.toFixed(5)));
    await espera(1100, g);
    log(i18n('Calculando pasos orbitales sobre el punto'), 'tenue');
    await espera(1000, g);
    if (buf.red) await espera(3400, g);                               // que dé tiempo de ver la red y los que pasan por encima
    while (!S.mision) await espera(120, g);
    const primera = S.mision;                                        // si cambia mientras nos acercamos, el bucle hace el enlace nuevo
    const t0 = ahora();
    while (ahora() - t0 < 1600 && !S.prog.sat) await espera(120, g);
    S.nombre = S.prog.sat || S.mision.base.nombre;
    acomodar(1100 + (3000 + 1700 + 2600 + 4000) * ritmo());
    fase('encontrado'); ponerSat(S.nombre);
    log(i18n('Satélite encontrado: {0}', S.nombre), 'ok');
    log(i18n('Órbita de {0} km · {1} km/s · {2}', S.mision.base.alt, S.mision.base.vel.toFixed(2), S.mision.base.sensor), 'tenue');
    await espera(1100, g);
    let actual = primera;
    await conectar(g, primera);
    for (;;) {
      await espera(200, g);
      if (S.mision === actual) {
        if (theta(ahora()) > medioPaso(S.alt)) await relevo(g);
        continue;
      }
      actual = S.mision;
      log(i18n('Nueva captura: {0}', actual.titulo));
      const nombre = actual.base.nombre, t1 = ahora();
      while (ahora() - t1 < 1800 && !S.prog.sat) await espera(120, g);
      const real = S.prog.sat || nombre;
      if (real !== S.nombre && !(FLOTA[actual.estilo] || []).includes(S.nombre)) {
        S.rezoom = ahora(); S.enlazado = false;
        log(i18n('Enlazando con {0}…', real));
        await espera(1700, g);
        S.nombre = real; ponerSat(real); S.enlazado = true; S.flash = .8;
        log(i18n('Enlace establecido con {0}', real), 'ok');
      } else log(i18n('Se mantiene el enlace con {0}', S.nombre), 'ok');
      modoCamara(); luz(g);
      log(i18n('Apuntando la cámara · {0}', actual.bandas), 'tenue');
    }
  }

  /* ---------- mensajes */
  return function recibir(m) {
    try {
      if (m.tipo === 'init') {
        hud = m.hud; g2 = hud.getContext('2d'); base = m.base || '';
        W = m.w; H = m.h; dpr = Math.min(2, m.dpr || 1); vis = m.visible || .62; dprGL = Math.min(1.6, m.dpr || 1);
        if (m.fuentes && typeof FontFace !== 'undefined' && self.fonts) m.fuentes.forEach((b, i) => { if (b) { const f = new FontFace('Mono', b, { weight: i ? '500' : '400' }); self.fonts.add(f); f.load().catch(() => null); } });
        iniciarGL(m.gl); dimensionar();
      } else if (m.tipo === 'medir') {
        W = m.w; H = m.h; dpr = Math.min(2, m.dpr || 1); vis = m.visible || vis; dprGL = Math.min(1.6, m.dpr || 1); dimensionar();
      } else if (m.tipo === 'precarga') {
        precargar().catch(e => console.warn('orbita precarga', e));
      } else if (m.tipo === 'iniciar') {
        gen++; if (modo !== (m.modo || 'auto')) { modo = m.modo || 'auto'; techo = 1; calidad = 1; tiempos = []; dimensionarGL(); }
        Object.assign(S, { log: [], fase: '', mision: null, nombre: '', enlazado: false, prog: { teselas: 0, total: 0, bytes: 0, f: 0, sat: '' }, vistas: 0, capturas: 0, flash: 0, barrido: 0, procesando: false, rezoom: -1, tLog: 0, t0: ahora(), tCam: ahora(), alt: 786, fecha0: m.fecha, tSol: 0, ir: 0, radar: 0, verIR: false, esRadar: false, bruma: 0, sobre: null, ruido: 0, perdiendo: false, relevos: 0, saliente: null, poseFija: null, th0: 0, tTh: ahora() });
        S.zona = m.r; S.esc = nuevaEscena(m); S.altSol = pp(S.esc.o.dir, S.esc.sol); acomodar(17000);
        S.sentido = S.esc.desc ? 1 : -1;                                 // el barrido no cambia de lado aunque el relevo venga en otro rumbo
        precargar().catch(() => null);
        prepararZona({ lat: m.lat, lon: m.lon }, m.r, m.nivel).catch(e => console.warn('orbita zona', e));
        if (!corriendo) { corriendo = true; tUltimo = 0; pedirCuadro(cuadro); }
        const g = gen; guion(g).catch(() => { /* terminó */ });
      } else if (m.tipo === 'mision') {
        if (!S.mision) S.alt = m.base.alt;
        S.mision = m;
      } else if (m.tipo === 'progreso') {
        S.prog = m;
      } else if (m.tipo === 'detener') {
        corriendo = false; gen++;
      }
    } catch (e) {
      console.error('orbita', e);
      if (typeof document === 'undefined') self.postMessage({ tipo: 'error', texto: String(e && e.message || e) });
    }
  };
}

if (typeof document === 'undefined') {
  const recibir = crearMotor();
  self.onmessage = e => recibir(e.data);
  self.onerror = e => self.postMessage({ tipo: 'error', texto: String(e.message || e) });
} else self.OrbitaMotor = { crear: crearMotor };
})();
