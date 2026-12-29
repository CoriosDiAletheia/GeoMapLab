# corre igual en los dos motores: guarda los insumos del balance de agua
import numpy as np, json
from motor import extra as X, agua as W
g0 = {}
_b = X.Extra._balance
def balance(self, rej):
    r = _b(self, rej)
    s = self._suelos(rej); z, p, c = self._terreno(rej)
    np.savez(DONDE, z=z, p=p, c=c, **{k: v for k, v in s.items() if hasattr(v, 'shape')}, **{'m_' + k: v for k, v in r['mapa'].items()})
    return r
X.Extra._balance = balance
