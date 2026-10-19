"""
vista_catalogos.py
Panel «LISTA DE PRECIOS» (catálogo del proveedor) de la pestaña de proveedores.

Qué muestra:
  - Nombre del proveedor, fecha de la lista vigente y aviso si la lista ya está vieja.
  - Botón grande para importar PDFs; lo peligroso (vaciar) queda escondido en «⋯ Más».
  - Filtros rápidos con contador: Todos / ▲ Subieron / ▼ Bajaron / Sin precio.
  - Si el proveedor tiene varios PDFs cargados, un filtro por lista (Hill's, Arena, etc.).
  - Buscador instantáneo (nombre, código o presentación).
  - Doble clic en un producto = su historial de precios.
  - Las columnas que no aportan nada (ANTES / CAMBIO sin cambios, IVA sin indicar, LISTA con un solo PDF)
    se ocultan solas y aparecen cuando hay datos.
"""
import os
import tkinter as tk
from tkinter import ttk
from datetime import datetime

from database import db
import catalogo
from lector_pdf import normalizar, PERFILES
from dialogo_importar import _m, _hacer_ordenable, _con_scroll, _boton

# anchos base de cada columna y hasta cuánto se pueden achicar si la ventana es angosta (en ese orden)
ANCHOS = {"Cod": 80, "Prod": 320, "Costo": 95, "Antes": 95, "Pub": 150, "Margen": 75, "IVA": 45, "Cambio": 95, "Lista": 130}
RECORTES = [("Lista", 90), ("Pub", 130), ("Cod", 65), ("Prod", 160)]   # PRODUCTO se achica al final

AZUL = "#2C3E50"
GRIS = "#7f8c8d"
NARANJA = "#b9770e"


def _cambio(actual, anterior):
    """Texto tipo '▲ +5.0%' comparando el precio actual contra el anterior."""
    if actual is None or anterior is None or anterior == 0 or abs(actual - anterior) < 0.005:
        return ""
    pct = (actual - anterior) / anterior * 100
    return f"{'▲' if pct > 0 else '▼'} {pct:+.1f}%"


def _fecha_corta(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y")
    except Exception:
        return iso or ""


class PanelCatalogo(tk.Frame):
    """
    Callbacks que recibe (los pone la pestaña principal):
      importar()          -> abre el selector de PDFs
      vaciar()            -> borra el catálogo del proveedor (pide confirmación y PIN)
      abrir()             -> abre el PDF vinculado
      vincular()          -> vincula un PDF al proveedor
      historial(tree)     -> muestra el historial del producto seleccionado en 'tree'
    """

    def __init__(self, parent, importar, vaciar, abrir, vincular, historial):
        super().__init__(parent, bg="white")
        self._cb = {"importar": importar, "vaciar": vaciar, "abrir": abrir, "vincular": vincular, "historial": historial}
        self._prov_id, self._prov_nombre = None, ""
        self._filas = []
        self._archivos = []
        self._iva_oculto = False
        self._after = None
        self._estilos()
        self._construir()
        self.cargar(None, "")

    # ============================================================ interfaz
    def _estilos(self):
        st = ttk.Style()
        st.configure("Cat.Treeview", rowheight=30, font=("Segoe UI", 10), background="white", fieldbackground="white", borderwidth=0)
        st.configure("Cat.Treeview.Heading", font=("Segoe UI", 9, "bold"), background=AZUL, foreground="white", relief="flat", padding=(6, 8))

    def _construir(self):
        # ---------- cabecera: titulo a la izquierda, acciones a la derecha
        cab = tk.Frame(self, bg="white"); cab.pack(fill="x", padx=14, pady=(14, 4))
        der = tk.Frame(cab, bg="white"); der.pack(side="right", anchor="n")      # primero: asi los botones nunca se tapan
        izq = tk.Frame(cab, bg="white"); izq.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.lbl_titulo = tk.Label(izq, text="", font=("Segoe UI", 16, "bold"), bg="white", fg=AZUL, anchor="w")
        self.lbl_titulo.pack(anchor="w")
        self.lbl_sub = tk.Label(izq, text="", font=("Segoe UI", 9), bg="white", fg=GRIS, anchor="w", justify="left", wraplength=500)
        self.lbl_sub.pack(anchor="w", fill="x")
        izq.bind("<Configure>", lambda e: self.lbl_sub.config(wraplength=max(e.width - 10, 200)))

        _boton(der, "📥  IMPORTAR PDFs", "#27ae60", self._cb["importar"], grande=True).pack(side="left", padx=(0, 10))
        _boton(der, "📄  Abrir PDF", "#e67e22", self._cb["abrir"], suave=True).pack(side="left", padx=3)
        _boton(der, "📜  Historial", "#2980b9", lambda: self._cb["historial"](self.tree), suave=True).pack(side="left", padx=3)
        mb = tk.Menubutton(der, text="⋯  Más ▾", bg="#eef2f3", fg=AZUL, activebackground="#dde4e6", activeforeground=AZUL,
                           relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=12, pady=6)
        menu = tk.Menu(mb, tearoff=0)
        menu.add_command(label="🔗  Vincular un PDF a este proveedor", command=self._cb["vincular"])
        menu.add_separator()
        menu.add_command(label="🧹  Vaciar catálogo de este proveedor…", command=self._cb["vaciar"], foreground="#c0392b")
        mb["menu"] = menu
        mb.pack(side="left", padx=3)

        # ---------- filtros rapidos + buscador
        fil = tk.Frame(self, bg="white"); fil.pack(fill="x", padx=14, pady=(8, 8))
        self.var_filtro = tk.StringVar(value="todos")
        self._chips = {}
        for clave, texto in (("todos", "Todos"), ("suben", "▲ Subieron"), ("bajan", "▼ Bajaron"), ("sinprecio", "Sin precio")):
            rb = tk.Radiobutton(fil, text=texto, value=clave, variable=self.var_filtro, indicatoron=0, command=self._pintar,
                                bg="#eef2f3", selectcolor="#cfe8fc", activebackground="#e1e8ea", relief="flat", offrelief="flat",
                                overrelief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=14, pady=6)
            rb.pack(side="left", padx=(0, 5))
            self._chips[clave] = (rb, texto)

        self.f_lista = tk.Frame(fil, bg="white")        # solo se muestra si hay varios PDFs cargados
        tk.Label(self.f_lista, text="Lista:", bg="white", font=("Segoe UI", 9, "bold"), fg=AZUL).pack(side="left", padx=(0, 4))
        self.cb_lista = ttk.Combobox(self.f_lista, state="readonly", width=34)
        self.cb_lista.pack(side="left")
        self.cb_lista.bind("<<ComboboxSelected>>", lambda e: self._pintar())

        bus = tk.Frame(fil, bg="#eef2f3", highlightthickness=1, highlightbackground="#d5d8dc"); bus.pack(side="right")
        tk.Label(bus, text="🔎", bg="#eef2f3").pack(side="left", padx=(8, 0))
        self.var_bus = tk.StringVar()
        tk.Entry(bus, textvariable=self.var_bus, relief="flat", bg="#eef2f3", font=("Segoe UI", 10), width=30).pack(side="left", padx=4, pady=5)
        tk.Button(bus, text="✕", relief="flat", bd=0, bg="#eef2f3", fg=GRIS, cursor="hand2",
                  command=lambda: self.var_bus.set("")).pack(side="left", padx=(0, 6))
        self.var_bus.trace_add("write", lambda *a: self._buscar_pronto())

        # ---------- contenido: tabla o mensaje vacio
        self.cont = tk.Frame(self, bg="white"); self.cont.pack(fill="both", expand=True, padx=14)

        self.f_tabla = tk.Frame(self.cont, bg="white")
        cols = ("Cod", "Prod", "Costo", "Antes", "Pub", "Margen", "IVA", "Cambio", "Lista")
        self.tree = ttk.Treeview(self.f_tabla, columns=cols, show="headings", selectmode="browse", style="Cat.Treeview")
        for c, t, w, a in zip(cols, ["CÓDIGO", "PRODUCTO", "COSTO", "ANTES", "P. PÚBLICO / LISTA", "MARGEN", "IVA", "CAMBIO", "LISTA"],
                              [80, 320, 95, 95, 150, 75, 45, 95, 130],
                              ["w", "w", "e", "e", "e", "e", "center", "center", "w"]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a, stretch=(c == "Prod"))
        _con_scroll(self.f_tabla, self.tree)
        _hacer_ordenable(self.tree)
        self.tree.tag_configure("par", background="#f6f8f9")
        self.tree.tag_configure("sube", foreground="#c0392b")
        self.tree.tag_configure("baja", foreground="#1e8449")
        self.tree.tag_configure("sinprecio", foreground="#95a5a6")
        self.tree.bind("<Double-1>", self._doble_clic)
        self.tree.bind("<Configure>", lambda e: self._ajustar_columnas())

        self.f_vacio = tk.Frame(self.cont, bg="white")
        self.lbl_v_icono = tk.Label(self.f_vacio, text="", font=("Segoe UI Emoji", 40), bg="white")
        self.lbl_v_txt = tk.Label(self.f_vacio, text="", font=("Segoe UI", 12), bg="white", fg=GRIS, justify="center")
        self.btn_v = _boton(self.f_vacio, "📥  IMPORTAR PDFs DE PRECIOS", "#27ae60", self._cb["importar"], grande=True)

        pie = tk.Frame(self, bg="white"); pie.pack(fill="x", padx=14, pady=(4, 8))
        self.lbl_pie = tk.Label(pie, text="", font=("Segoe UI", 9), bg="white", fg="#7f8c8d", anchor="w")
        self.lbl_pie.pack(side="left")
        tk.Label(pie, text="Doble clic en un producto: historial de precios   ·   Clic en un encabezado: ordenar",
                 font=("Segoe UI", 9), bg="white", fg="#b2babb", anchor="e").pack(side="right")

    # ============================================================ datos
    def cargar(self, prov_id, prov_nombre):
        """Lee de la base de datos el catálogo del proveedor y lo muestra. Se llama al elegir proveedor o al importar."""
        cambio_prov = prov_id != self._prov_id
        self._prov_id, self._prov_nombre = prov_id, prov_nombre or ""
        if cambio_prov:
            self.var_filtro.set("todos")
            self.var_bus.set("")
        self._filas = []
        if prov_id:
            conn = db.conectar()
            try:
                filas = catalogo.catalogo_proveedor(conn, prov_id)
                origen = {r[0]: (r[1], r[2]) for r in conn.execute(
                    "SELECT id, COALESCE(pdf_origen, ''), COALESCE(perfil, '') FROM precios_proveedor "
                    "WHERE proveedor_id=? AND activo=1", (prov_id,)).fetchall()}
            finally:
                conn.close()
            for r in filas:
                (pid, _prov, cod, nom, pres, cat, costo, pub, costo_ant, _pub_ant, iva, vig, act, _gr) = r
                arch, perfil = origen.get(pid, ("", ""))
                marca = PERFILES.get(perfil, {}).get("nombre") or os.path.splitext(arch)[0]
                self._filas.append({
                    "id": pid, "cod": cod or "", "nom": nom, "pres": pres or "", "costo": costo, "pub": pub,
                    "ant": costo_ant, "iva": iva or "?", "vig": vig or "", "act": act or "",
                    "archivo": arch, "marca": marca, "cambio": _cambio(costo, costo_ant),
                    "txt": normalizar(f"{cod or ''} {nom} {pres or ''} {cat or ''}"),
                })
        self._actualizar_cabecera(cambio_prov)
        self._pintar()

    def _actualizar_cabecera(self, reiniciar_lista=True):
        f = self._filas
        # titulo y subtitulo
        if not self._prov_id:
            self.lbl_titulo.config(text="Lista de precios")
            self.lbl_sub.config(text="Elige un proveedor en la lista de la izquierda.", fg=GRIS)
        else:
            self.lbl_titulo.config(text=self._prov_nombre)
            if not f:
                self.lbl_sub.config(text="Todavía no hay precios cargados.", fg=GRIS)
            else:
                vigs = [x["vig"] for x in f if x["vig"]]
                acts = [x["act"] for x in f if x["act"]]
                vig = max(vigs) if vigs else ""
                partes, vieja = [], False
                if vig:
                    partes.append(f"Lista vigente desde {_fecha_corta(vig)}")
                    try:
                        vieja = (datetime.now() - datetime.strptime(vig, "%Y-%m-%d")).days > 180
                    except ValueError:
                        pass
                if acts:
                    partes.append(f"Última importación: {_fecha_corta(max(acts))}")
                if vieja:
                    partes.append("⏳ tiene más de 6 meses: conviene pedir una lista nueva")
                self.lbl_sub.config(text="  ·  ".join(partes), fg=NARANJA if vieja else GRIS)

        # contadores de los filtros
        cuentas = {"todos": len(f),
                   "suben": sum(1 for x in f if x["cambio"].startswith("▲")),
                   "bajan": sum(1 for x in f if x["cambio"].startswith("▼")),
                   "sinprecio": sum(1 for x in f if x["costo"] is None and x["pub"] is None)}
        for clave, (rb, texto) in self._chips.items():
            rb.config(text=f"{texto}  ({cuentas[clave]})")

        # filtro por lista (solo si hay varios PDFs)
        actual = self._archivo_elegido()            # se lee antes de recalcular la lista de archivos
        self._archivos = sorted({x["archivo"] for x in f if x["archivo"]})
        nombres = ["Todas las listas"] + [os.path.splitext(a)[0] for a in self._archivos]
        self.cb_lista.config(values=nombres)
        if reiniciar_lista or actual not in self._archivos:
            self.cb_lista.current(0)
        else:
            self.cb_lista.current(self._archivos.index(actual) + 1)
        if len(self._archivos) > 1:
            self.f_lista.pack(side="left", padx=(14, 0))
        else:
            self.f_lista.pack_forget()

        # columnas que no aportan nada se ocultan solas
        ocultas = set()
        if len(self._archivos) <= 1:
            ocultas.add("Lista")
        if not any(x["cambio"] for x in f):
            ocultas |= {"Antes", "Cambio"}
        self._iva_oculto = bool(f) and all(x["iva"] == "?" for x in f)
        if self._iva_oculto:
            ocultas.add("IVA")
        self.tree["displaycolumns"] = [c for c in self.tree["columns"] if c not in ocultas]

    def _archivo_elegido(self):
        idx = self.cb_lista.current()
        if idx is None or idx <= 0 or idx > len(self._archivos):
            return None
        return self._archivos[idx - 1]

    # ============================================================ pintar
    def _buscar_pronto(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(200, self._pintar)      # espera a que dejes de escribir

    def _vacio(self, icono, texto, boton=False):
        self.f_tabla.pack_forget()
        for w in (self.lbl_v_icono, self.lbl_v_txt, self.btn_v):
            w.pack_forget()
        self.lbl_v_icono.config(text=icono); self.lbl_v_icono.pack(pady=(60, 6))
        self.lbl_v_txt.config(text=texto); self.lbl_v_txt.pack()
        if boton:
            self.btn_v.pack(pady=16)
        self.f_vacio.pack(fill="both", expand=True)

    def _pintar(self):
        if self._after:
            try:
                self.after_cancel(self._after)
            except ValueError:
                pass
            self._after = None
        self.tree.delete(*self.tree.get_children())

        if not self._prov_id:
            self.lbl_pie.config(text="")
            return self._vacio("👈", "Elige un proveedor de la lista de la izquierda\npara ver sus precios.")
        if not self._filas:
            self.lbl_pie.config(text="")
            return self._vacio("📄", f"{self._prov_nombre} todavía no tiene precios cargados.\n"
                                     "Importa su lista en PDF y aparecerá aquí.", boton=True)

        filtro = self.var_filtro.get()
        tokens = normalizar(self.var_bus.get()).split()
        archivo = self._archivo_elegido()
        visibles = []
        for f in self._filas:
            if filtro == "suben" and not f["cambio"].startswith("▲"):
                continue
            if filtro == "bajan" and not f["cambio"].startswith("▼"):
                continue
            if filtro == "sinprecio" and not (f["costo"] is None and f["pub"] is None):
                continue
            if archivo and f["archivo"] != archivo:
                continue
            if tokens and not all(t in f["txt"] for t in tokens):
                continue
            visibles.append(f)

        pie = f"Mostrando {len(visibles)} de {len(self._filas)} productos"
        if self._iva_oculto:
            pie += "   ·   ℹ Las listas no indican si el precio incluye IVA"
        self.lbl_pie.config(text=pie)
        if not visibles:
            return self._vacio("🔍", "No hay productos con ese filtro o búsqueda.")

        self.f_vacio.pack_forget()
        self.f_tabla.pack(fill="both", expand=True)
        self._ajustar_columnas()
        for n, f in enumerate(visibles):
            costo, pub = f["costo"], f["pub"]
            margen = f"{(pub - costo) / costo * 100:.0f}%" if costo and pub else ""
            tags = []
            if costo is None and pub is None:
                tags.append("sinprecio")
            elif f["cambio"].startswith("▲"):
                tags.append("sube")
            elif f["cambio"].startswith("▼"):
                tags.append("baja")
            if n % 2:
                tags.append("par")
            nombre = f["nom"] + (f" · {f['pres']}" if f["pres"] else "")
            self.tree.insert("", "end", iid=str(f["id"]), tags=tuple(tags), values=(
                f["cod"], nombre, _m(costo), _m(f["ant"]) if f["cambio"] else "", _m(pub), margen, f["iva"],
                f["cambio"], f["marca"]))

    def _ajustar_columnas(self):
        """Reparte el ancho disponible entre las columnas visibles para que ninguna quede fuera de la pantalla."""
        cols = list(self.tree["displaycolumns"])
        if cols == ["#all"]:
            cols = list(self.tree["columns"])
        total = self.tree.winfo_width()
        if not cols or total < 200:
            return
        ancho = {c: ANCHOS[c] for c in cols}
        sobra = total - 4 - sum(ancho.values())
        if sobra >= 0:
            ancho["Prod"] = ancho.get("Prod", 0) + sobra
        else:
            falta = -sobra
            for c, minimo in RECORTES:
                if c in ancho and falta > 0:
                    r = min(falta, ancho[c] - minimo)
                    if r > 0:
                        ancho[c] -= r
                        falta -= r
        for c, w in ancho.items():
            if self.tree.column(c, "width") != w:
                self.tree.column(c, width=w)

    def _doble_clic(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell" and self.tree.identify_row(event.y):
            self._cb["historial"](self.tree)