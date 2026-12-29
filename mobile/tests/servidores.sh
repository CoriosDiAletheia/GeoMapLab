# levanta un servidor por grupo: puerto fijo, carpeta propia
i=46201; for g in relieve sentinel otros clima; do (GML_SITIO=$PWD/build/sitio_$g ../.venv/Scripts/python.exe tools/servidor.py $i >/dev/null 2>&1 &); i=$((i+1)); done; sleep 1.5
