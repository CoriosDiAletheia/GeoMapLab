# Instala la app en un simulador de iPhone y hace mapas y un reporte de verdad.   bash mobile/tests/ios.sh RUTA/GeoMapLab.app SALIDA
set -u
APP=$1; SALE=$2; PK=io.github.coriosdialetheia.geomaplab; LIMITE=${GML_LIMITE:-1200}
AQUI=$(cd "$(dirname "$0")" && pwd); mkdir -p "$SALE"; SALE=$(cd "$SALE" && pwd)       # simctl solo acepta rutas completas
ID=$(xcrun simctl list devices available -j | python3 -c "import json,sys; d=json.load(sys.stdin)['devices']; print([x['udid'] for k in sorted(d, key=lambda k: [int(n) for n in k.split('iOS-')[-1].split('-')] if 'iOS-' in k else [0]) if 'iOS-' in k for x in d[k] if x['name'].startswith('iPhone')][-1])")
xcrun simctl boot "$ID"; xcrun simctl bootstatus "$ID" -b | tail -1
xcrun simctl install "$ID" "$APP" || exit 1
export SIMCTL_CHILD_GML_PRUEBA="const MAPAS = ${GML_MAPAS:-['natural', 'pendiente', 'cobertura']}; $(cat "$AQUI/ios.js")"
for i in 1 2 3; do xcrun simctl launch --stdout="$SALE/consola.txt" --stderr="$SALE/errores.txt" "$ID" $PK && break; [ $i = 3 ] && exit 1; sleep 10; done
D=$(xcrun simctl get_app_container "$ID" $PK data); N="$D/Library/Application Support/datos"; t=0; antes=''
while [ $t -lt "$LIMITE" ]; do
  sleep 5; t=$((t + 5)); p=$(cat "$N/prueba-pasos.json" 2>/dev/null || true)
  if [ "$p" != "$antes" ]; then antes=$p; echo "$t s: $p" | cut -c1-1500; xcrun simctl io "$ID" screenshot "$SALE/$t.png" >/dev/null 2>&1; fi
  if [ -s "$N/prueba-fallo.json" ]; then echo "falló: $(cat "$N/prueba-fallo.json")"; break; fi
  case "$p" in *'"fin"'*) break;; esac
done
xcrun simctl io "$ID" screenshot "$SALE/final.png" >/dev/null 2>&1
echo "$antes" > "$SALE/pasos.json"; cp -R "$D/Documents" "$SALE/resultados" 2>/dev/null
xcrun simctl spawn "$ID" log show --last 20m --predicate 'process == "GeoMapLab"' --style compact 2>/dev/null | grep -iE "error|fault|exception" | tail -80 > "$SALE/registro.txt"
python3 - "$SALE/pasos.json" <<'P'
import json, sys
p = json.loads(open(sys.argv[1]).read() or '[]')
ok = bool(p) and p[-1][0] == 'fin' and p[-1][2] is True
print('::notice::iOS', 'pasa' if ok else 'FALLA', json.dumps(p[:-2], ensure_ascii=False)[:3000])
sys.exit(not ok)
P
