"""Crea la llave con que se firma la APK, fuera del repositorio. Si ya existe no la toca.   python firma.py CARPETA KEYTOOL"""
import secrets
import subprocess
import sys
from pathlib import Path

d, keytool = Path(sys.argv[1]).resolve(), sys.argv[2]
j, p = d / 'geomaplab.jks', d / 'firma.properties'
if j.exists() or p.exists():
    sys.exit('Ya hay una firma ahí: se queda como está.')
d.mkdir(parents=True, exist_ok=True)
c = secrets.token_urlsafe(24)
subprocess.run([keytool, '-genkeypair', '-keystore', str(j), '-storetype', 'PKCS12', '-alias', 'geomaplab', '-keyalg', 'RSA', '-keysize', '4096', '-validity', '12000', '-storepass', c, '-dname', 'CN=GeoMapLab, O=Integrity Research Program'], check=True, capture_output=True)
p.write_text(f'almacen={j.as_posix()}\nclave={c}\nalias=geomaplab\n', encoding='utf-8')
print('firma lista en', d)
