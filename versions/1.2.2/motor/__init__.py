"""Motor local de GeoMapLab de escritorio."""
import os

VERSION = '1.2.2'
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')                    # aquí no hay álgebra grande, y cada hilo reserva 32 MB al abrir
