"""Baja de NASA GIBS las tres imágenes que usa texturas_tierra.py: python descarga_gibs.py bm | noche | nubes (deja bm.png, noche.png y dia.png de 8192 x 4096)."""
import sys, io, urllib.request, time
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
Image.MAX_IMAGE_PIXELS=None
def baja(capa, sal, ancho=8192, tiempo='', fmt='image/jpeg', n=4):
    alto=ancho//2; im=Image.new('RGB',(ancho,alto)); w=ancho//(2*n); h=alto//n
    def uno(k):
        i,j=k%(2*n),k//(2*n); a=180/n
        u=f"https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi?SERVICE=WMS&REQUEST=GetMap&VERSION=1.3.0&LAYERS={capa}&CRS=EPSG:4326&BBOX={90-(j+1)*a},{-180+i*a},{90-j*a},{-180+(i+1)*a}&WIDTH={w}&HEIGHT={h}&FORMAT={fmt}{'&TIME='+tiempo if tiempo else ''}"
        for t in range(5):
            try: return i,j,Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'texturas/1.0'}),timeout=60).read())).convert('RGB')
            except Exception as e: err=e; time.sleep(2)
        raise err
    with ThreadPoolExecutor(6) as ex:
        for i,j,t in ex.map(uno,range(2*n*n)): im.paste(t,(i*w,j*h))
    im.save(sal); print(sal, im.size, flush=True)
{'bm':lambda:baja('BlueMarble_ShadedRelief_Bathymetry','bm.png',tiempo=''),
 'noche':lambda:baja('VIIRS_Black_Marble','noche.png',tiempo='2016-01-01',fmt='image/png'),
 'nubes':lambda:baja('VIIRS_NOAA20_CorrectedReflectance_TrueColor','dia.png',tiempo='2024-09-21')}[sys.argv[1]]()
