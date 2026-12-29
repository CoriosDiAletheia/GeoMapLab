"""Los procesos del motor: que se cierren de verdad y que abran sin preguntarle nada al sistema. Y el catálogo de órbitas."""
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from motor import orbitas, sistema
from motor.nucleo import RAIZ


class Procesos(unittest.TestCase):
    def test_terminar_no_espera_a_nadie(self):
        """Con otros hilos trabajando, el proceso acaba de inmediato y sin error."""
        p = subprocess.run([sys.executable, '-c', 'import threading,time\nfrom motor import sistema\nfor _ in range(4): threading.Thread(target=lambda: time.sleep(60)).start()\nsistema.terminar()'], cwd=RAIZ, timeout=60, check=False)
        self.assertEqual(p.returncode, 0)

    def test_el_taller_muere_con_su_padre(self):
        guion = ('import os,subprocess,time\nfrom motor import sistema\nfrom motor.nucleo import RAIZ\n'
                 "p=sistema.lanzar('motor.taller',RAIZ,{'GML_CLAVE':'x','GML_PADRE':str(os.getpid())},stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,text=True)\n"
                 'p.stdout.readline();print(p.pid,flush=True);os._exit(0)')
        pid = int(subprocess.run([sys.executable, '-c', guion], cwd=RAIZ, capture_output=True, text=True, timeout=90, check=True).stdout)
        fin = time.time() + 20
        while sistema.vive(pid) and time.time() < fin:
            time.sleep(.2)
        self.assertFalse(sistema.vive(pid))

    @unittest.skipUnless(os.name == 'nt', 'solo Windows')
    def test_version_sin_abrir_consola(self):
        import platform
        sistema.version_de_windows()
        with mock.patch('subprocess.check_output', side_effect=AssertionError('abrió una consola')):
            self.assertEqual(platform.system(), 'Windows')
            self.assertTrue(platform.machine())


class Orbitas(unittest.TestCase):
    CAB = 'OBJECT_NAME,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY\n'

    def test_solo_orbita_baja(self):
        fila = '{},2026-12-29T10:48:19.107360,{},{},53.0,10.0,20.0,30.0\n'
        t = self.CAB + ''.join(fila.format(f'STARLINK-{i}', 15.06, .0001) for i in range(1000)) + fila.format('GPS', 2.0056, .01) + fila.format('MOLNIYA', 12, .7) + 'ROTO,x,y\n'
        b = orbitas.empaquetar(t)
        self.assertEqual(int.from_bytes(b[4:8], 'little'), 1000)
        self.assertEqual(len(b), 8 + 1000 * orbitas.FILA.size)
        self.assertEqual(orbitas.FILA.unpack(b[8:8 + orbitas.FILA.size])[7], 1)

    def test_un_aviso_no_reemplaza_la_tabla(self):
        with self.assertRaises(ValueError):
            orbitas.empaquetar('GP data has not updated since your last successful download')

    def test_la_incluida_esta_sana(self):
        b = orbitas.INCLUIDA.read_bytes()
        self.assertEqual(b[:4], orbitas.MARCA)
        self.assertEqual(len(b), 8 + int.from_bytes(b[4:8], 'little') * orbitas.FILA.size)


if __name__ == '__main__':
    unittest.main()
