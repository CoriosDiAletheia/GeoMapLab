# Compara el catálogo completo con el motor de escritorio, dos grupos a la vez.   bash tests/todos.sh
P=../.venv/Scripts/python.exe
corre() {
  g=$1; puerto=$2; shift 2
  timeout 400 $P tests/referencia.py $g "$@" > build/ref_$g.log 2>&1
  GML_SITIO=$PWD/build/sitio_$g $P tools/servidor.py $puerto > build/serv_$g.log 2>&1 &
  sleep 2
  GML_PUERTO=$puerto GML_LIMITE=400 node tests/generar.mjs $g "$@" > build/m_$g.log 2>&1
  kill $!
  $P tests/comparar.py $g > build/comp_$g.log 2>&1
  echo "$g: $(tail -1 build/comp_$g.log)"
}
(corre terreno2 46311 orientacion rugosidad volumen stl; corre indices2 46312 ndwi ndmi ndbi bsi; corre clima2 46313 temp_media lluvia_periodo escurre encharca) &
(corre modelos 46314 infra ductos cimentar contamina apt_cultivo apt_ganado; corre suelo2 46315 arena_s ph_s carbono_s retencion_s densidad_s cic_s; corre minerales 46316 oxidos ferrico ferrosos gossan) &
wait
(corre color2 46317 falso swir geocolor) &
(corre radar 46318 inundacion humedad_radar) &
wait
