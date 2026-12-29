# El teclado no debe mover la pantalla ni tapar lo que se escribe.   bash tests/teclado.sh
export MSYS_NO_PATHCONV=1
A=${ADB:-adb}
js() { GML_LIMITE=40 node tests/telefono.mjs js "$1" | grep -v "motor listo"; }
foto() { $A exec-out screencap -p > build/kb_$1.png; }
toca() { set -- $(js "(() => { const r = $1.getBoundingClientRect(); return [Math.round((r.x + r.width / 2) * devicePixelRatio), Math.round((r.y + r.height / 2) * devicePixelRatio)].join(' '); })()"); $A shell input tap $1 $2; }
js "(() => { mostrarIzq('generar'); return 1; })()" >/dev/null; sleep 1
toca "\$('#g-filtro')"; sleep 2; $A shell input text water; sleep 1; foto 1filtro
js "JSON.stringify([document.activeElement.id, G.filtro, \$\$('#g-lista [data-c]:not([hidden])').length + ' mapas a la vista', document.activeElement.getBoundingClientRect().top, innerHeight])"
$A shell input keyevent 4; sleep 1; js "(() => { G.filtro = ''; abrirIzq('generar'); return 1; })()" >/dev/null; sleep 1
toca "\$('#coords')"; sleep 2; $A shell input text manzanillo; sleep 2; foto 2buscar; js "\$\$('#sugerencias button').slice(0, 3).map(b => b.innerText.replace(/\\n/g, ' · ')).join(' | ')"
toca "\$('#sugerencias button')"; sleep 4; foto 3lugar
$A shell settings put system user_rotation 1; sleep 3; foto 4horizontal; $A shell settings put system user_rotation 0
