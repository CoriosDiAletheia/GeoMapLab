"""Pestanas de geociencias y de proximas tomas satelitales."""
from __future__ import annotations
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

from geociencias import CAPAS, generar_capa, informe_punto
from proximas_tomas import NOTAS, proximas_tomas
from utils import parse_coord_block, region_from_center, slugify


def _primer_punto(app) -> dict:
    return parse_coord_block(app.coords_text.get("1.0", "end").strip())[0]


class TabGeociencias(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.lado_var = tk.StringVar(value="10")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        ttk.Label(self, text='Uses the first coordinate of tab 1 as the center. No API key needed.',
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        izquierda = ttk.Frame(self)
        izquierda.grid(row=1, column=0, sticky="ns", padx=(0, 10))
        ttk.Label(izquierda, text='Layers (Ctrl+click for several):').pack(anchor="w")
        self.lista = tk.Listbox(izquierda, selectmode="extended", exportselection=False, width=40, height=12)
        for nombre in CAPAS:
            self.lista.insert("end", nombre)
        self.lista.pack(fill="y", expand=True)
        fila = ttk.Frame(izquierda)
        fila.pack(anchor="w", pady=(6, 0))
        ttk.Label(fila, text='Side of the region (km):').pack(side="left")
        ttk.Entry(fila, textvariable=self.lado_var, width=7).pack(side="left", padx=(6, 0))
        self.boton_capas = ttk.Button(izquierda, text='Generate selected layers', command=self.generar)
        self.boton_capas.pack(anchor="w", pady=(8, 0))
        self.boton_informe = ttk.Button(izquierda, text='Full report of the point', command=self.informar)
        self.boton_informe.pack(anchor="w", pady=(4, 0))

        self.texto = scrolledtext.ScrolledText(self, font=("Consolas", 9), wrap="word", height=12, state="disabled")
        self.texto.grid(row=1, column=1, sticky="nsew")

    def _mostrar(self, contenido: str):
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("end", contenido)
        self.texto.configure(state="disabled")

    def _lanzar(self, trabajo):
        for boton in (self.boton_capas, self.boton_informe):
            boton.configure(state="disabled")

        def envoltura():
            try:
                trabajo()
            except Exception as exc:
                self.app.log(f"ERROR {exc}")
                self.app.after(0, messagebox.showerror, 'Geosciences', str(exc))
            finally:
                self.app.after(0, lambda: [b.configure(state="normal") for b in (self.boton_capas, self.boton_informe)])

        threading.Thread(target=envoltura, daemon=True).start()

    def informar(self):
        try:
            punto = _primer_punto(self.app)
        except Exception as exc:
            messagebox.showerror('Coordinates', str(exc))
            return
        carpeta = Path(self.app.output_var.get().strip()) / "geociencias"
        self.app.log(f"Requesting information about {punto['nombre']}...")

        def trabajo():
            ruta, texto = informe_punto(punto["nombre"], punto["lat"], punto["lon"], carpeta, slugify(punto["nombre"]), self.app.log)
            self.app.after(0, self._mostrar, texto)
            self.app.log(f"Report saved: {ruta}")

        self._lanzar(trabajo)

    def generar(self):
        try:
            punto = _primer_punto(self.app)
            lado = float(self.lado_var.get())
            if not 0.2 <= lado <= 100:
                raise ValueError('The side must be between 0.2 and 100 km.')
            elegidas = [self.lista.get(i) for i in self.lista.curselection()]
            if not elegidas:
                raise ValueError('Select at least one layer.')
        except Exception as exc:
            messagebox.showerror('Geosciences', str(exc))
            return
        carpeta = Path(self.app.output_var.get().strip()) / "geociencias"
        presentacion = self.app._recolectar_presentacion()
        region = region_from_center(punto["lat"], punto["lon"], lado, lado)

        def trabajo():
            hechas, fallidas = [], []
            for nombre in elegidas:
                self.app.log(f"Generating layer: {nombre}...")
                try:
                    hechas += generar_capa(nombre, region, [punto], carpeta, slugify(punto["nombre"]), presentacion, self.app.log)
                except Exception as exc:
                    fallidas.append(f"{nombre}: {exc}")
                    self.app.log(f"NOTICE {nombre}: {exc}")
            resumen = 'Files created:\n' + "\n".join(hechas or ["(ninguno)"])
            if fallidas:
                resumen += '\n\nCould not be generated:\n' + "\n".join(fallidas)
            self.app.after(0, self._mostrar, resumen)

        self._lanzar(trabajo)


class TabProximas(ttk.Frame):
    COLUMNAS = (("fecha", 'Local date', 130), ("satelite", 'Satellite', 95), ("tipo", 'Type', 150),
                ("resolucion", 'Resolution', 260), ("nubes", 'Clouds', 55), ("confianza", 'Confidence', 70))

    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.dias_var = tk.StringVar(value="15")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        barra = ttk.Frame(self)
        barra.grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Label(barra, text='Next').pack(side="left")
        ttk.Entry(barra, textvariable=self.dias_var, width=5).pack(side="left", padx=6)
        ttk.Label(barra, text='days, over the first coordinate of tab 1').pack(side="left", padx=(0, 12))
        self.boton = ttk.Button(barra, text='When is the next photo?', command=self.buscar)
        self.boton.pack(side="left")

        self.tabla = ttk.Treeview(self, columns=[c[0] for c in self.COLUMNAS], show="headings", height=9)
        for clave, titulo, ancho in self.COLUMNAS:
            self.tabla.heading(clave, text=titulo)
            self.tabla.column(clave, width=ancho, anchor="w")
        self.tabla.grid(row=1, column=0, sticky="nsew")
        barra_y = ttk.Scrollbar(self, orient="vertical", command=self.tabla.yview)
        barra_y.grid(row=1, column=1, sticky="ns")
        self.tabla.configure(yscrollcommand=barra_y.set)
        ttk.Label(self, text='Prediction from the orbital cycle; the mission may skip a capture.\n' + "\n".join(NOTAS),
                  foreground="#555", wraplength=900, justify="left").grid(row=2, column=0, sticky="w", pady=(8, 0))

    def buscar(self):
        try:
            punto = _primer_punto(self.app)
            dias = int(self.dias_var.get())
            if not 1 <= dias <= 60:
                raise ValueError('The days must be between 1 and 60.')
        except Exception as exc:
            messagebox.showerror('Next passes', str(exc))
            return
        self.boton.configure(state="disabled")
        self.tabla.delete(*self.tabla.get_children())
        self.app.log(f"Looking for the next passes over {punto['nombre']}...")

        def trabajo():
            try:
                previstas, avisos = proximas_tomas(punto["lat"], punto["lon"], dias)
                self.app.after(0, self._llenar, previstas, avisos)
            except Exception as exc:
                self.app.log(f"ERROR {exc}")
                self.app.after(0, self._llenar, [], [])

        threading.Thread(target=trabajo, daemon=True).start()

    def _llenar(self, previstas, avisos):
        self.boton.configure(state="normal")
        for p in previstas:
            nubes = "-" if p["nubes_pct"] is None else f"{p['nubes_pct']}%"
            self.tabla.insert("", "end", values=(f"{p['fecha_local']:%Y-%m-%d %H:%M}", p["satelite"], p["tipo"], p["resolucion"], nubes, p["confianza"]))
        for aviso in avisos:
            self.app.log("AVISO " + aviso)
        self.app.log(f"Expected passes: {len(previstas)}.")
