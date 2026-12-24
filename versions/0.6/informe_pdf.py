"""Informe PDF: llena plantilla/informe.tex con lo que hay en la carpeta de salida y lo compila
con el motor LaTeX incluido en vendor/tectonic (ver preparar_latex.py).
"""
from __future__ import annotations
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import PathPatch
from matplotlib.path import Path as Trazo
from PIL import Image

import campo
import relieve
import trazabilidad
import validacion
from constants import GML_VERSION
from utils import region_from_center, slugify

RAIZ = Path(__file__).resolve().parent
TECTONIC = RAIZ / "vendor" / "tectonic" / ("tectonic.exe" if sys.platform == "win32" else "tectonic")
CACHE = RAIZ / "vendor" / "tectonic" / "cache"
WEB = "https://coriosdialetheia.github.io/integrity-research-program/"
COLORES_LOGO = {"tinta": "#101210", "papel": "#f5f3ee", "agua": "#eceeea"}
MAX_FIGURAS = 14

_ESPECIALES = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
               "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
_SIMBOLOS = {"≥": r"$\geq$", "≤": r"$\leq$", "→": r"$\rightarrow$", "₂": r"\textsubscript{2}", "₃": r"\textsubscript{3}",
             "≈": r"$\approx$", "−": "-", "✓": r"$\surd$"}


def tex(valor) -> str:
    texto = "".join(_ESPECIALES.get(c, c) for c in str(valor).replace(">=", "≥").replace("<=", "≤"))
    texto = "".join(_SIMBOLOS.get(c, c) for c in texto)
    return texto.replace("\r", "").replace("\n\n", r"\par ").replace("\n", " ")


def _logo_pdf(destino: Path, color: str) -> None:
    svg = (RAIZ / "recursos" / "logo-mark.svg").read_text(encoding="utf-8")
    vertices, codigos = [], []
    for orden, numeros in re.findall(r"([MLZ])([^MLZ\"]*)", re.search(r'<path d="([^"]+)"', svg).group(1)):
        if orden == "Z":
            vertices.append((0, 0))
            codigos.append(Trazo.CLOSEPOLY)
        else:
            x, y = map(float, numeros.split())
            vertices.append((x, -y))
            codigos.append(Trazo.MOVETO if orden == "M" else Trazo.LINETO)
    figura = plt.figure(figsize=(1.548, 5.809))
    eje = figura.add_axes([0, 0, 1, 1])
    eje.add_patch(PathPatch(Trazo(vertices, codigos), facecolor=color, edgecolor="none"))
    eje.set_xlim(0, 154.8)
    eje.set_ylim(-580.9, 0)
    eje.axis("off")
    figura.savefig(destino, transparent=True)
    plt.close(figura)


def _curvas_portada(destino: Path, lat: float, lon: float) -> str:
    """Curvas de nivel reales del sitio como fondo de la portada."""
    try:
        region = region_from_center(lat, lon, 7.0, 9.9)
        z = relieve.dem_abierto(region, maximo=330)
    except Exception:
        return ""
    figura = plt.figure(figsize=(8.27, 11.69))
    eje = figura.add_axes([0, 0, 1, 1])
    bajo, alto = np.nanmin(z), np.nanmax(z)
    if alto - bajo > 5:
        eje.contour(np.flipud(z), levels=np.linspace(bajo, alto, 34), colors="#3e7d5a", linewidths=0.45, alpha=0.55)
    eje.plot(z.shape[1] / 2, z.shape[0] / 2, "o", ms=13, mfc="none", mec="#8fcfa8", mew=1.1)
    eje.plot(z.shape[1] / 2, z.shape[0] / 2, "o", ms=4, color="#8fcfa8")
    eje.set_aspect("auto")
    eje.axis("off")
    figura.savefig(destino, transparent=True)
    plt.close(figura)
    return r"\node at (current page.center) {\includegraphics[width=\paperwidth,height=\paperheight]{curvas.pdf}};"


def _contiene(region: dict | None, lat: float, lon: float) -> bool:
    if not region:
        return False
    if "south" in region:
        return region["south"] - 0.002 <= lat <= region["north"] + 0.002 and region["west"] - 0.002 <= lon <= region["east"] + 0.002
    return abs(region.get("center_lat", 99) - lat) < 0.01 and abs(region.get("center_lon", 999) - lon) < 0.01


def _entradas(carpeta: Path, lat: float, lon: float) -> list:
    """La version mas reciente de cada producto que cubre el sitio."""
    halladas: dict = {}
    for manifiesto in carpeta.rglob(trazabilidad.MANIFIESTO):
        for entrada in trazabilidad.leer(manifiesto.parent):
            if _contiene(entrada.get("region_wgs84"), lat, lon):
                entrada["_carpeta"] = manifiesto.parent
                previa = halladas.get(entrada["producto"])
                if not previa or previa["generado"] < entrada["generado"]:
                    halladas[entrada["producto"]] = entrada
    return sorted(halladas.values(), key=lambda e: e["generado"])


def _punto_consultado(carpeta: Path, lat: float, lon: float) -> dict:
    opciones = []
    for ruta in carpeta.rglob("*__geoscience_report.json"):
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if abs(datos["lat"] - lat) < 0.002 and abs(datos["lon"] - lon) < 0.002:
            opciones.append((ruta.stat().st_mtime, datos["datos"]))
    return max(opciones, key=lambda o: o[0])[1] if opciones else {}


def _tabla(columnas: str, encabezados: list, filas: list) -> str:
    cabeza = " & ".join(rf"\bfseries {tex(t)}" for t in encabezados) + r"\\"
    cuerpo = "\n".join(" & ".join(fila) + r"\\[2pt]" for fila in filas)
    return (rf"{{\fontsize{{8.5}}{{11}}\selectfont\begin{{longtable}}{{@{{}}{columnas}@{{}}}}\toprule {cabeza}\midrule\endhead "
            rf"{cuerpo}\bottomrule\end{{longtable}}}}")


def _columnas(*anchos) -> str:
    return "".join(rf">{{\raggedright\arraybackslash}}p{{{a}mm}}" for a in anchos)


def _fichas(diccionario: dict) -> str:
    etiquetas = {"elevacion_m": 'Elevation (m)', "ahora": 'Current conditions', "anio": 'Year summarized',
                 "temperatura_media_C": 'Mean temperature (°C)', "maxima_C": 'Maximum (°C)', "minima_C": 'Minimum (°C)',
                 "lluvia_total_mm": 'Rainfall of the year (mm)', "grupo_wrb_mas_probable": 'Most likely WRB soil group',
                 "fecha": 'Capture date', "resolucion_nativa_m": 'Native resolution (m)', "precision_m": 'Accuracy (m)'}
    filas = "".join(rf"{tex(etiquetas.get(k, k.replace('_', ' ')))} & {tex(v)}\\[2pt]" for k, v in diccionario.items())
    # tabular (no longtable): son tablas cortas que no deben partirse entre paginas
    return (f"{{\\fontsize{{8.5}}{{11}}\\selectfont\\begin{{tabular}}{{@{{}}{_columnas(62, 105)}@{{}}}}\\toprule \\bfseries Item & \\bfseries Value\\\\\\midrule {filas}\\bottomrule\\end{{tabular}}\\par}}")


def _linea(elemento: dict) -> str:
    """Un registro de una lista (geologia, sismos, minas) en una sola linea legible."""
    partes = []
    for clave, valor in elemento.items():
        if clave in ("color", "lat", "lon", "tms", "bbox", "edad_ma", "escala_del_mapa") or valor in (None, "", '(unnamed)'):
            continue
        partes.append(str(valor) if clave in ("nombre", "lugar", "litologia") else f"{clave.replace('_', ' ')} {valor}")
    return "; ".join(dict.fromkeys(partes))


def _seccion_figuras(entradas: list, trabajo: Path) -> str:
    partes, usadas = [], 0
    for entrada in entradas:
        png = next((entrada["_carpeta"] / a["archivo"] for a in entrada["archivos"] if a["archivo"].lower().endswith(".png")), None)
        if png is None or not png.exists() or usadas >= MAX_FIGURAS:
            continue
        with Image.open(png) as imagen:
            imagen = imagen.convert("RGB")
            imagen.thumbnail((2000, 2000))
            imagen.save(trabajo / f"fig{usadas}.jpg", quality=90)
        fuentes = "; ".join(f["nombre"] for f in entrada["fuentes"]) or 'not recorded'
        detalle = [f"Source: {fuentes}"]
        if entrada.get("fecha_toma"):
            detalle.append(f"captured: {entrada['fecha_toma']}")
        if entrada.get("resolucion"):
            detalle.append(f"resolution: {entrada['resolucion']}")
        detalle.append(f"generated: {entrada['generado'][:10]}")
        partes.append(r"\needspace{120mm}" + rf"\subsection{{{tex(entrada['producto'])}}}"
                      + rf"\begin{{center}}\includegraphics[width=\linewidth,height=165mm,keepaspectratio]{{fig{usadas}.jpg}}\end{{center}}"
                      + rf"{{\fontsize{{8}}{{11}}\selectfont\color{{tenue}}{tex('. '.join(detalle))}.\par}}")
        usadas += 1
    if not partes:
        return '\\section{Maps}There are no generated maps covering this site yet.'
    return '\\section{Maps}' + "\n".join(partes)


def _cuerpo(carpeta: Path, trabajo: Path, sitio: dict, observaciones: str, log) -> str:
    lat, lon = sitio["lat"], sitio["lon"]
    entradas = _entradas(carpeta, lat, lon)
    datos = _punto_consultado(carpeta, lat, lon)
    secciones = []

    if observaciones.strip():
        secciones.append(r"\section{Observaciones}" + tex(observaciones.strip()))
    log('Report: maps...')
    secciones.append(_seccion_figuras(entradas, trabajo))

    if datos:
        partes = ['\\section{Site data}']
        for titulo, resultado in datos.items():
            if titulo == 'Uncertainty':
                continue
            partes.append(rf"\needspace{{35mm}}\subsection{{{tex(titulo)}}}")
            if not resultado:
                partes.append('No records.')
            elif isinstance(resultado, dict):
                partes.append(_fichas(resultado))
            else:
                lineas = [r"\item " + tex(_linea(e)) for e in resultado[:10]]
                partes.append(r"{\fontsize{8.5}{11}\selectfont\raggedright\begin{itemize}" + "".join(lineas) + r"\end{itemize}}")
                if len(resultado) > 10:
                    partes.append(f"There are {len(resultado) - 10} more records in the JSON file attached to the request.")
        secciones.append("\n".join(partes))

    log('Report: uncertainty...')
    fichas = datos.get('Uncertainty')
    if not fichas:
        import incertidumbre
        fichas = incertidumbre.evaluar(lat, lon)
    colores = {"high": "verde", "medium": "tinta", "low": "red!60!black", 'no data': "tenue"}
    secciones.append('\\section{How much to trust each item}' + _tabla(
        _columnas(33, 27, 29, 17, 52), ['Item', 'Value', 'Margin', 'Confidence', 'Based on'],
        [[tex(f["dato"]), tex(f["valor"]), tex(f["margen"]), rf"\textcolor{{{colores.get(f['confianza'], 'tinta')}}}{{{tex(f['confianza'])}}}",
          tex(f["base"])] for f in fichas]))

    puntos = [p for p in campo.cargar(carpeta / "field") if abs(p["lat"] - lat) < 0.5 and abs(p["lon"] - lon) < 0.5]
    if puntos:
        log('Report: field data...')
        seccion = ['\\section{Field data}']
        try:
            comparacion = campo.comparar_elevacion(puntos)
        except Exception as exc:
            comparacion, problema = None, str(exc)
        filas = []
        for i, p in enumerate(puntos[:200]):
            c = comparacion["filas"][i] if comparacion else {}
            filas.append([tex(p["nombre"]), tex(f"{p['lat']:.6f}, {p['lon']:.6f}"),
                          tex("-" if p["elevacion"] is None else f"{p['elevacion']:.1f}"), tex(c.get("dem_m", "-")),
                          tex("-" if c.get("diferencia_m") is None else f"{c['diferencia_m']:+.1f}"),
                          tex(str(p["atributos"].get("notas", p["atributos"].get("tipo", "")))[:120])])
        seccion.append(_tabla(_columnas(24, 42, 17, 17, 17, 40), ['Point', 'Latitude, longitude', 'Field (m)', "DEM (m)", 'Diff. (m)', 'Notes'], filas))
        if comparacion and "rmse_m" in comparacion["resumen"]:
            r = comparacion["resumen"]
            seccion.append(tex(f"Field minus Copernicus GLO-30 at {r['con_elevacion']} points: bias {r['sesgo_m']:+} m, RMSE {r['rmse_m']} m, standard deviation {r['desviacion_m']} m. A large bias usually means a different vertical datum."))
        elif comparacion is None:
            seccion.append(tex(f"It could not be compared with the DEM: {problema}"))
        fotos = [p for p in puntos if p["atributos"].get("foto") and Path(p["atributos"]["foto"]).exists()][:6]
        for i, p in enumerate(fotos):
            with Image.open(p["atributos"]["foto"]) as imagen:
                imagen = imagen.convert("RGB")
                imagen.thumbnail((900, 900))
                imagen.save(trabajo / f"foto{i}.jpg", quality=85)
            seccion.append(rf"\begin{{minipage}}[t]{{0.485\linewidth}}\includegraphics[width=\linewidth,height=65mm,keepaspectratio]{{foto{i}.jpg}}\\"
                           rf"{{\fontsize{{8}}{{10}}\selectfont {tex(p['nombre'])}}}\end{{minipage}}\hfill")
        secciones.append("\n".join(seccion))

    log('Report: validation...')
    casos = validacion.ejecutar()
    secciones.append('\\section{Validation of the calculations}' + tex(
        f"{sum(c['pasa'] for c in casos)} of {len(casos)} tests against surfaces with a known answer were within tolerance. They check the formulas, not the accuracy of the elevation model.") + _tabla(
        _columnas(92, 27, 27, 17), ['Test', 'Obtained', 'Expected', 'Result'],
        [[tex(c["prueba"]), tex(f"{c['obtenido']:g}"), tex(f"{c['esperado']:g}"), "passes" if c["pasa"] else '\\bfseries FAILS'] for c in casos]))

    if entradas:
        filas = []
        for e in entradas:
            archivos = r"\newline ".join(rf"\texttt{{{tex(a['sha256'][:12])}}} {tex(a['archivo'][-38:])}" for a in e["archivos"][:4])
            licencias = r"\newline ".join(tex(f"{f['nombre']}: {f['licencia']}") for f in e["fuentes"])
            filas.append([tex(e["producto"]), licencias, archivos])
        secciones.append('\\section{Traceability}' + tex('Source, license and SHA-256 fingerprint (first 12 characters) of each file.')
                         + _tabla(_columnas(35, 65, 66), ['Product', 'Source and license', 'Files'], filas))

    secciones.append('\\section{Scope and limitations}' + tex(
        'This report gathers public data obtained remotely. It does not replace a site survey, sampling or the judgement of a responsible professional. The geological mapping is regional, the soils are a statistical model, the mineral indices are not concentrations and the deposit records are points. Before using the content for commercial purposes, review the terms of each source listed in Traceability.'))
    return "\n".join(secciones)


def compilar(trabajo: Path, archivo: str = "informe.tex", en_linea: bool = False) -> Path:
    """Compila con el Tectonic incluido; sin red si la cache ya tiene todo."""
    if not TECTONIC.exists():
        raise RuntimeError('The bundled LaTeX compiler is missing. Run once:  python preparar_latex.py')
    entorno = {**os.environ, "TECTONIC_CACHE_DIR": str(CACHE)}
    opciones = {"cwd": trabajo, "env": entorno, "capture_output": True, "text": True, "errors": "replace",
                "timeout": 900, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    orden = [str(TECTONIC), "-X", "compile", archivo]
    resultado = subprocess.run(orden + ([] if en_linea else ["--only-cached"]), **opciones)
    if resultado.returncode and not en_linea:  # falta algun paquete en la cache
        resultado = subprocess.run(orden, **opciones)
    if resultado.returncode:
        raise RuntimeError('LaTeX could not compile the report:\n' + resultado.stderr[-1500:])
    return trabajo / Path(archivo).with_suffix(".pdf").name


def generar(carpeta: Path, sitio: dict, titulo: str = 'Technical site report', autor: str = "", cliente: str = "",
            observaciones: str = "", log=print, en_linea: bool = False) -> Path:
    """sitio = {"nombre", "lat", "lon"}. Devuelve la ruta del PDF."""
    fecha = dt.date.today()
    meses = 'January February March April May June July August September October November December'.split()
    fecha_larga = f"{meses[fecha.month - 1]} {fecha.day}, {fecha.year}"
    creditos = [f"Prepared for: {tex(cliente)}" if cliente.strip() else "", f"Prepared by: {tex(autor)}" if autor.strip() else "",
                fecha_larga, f"GeoMapLab {GML_VERSION}"]
    with tempfile.TemporaryDirectory(prefix="gml_informe_") as temporal:
        trabajo = Path(temporal)
        shutil.copytree(RAIZ / "recursos" / "fuentes", trabajo / "fuentes")
        for variante, color in COLORES_LOGO.items():
            _logo_pdf(trabajo / f"logo-{variante}.pdf", color)
        log('Report: cover...')
        reemplazos = {
            "WEB": WEB, "SITIO": tex(sitio["nombre"]), "TITULO": tex(titulo), "FECHA": fecha_larga,
            "COORDENADAS": tex(f"{sitio['lat']:.6f}, {sitio['lon']:.6f}"), "CREDITOS": r"\\".join(c for c in creditos if c),
            'CONTOURS': _curvas_portada(trabajo / "curvas.pdf", sitio["lat"], sitio["lon"]),
            "CUERPO": _cuerpo(carpeta, trabajo, sitio, observaciones, log),
        }
        plantilla = (RAIZ / "plantilla" / "informe.tex").read_text(encoding="utf-8")
        documento = re.sub(r"<<([A-Z]+)>>", lambda m: reemplazos[m.group(1)], plantilla)
        (trabajo / "informe.tex").write_text(documento, encoding="utf-8")
        log('Report: compiling with LaTeX...')
        pdf = compilar(trabajo, en_linea=en_linea)
        destino = carpeta / "reports"
        destino.mkdir(parents=True, exist_ok=True)
        base = f"{slugify(sitio['nombre'])}__informe_{dt.datetime.now():%Y%m%d_%H%M%S}"
        final = destino / f"{base}.pdf"
        shutil.copy(pdf, final)
        shutil.copy(trabajo / "informe.tex", destino / f"{base}.tex")
    return final
