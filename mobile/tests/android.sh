# En un emulador recién encendido: las APK firmadas se instalan una sobre otra y la de depuración hace mapas y un reporte.   bash mobile/tests/android.sh
set -eu
cd "$(dirname "$0")/.."
PK=io.github.coriosdialetheia.geomaplab; export ADB=adb; mkdir -p build
adb install ../dist/GeoMapLab-*-Android-light.apk; adb install -r ../dist/GeoMapLab-*-Android.apk
adb shell am start -W -n $PK/.Principal; sleep 40; adb exec-out screencap -p > build/firmada.png
adb shell pidof $PK; adb uninstall $PK
adb install android/app/build/outputs/apk/debug/app-debug.apk; adb shell am start -W -n $PK/.Principal; sleep 20
paso() { GML_LIMITE=$1 node tests/telefono.mjs "${@:2}" 2>&1 | grep -E '^[0-9.]+ s |^\[|^1$|AGOTADO|Error:' | tee -a build/pasos.txt; }
paso 240 area
paso 600 calculo generar pendiente infra cobertura
paso 600 calculo reporte
paso 60 js "JSON.stringify(['infra', EST.infra.lista, Motor.trabajo.estado])"
echo "::notice::Android $(tr '\n' ' ' < build/pasos.txt)"
grep -q AGOTADO build/pasos.txt && exit 1
[ "$(grep -c '\["listo"' build/pasos.txt)" = 2 ] && grep -q '"infra",true,"listo"' build/pasos.txt
