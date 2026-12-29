"""Junta las fotos de una carpeta en una sola imagen.   python hoja.py carpeta salida.jpg [alto] [patrón]"""
import sys
from pathlib import Path
from PIL import Image
fs = sorted(Path(sys.argv[1]).glob(sys.argv[4] if len(sys.argv) > 4 else '[01]*.jpg'))
H = int(sys.argv[3]) if len(sys.argv) > 3 else 820
ims = [Image.open(f).convert('RGB') for f in fs]
ims = [i.resize((round(i.width * H / i.height), H), Image.LANCZOS) for i in ims]
s = Image.new('RGB', (sum(i.width + 8 for i in ims), H), 'white'); x = 0
for i in ims: s.paste(i, (x, 0)); x += i.width + 8
s.save(sys.argv[2], quality=85)
