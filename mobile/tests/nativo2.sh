# Teclado, giro, dibujo con el dedo, segundo plano y tamaño máximo.   bash tests/nativo2.sh parte
export MSYS_NO_PATHCONV=1
A=${ADB:-adb}
PK=io.github.coriosdialetheia.geomaplab
js() { GML_LIMITE=${2:-30} node tests/telefono.mjs js "$1" | grep -v "motor listo"; }
foto() { $A exec-out screencap -p > build/n2_$1.png; }
toca() { set -- $(js "(() => { const r = $1.getBoundingClientRect(); return [Math.round((r.x + r.width / 2) * devicePixelRatio), Math.round((r.y + r.height / 2) * devicePixelRatio)].join(' '); })()"); $A shell input tap $1 $2; }
if [ "$1" = "a" ]; then
  js "(() => { \$('#dialog').open && \$('#dialog').close('no'); mostrarIzq('generar'); return 1; })()" >/dev/null; sleep 1
  toca "\$('#g-filtro')"; sleep 2; $A shell input text agua; sleep 1; foto 1teclado; $A shell input keyevent 4; sleep 1
  js "(() => { G.filtro = ''; abrirIzq(panelIzq); return 1; })()" >/dev/null; sleep 1
  $A shell settings put system accelerometer_rotation 0; $A shell settings put system user_rotation 1; sleep 3; js "(() => { mostrarIzq('areas'); return innerWidth + 'x' + innerHeight; })()"; sleep 2; foto 2horizontal; $A shell settings put system user_rotation 0; sleep 2
  js "(() => { empezarDibujo('poligono'); return 1; })()" >/dev/null; sleep 1; for p in "300 900" "800 950" "700 1500" "350 1450"; do $A shell input tap $p; sleep 0.4; done; sleep 1; foto 3dibujo; toca "\$('#dibujo-ok')"; sleep 2; foto 4nombre; $A shell input keyevent 4
fi
if [ "$1" = "b" ]; then
  echo "--- máximo: mosaico y relieve a la resolución más fina"
  js "(async () => { G.o.modo = 'min'; const p = await api('estimar', { area: E.areas[0].id, claves: ['mosaico', 'sombra'], opciones: { modo: 'min' } }); void arrancar('generar', { area: E.areas[0].id, claves: ['mosaico', 'sombra'], opciones: { modo: 'min' } }); await new Promise(r => setTimeout(r, 6000)); return JSON.stringify(p.map(x => [x.clave, x.p, x.w * x.h / 1e6 + ' Mpx', x.porque])); })()"
  $A shell input keyevent 3; sleep 1; echo "en segundo plano"; sleep 45
  $A shell dumpsys notification --noredact 2>/dev/null | grep -E "pkg=$PK|android.title=|android.text=" | grep -A2 "$PK" | head -8 | cut -c1-140
  $A shell am start -n $PK/.Principal >/dev/null 2>&1; sleep 2
  js "JSON.stringify([Motor.trabajo?.estado, Motor.trabajo?.texto, Motor.trabajo?.segundos, Motor.trabajo?.error, Motor.trabajo?.resultado?.fallos])"
  $A shell "dumpsys meminfo $PK | grep -E 'TOTAL PSS'; ps -A -o RSS,NAME | grep sandboxed | sort -rn | head -2"; foto 5max
fi
