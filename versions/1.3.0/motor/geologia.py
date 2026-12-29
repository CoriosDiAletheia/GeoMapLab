"""Geología de Macrostrat en español. Solo se traduce lo que se entiende completo; lo demás se deja como viene."""
from __future__ import annotations
import re

from .idioma import actual
from .nucleo import pedir_json

_ADJ = {'sedimentary': 'sedimentaria', 'volcanic': 'volcánica', 'volcaniclastic': 'volcaniclástica', 'metasedimentary': 'metasedimentaria', 'metavolcanic': 'metavolcánica', 'plutonic': 'plutónica', 'metamorphic': 'metamórfica', 'intrusive': 'intrusiva', 'extrusive': 'extrusiva', 'igneous': 'ígnea',
        'granitic': 'granítica', 'mafic': 'máfica', 'acidic': 'ácida', 'basic': 'básica', 'ultrabasic': 'ultrabásica', 'alluvial': 'aluvial', 'lacustrine': 'lacustre', 'felsic': 'félsica', 'intermediate': 'intermedia', 'ultramafic': 'ultramáfica', 'clastic': 'clástica', 'carbonate': 'carbonatada', 'marine': 'marina', 'continental': 'continental', 'undivided': 'sin dividir', 'silicic': 'silícica', 'basaltic': 'basáltica', 'andesitic': 'andesítica', 'rhyolitic': 'riolítica'}
_SUS = {'limestone': 'caliza', 'sandstone': 'arenisca', 'siltstone': 'limolita', 'mudstone': 'lodolita', 'shale': 'lutita', 'conglomerate': 'conglomerado', 'marble': 'mármol', 'schist': 'esquisto', 'gneiss': 'gneis', 'basalt': 'basalto', 'andesite': 'andesita', 'rhyolite': 'riolita', 'dacite': 'dacita', 'granite': 'granito',
        'granodiorite': 'granodiorita', 'diorite': 'diorita', 'gabbro': 'gabro', 'tuff': 'toba', 'ignimbrite': 'ignimbrita', 'gypsum': 'yeso', 'clay': 'arcilla', 'silt': 'limo', 'sand': 'arena', 'gravel': 'grava', 'alluvium': 'aluvión', 'colluvium': 'coluvión', 'water': 'agua', 'dolomite': 'dolomía', 'chert': 'pedernal',
        'evaporite': 'evaporita', 'slate': 'pizarra', 'phyllite': 'filita', 'quartzite': 'cuarcita', 'breccia': 'brecha', 'marl': 'marga'}
_EDAD = {'Quaternary': 'Cuaternario', 'Holocene': 'Holoceno', 'Pleistocene': 'Pleistoceno', 'Pliocene': 'Plioceno', 'Miocene': 'Mioceno', 'Oligocene': 'Oligoceno', 'Eocene': 'Eoceno', 'Paleocene': 'Paleoceno', 'Paleogene': 'Paleógeno', 'Neogene': 'Neógeno', 'Tertiary': 'Terciario', 'Cretaceous': 'Cretácico', 'Jurassic': 'Jurásico',
         'Triassic': 'Triásico', 'Permian': 'Pérmico', 'Carboniferous': 'Carbonífero', 'Pennsylvanian': 'Pensilvánico', 'Mississippian': 'Misisípico', 'Devonian': 'Devónico', 'Silurian': 'Silúrico', 'Ordovician': 'Ordovícico', 'Cambrian': 'Cámbrico', 'Precambrian': 'Precámbrico', 'Proterozoic': 'Proterozoico', 'Archean': 'Arcaico',
         'Paleozoic': 'Paleozoico', 'Mesozoic': 'Mesozoico', 'Cenozoic': 'Cenozoico', 'Phanerozoic': 'Fanerozoico'}
_PARTE = {'Early': 'temprano', 'Late': 'tardío', 'Middle': 'medio', 'Lower': 'inferior', 'Upper': 'superior'}


def _tramo(t):
    edades, adj, sus, rocas, parte = [], [], [], False, ''
    for p in re.findall(r"[A-Za-z'-]+", t):
        b = p.lower()
        if p.capitalize() in _PARTE:
            parte = _PARTE[p.capitalize()]
        elif p.capitalize() in _EDAD:
            edades.append(_EDAD[p.capitalize()] + (f' {parte}' if parte else ''))
            parte = ''
        elif b in _ADJ:
            adj.append(_ADJ[b])
        elif b in _SUS or b.rstrip('s') in _SUS:
            sus.append(_SUS.get(b) or _SUS[b.rstrip('s')])
        elif b in ('rock', 'rocks'):
            rocas = True
        elif b not in ('and', 'or', 'to'):
            return t
    if parte or re.search(r'[0-9()]', t):
        return t
    if rocas:
        pl = lambda a: a if a == 'sin dividir' else re.sub('l$', 'le', a) + 's'
        r = 'rocas ' + (' y '.join(map(pl, adj)) if ' and ' in t.lower() else ' '.join(map(pl, sorted(adj[::-1], key=lambda a: a == 'sin dividir'))))
    else:
        r = ' y '.join([x for x in (', '.join(sus), ' y '.join(adj)) if x]) if not sus or not adj else f"{', '.join(sus)} {' '.join(adj)}"
    return ', '.join(x for x in (r.strip(), ' a '.join(edades)) if x)


def en_espanol(t):
    if actual() != 'es':
        return t or ''                                                # Macrostrat ya viene en inglés
    return re.sub(r'[^,;:/]+', lambda m: (' ' if m[0][:1] == ' ' else '') + _tramo(m[0].strip()), t or '')


def unidades(lat, lon):
    d = pedir_json('https://macrostrat.org/api/v2/geologic_units/map', params={'lat': round(lat, 5), 'lng': round(lon, 5)}, segundos=40)
    return [{'nombre': en_espanol(u.get('name') or u.get('strat_name')), 'litologia': en_espanol(u.get('lith')), 'edad': en_espanol(u.get('best_int_name') or u.get('t_int_name'))} for u in d.get('success', {}).get('data') or []]
