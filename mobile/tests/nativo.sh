# Prueba en el emulador lo que hace el teléfono y no la página.   bash tests/nativo.sh
export MSYS_NO_PATHCONV=1
A=${ADB:-adb}
PK=io.github.coriosdialetheia.geomaplab
js() { GML_LIMITE=40 node tests/telefono.mjs js "$1" | grep -v "motor listo"; }
arriba() { $A shell dumpsys activity activities | grep -m1 -E "topResumedActivity" | sed 's/.*u0 //; s/ t[0-9].*//'; }
foto() { $A exec-out screencap -p > build/nat_$1.png; }
vuelve() { $A shell input keyevent 4; sleep 1; }
$A shell pm grant $PK android.permission.ACCESS_FINE_LOCATION; $A shell pm grant $PK android.permission.ACCESS_COARSE_LOCATION
$A emu geo fix -103.7241 19.2433 500 >/dev/null
echo "--- ubicación"; js "Movil.dondeEstoy().then(p => JSON.stringify(p), e => 'ERROR ' + e.message)"
echo "--- descargas"; js "(async () => { const t = await (await Nativo.traer('lista', { raiz: 'resultados' })).json(); const r = t.find(x => x[0].endsWith('report.pdf'))[0]; await Nativo.llamar('descargas', r); return r; })()"; $A shell ls -la /sdcard/Download/GeoMapLab | tail -1
echo "--- compartir carpeta como ZIP"; js "(async () => { const t = await (await Nativo.traer('lista', { raiz: 'resultados' })).json(); await Nativo.llamar('compartir', [t.find(x => x[1] < 0 && !x[0].includes('/'))[0]]); return 'ok'; })()"; sleep 2; arriba; foto compartir; vuelve
echo "--- abrir el PDF con otra app"; js "(async () => { const t = await (await Nativo.traer('lista', { raiz: 'resultados' })).json(); return Nativo.llamar('abrir', t.find(x => x[0].endsWith('report.pdf'))[0]).then(() => 'ok', e => 'sin app: ' + e.message); })()"; sleep 2; arriba; foto abrir; vuelve
$A shell am start -n $PK/.Principal >/dev/null 2>&1; sleep 1
echo "--- app Archivos"; $A shell content query --uri content://$PK.documentos/root 2>&1 | cut -c1-160 | head -2
echo "--- clave cifrada"; js "(async () => { const a = await api('claves/guardar', { proveedor: 'opentopography', valor: 'notarealkey0123456789abcdef012345' }); const b = await api('claves/borrar', { proveedor: 'opentopography' }); return a[0].puesta + ' ' + a[0].donde + ' / ' + b[0].puesta; })()"
echo "--- teclado"; js "(() => { mostrarIzq('generar'); setTimeout(() => \$('#g-filtro').scrollIntoView(), 100); const r = \$('#g-filtro').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, devicePixelRatio].join(' '); })()" > build/toque.txt; read X Y D < build/toque.txt; $A shell input tap $(python -c "print(round($X*$D), round($Y*$D))"); sleep 2; $A shell input text agua; sleep 1; foto teclado; vuelve
echo "--- cancelar"; js "(async () => { G.sel = new Set(['ndvi']); arrancar('generar', { area: E.area, claves: ['ndvi'], opciones: {} }); while (Motor.trabajo?.estado !== 'activo') await new Promise(r => setTimeout(r, 100)); await new Promise(r => setTimeout(r, 2500)); const t = performance.now(); await api('cancelar', {}); while (Motor.trabajo.estado === 'activo') await new Promise(r => setTimeout(r, 50)); return Motor.trabajo.estado + ' en ' + Math.round(performance.now() - t) + ' ms'; })()"
