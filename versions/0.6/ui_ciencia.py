"""Pestanas de datos de campo, herramientas de geologo, informe PDF y exportacion."""
from __future__ import annotations
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

import campo
import formatos
import herramientas
import informe_pdf
import validacion
from utils import parse_coord_block, region_from_center, slugify


class _Tab(ttk.Frame):
    """Base: caja de texto de resultados y trabajos en segundo plano."""
    titulo_error = "GeoMapLab"

    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.botones: list = []

    def carpeta(self) -> Path:
        return Path(self.app.output_var.get().strip())

    def puntos_pestana_1(self) -> list:
        return parse_coord_block(self.app.coords_text.get("1.0", "end").strip())

    def boton(self, padre, texto, accion, **pack):
        b = ttk.Button(padre, text=texto, command=accion)
        b.pack(**pack)
        self.botones.append(b)
        return b

    def mostrar(self, contenido: str):
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("end", contenido)
        self.texto.configure(state="disabled")

    def error(self, mensaje):
        messagebox.showerror(self.titulo_error, str(mensaje))

    def lanzar(self, trabajo):
        for b in self.botones:
            b.configure(state="disabled")

        def envoltura():
            try:
                trabajo()
            except Exception as exc:
                self.app.log(f"ERROR {exc}")
                self.app.after(0, self.error, str(exc))
            finally:
                self.app.after(0, lambda: [b.configure(state="normal") for b in self.botones])

        threading.Thread(target=envoltura, daemon=True).start()


class TabCampo(_Tab):
    titulo_error = 'Field data'

    def __init__(self, master, app):
        super().__init__(master, app)
        self.puntos: list = []
        self.lado_var = tk.StringVar(value="8")
        self.origen_var = tk.StringVar(value="pestana1")
        self.herramienta_var = tk.StringVar(value=herramientas.HERRAMIENTAS[0])
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        barra = ttk.Frame(self)
        barra.grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.boton(barra, 'Import points...', self.importar_archivo, side="left")
        self.boton(barra, 'Import photo folder...', self.importar_fotos, side="left", padx=6)
        self.boton(barra, 'Load saved', self.cargar, side="left")
        self.boton(barra, 'Copy to tab 1', self.a_pestana_1, side="left", padx=6)
        self.boton(barra, 'Compare elevation with the DEM', self.comparar, side="left")

        self.tabla = ttk.Treeview(self, columns=("nombre", "lat", "lon", "elev", "notas"), show="headings", height=5)
        for clave, titulo, ancho in (("nombre", 'Point', 130), ("lat", 'Latitude', 100), ("lon", 'Longitude', 100),
                                     ("elev", 'Elevation', 80), ("notas", 'Notes', 360)):
            self.tabla.heading(clave, text=titulo)
            self.tabla.column(clave, width=ancho, anchor="w")
        self.tabla.grid(row=1, column=0, sticky="nsew")

        caja = ttk.LabelFrame(self, text='Geologist tools (Copernicus 30 m terrain, no API key)', padding=8)
        caja.grid(row=2, column=0, sticky="ew", pady=8)
        ttk.Combobox(caja, textvariable=self.herramienta_var, values=herramientas.HERRAMIENTAS, state="readonly", width=32).pack(side="left")
        ttk.Label(caja, text='Points:').pack(side="left", padx=(10, 4))
        ttk.Radiobutton(caja, text='tab 1', variable=self.origen_var, value="pestana1").pack(side="left")
        ttk.Radiobutton(caja, text='from the field', variable=self.origen_var, value="campo").pack(side="left", padx=4)
        ttk.Label(caja, text='Minimum side (km):').pack(side="left", padx=(10, 4))
        ttk.Entry(caja, textvariable=self.lado_var, width=6).pack(side="left")
        self.boton(caja, 'Run', self.ejecutar, side="left", padx=10)

        ttk.Label(self, foreground="#555", wraplength=900, justify="left", text=(
            'Profile: joins the points in order. Basin: the one that drains through the first point. Volume: polygon with 3 or more points in order. Import CSV (lat, lon), GPX, KML/KMZ, GeoJSON or photos with GPS.')).grid(row=3, column=0, sticky="w")
        self.texto = scrolledtext.ScrolledText(self, font=("Consolas", 9), wrap="word", height=7, state="disabled")
        self.texto.grid(row=4, column=0, sticky="nsew", pady=(6, 0))

    def _llenar(self):
        self.tabla.delete(*self.tabla.get_children())
        for p in self.puntos:
            notas = p["atributos"].get("notas") or p["atributos"].get("fecha") or ""
            self.tabla.insert("", "end", values=(p["nombre"], f"{p['lat']:.6f}", f"{p['lon']:.6f}",
                                                 "-" if p["elevacion"] is None else f"{p['elevacion']:.1f}", notas))

    def _agregar(self, origen):
        try:
            nuevos = campo.importar(origen)
            if not nuevos:
                raise ValueError('No points were found (photos need a GPS location).')
            previos = self.puntos or campo.cargar(self.carpeta() / "field")
            llaves = {(p["nombre"], p["lat"], p["lon"]) for p in previos}
            self.puntos = previos + [p for p in nuevos if (p["nombre"], p["lat"], p["lon"]) not in llaves]
            ruta = campo.guardar(self.puntos, self.carpeta() / "field")
        except Exception as exc:
            self.error(exc)
            return
        self._llenar()
        self.mostrar(f"{len(nuevos)} points read; {len(self.puntos)} in the project.\nSaved in {ruta}")

    def importar_archivo(self):
        ruta = filedialog.askopenfilename(filetypes=[('Field points', "*.csv *.gpx *.kml *.kmz *.geojson *.json *.jpg *.jpeg"), ('All', "*.*")])
        if ruta:
            self._agregar(ruta)

    def importar_fotos(self):
        ruta = filedialog.askdirectory()
        if ruta:
            self._agregar(ruta)

    def cargar(self):
        self.puntos = campo.cargar(self.carpeta() / "field")
        self._llenar()
        self.mostrar(f"{len(self.puntos)} points saved in this project.")

    def a_pestana_1(self):
        if not self.puntos:
            self.error('Import or load points first.')
            return
        self.app.coords_text.delete("1.0", "end")
        self.app.coords_text.insert("1.0", "\n".join(f"{p['nombre'].replace(',', ' ')}, {p['lat']:.6f}, {p['lon']:.6f}" for p in self.puntos))
        self.mostrar('The field points are now the coordinates of tab 1.')

    def comparar(self):
        if not self.puntos:
            self.error('Import or load points first.')
            return
        puntos = list(self.puntos)

        def trabajo():
            r = campo.comparar_elevacion(puntos)
            lineas = [f"{f['nombre']}: field {f['campo_m']} m, DEM {f['dem_m']} m, difference {f['diferencia_m']}" for f in r["filas"]]
            self.app.after(0, self.mostrar, f"Summary: {r['resumen']}\n" + "\n".join(lineas))

        self.lanzar(trabajo)

    def ejecutar(self):
        try:
            puntos = list(self.puntos) if self.origen_var.get() == "campo" else self.puntos_pestana_1()
            if not puntos:
                raise ValueError('No field points are loaded.')
            lado = float(self.lado_var.get())
            if not 0.5 <= lado <= 100:
                raise ValueError('The side must be between 0.5 and 100 km.')
            nombre = self.herramienta_var.get()
            region = region_from_center(puntos[0]["lat"], puntos[0]["lon"], lado, lado)
            if len(puntos) > 1 and nombre != 'Basin and drainage network':
                todos = campo.region_de(puntos, 1.0)
                region = region_from_center(todos["center_lat"], todos["center_lon"],
                                            max(todos["width_km"], lado), max(todos["height_km"], lado))
        except Exception as exc:
            self.error(exc)
            return
        presentacion = self.app._recolectar_presentacion()
        carpeta = self.carpeta() / "herramientas"
        self.app.log(f"Tool: {nombre}...")

        def trabajo():
            rutas, resumen = herramientas.ejecutar(nombre, region, puntos, carpeta, slugify(puntos[0]["nombre"]), presentacion)
            self.app.after(0, self.mostrar, resumen + "\n\n" + "\n".join(rutas))
            self.app.log(resumen)

        self.lanzar(trabajo)


class TabInforme(_Tab):
    titulo_error = 'Report'

    def __init__(self, master, app):
        super().__init__(master, app)
        self.titulo_var = tk.StringVar(value='Technical site report')
        self.cliente_var = tk.StringVar()
        self.autor_var = tk.StringVar()
        self.columnconfigure(1, weight=1)
        self.rowconfigure(5, weight=1)
        ttk.Label(self, text='PDF report of the first coordinate of tab 1, with everything generated about that site.',
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        for fila, (texto, variable) in enumerate((('Title', self.titulo_var), ('Prepared for', self.cliente_var), ('Prepared by', self.autor_var)), 1):
            ttk.Label(self, text=texto).grid(row=fila, column=0, sticky="w", padx=(0, 8), pady=2)
            ttk.Entry(self, textvariable=variable).grid(row=fila, column=1, sticky="ew", pady=2)
        ttk.Label(self, text='Remarks').grid(row=4, column=0, sticky="nw", pady=2)
        self.observaciones = scrolledtext.ScrolledText(self, font=("Segoe UI", 10), wrap="word", height=5)
        self.observaciones.grid(row=4, column=1, sticky="ew", pady=2)
        self.texto = scrolledtext.ScrolledText(self, font=("Consolas", 9), wrap="word", height=8, state="disabled")
        self.texto.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=8)
        barra = ttk.Frame(self)
        barra.grid(row=6, column=0, columnspan=2, sticky="w")
        self.boton(barra, 'Generate PDF report', self.informe, side="left")
        self.boton(barra, 'Export to QGIS and Google Earth', self.exportar, side="left", padx=6)
        self.boton(barra, 'Validate calculations', self.validar, side="left")
        self.boton(barra, 'Open output folder', self.abrir, side="left", padx=6)

    def informe(self):
        try:
            sitio = self.puntos_pestana_1()[0]
        except Exception as exc:
            self.error(exc)
            return
        datos = {"titulo": self.titulo_var.get().strip() or 'Technical site report', "cliente": self.cliente_var.get(),
                 "autor": self.autor_var.get(), "observaciones": self.observaciones.get("1.0", "end")}
        carpeta = self.carpeta()
        self.mostrar('Generating the report (it takes from a few seconds to a couple of minutes)...')

        def trabajo():
            ruta = informe_pdf.generar(carpeta, sitio, log=self.app.log, **datos)
            self.app.log(f"PDF report: {ruta}")
            self.app.after(0, self.mostrar, f"Report created:\n{ruta}")
            if hasattr(os, "startfile"):
                os.startfile(ruta)

        self.lanzar(trabajo)

    def exportar(self):
        carpeta = self.carpeta()

        def trabajo():
            rutas, resumen = formatos.exportar_proyecto(carpeta)
            self.app.after(0, self.mostrar, resumen + "\n\n" + "\n".join(rutas))
            self.app.log('Export ready.')

        self.lanzar(trabajo)

    def validar(self):
        carpeta = self.carpeta()

        def trabajo():
            ruta, texto = validacion.informe(carpeta)
            self.app.after(0, self.mostrar, texto + f"\n\nSaved in {ruta}")

        self.lanzar(trabajo)

    def abrir(self):
        carpeta = self.carpeta()
        carpeta.mkdir(parents=True, exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(carpeta)
