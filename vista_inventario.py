"""
vista_inventario.py
Panel «INVENTARIO ASOCIADO» de la pestaña de proveedores.

Muestra los productos de TU inventario cuyo «laboratorio» es este proveedor, con lo que importa para decidir:
cuánto hay, cuánto falta, cuánto dinero tienes en estante, tu margen y si ya están vinculados al catálogo de precios.

  - El nombre del proveedor se compara con el laboratorio sin importar mayúsculas, acentos ni espacios.
  - Filtros con contador: Todos / Agotados / Bajo el mínimo / Sin vincular al catálogo.
  - Si el proveedor no tiene productos, te dice qué laboratorios SÍ hay en tu inventario.
"""
import tkinter as tk
from tkinter import ttk
from collections import Counter

from database import db
from lector_pdf import normalizar
from dialogo_importar import _m, _hacer_ordenable, _con_scroll

AZUL = "#2C3E50"
GRIS = "#7f8c8d"

# anchos base de cada columna y hasta cuánto se pueden achicar si la ventana es angosta (en ese orden)
ANCHOS = {"Estado": 115, "Cod": 125, "Prod": 330, "Stock": 65, "Min": 55, "Costo": 95, "Pub": 105, "Margen": 80, "Col": 105, "Vinc": 125}
RECORTES = [("Cod", 100), ("Vinc", 95), ("Estado", 95), ("Col", 85), ("Prod", 170)]

ESTADOS = {"AGOTADO": "🔴 Agotado", "BAJO": "🟠 Bajo mínimo", "SIN STOCK": "⚫ Sin stock", "OK": "🟢 OK"}


def _mismo_lab(lab, prov):
    a, b = normalizar(lab), normalizar(prov)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


def _num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


class PanelInventario(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg="white")
        self._prov_id, self._prov_nombre = None, ""
        self._filas = []
        self._otros = []
        self._mayoreo = False
        self._after = None
        self._estilos()
        self._construir()
        self.cargar(None, "")

    # ============================================================ interfaz
    def _estilos(self):
        st = ttk.Style()
        st.configure("Inv.Treeview", rowheight=30, font=("Segoe UI", 10), background="white", fieldbackground="white", borderwidth=0)
        st.configure("Inv.Treeview.Heading", font=("Segoe UI", 9, "bold"), background=AZUL, foreground="white", relief="flat", padding=(6, 8))

    def _construir(self):
        pie = tk.Frame(self, bg="white"); pie.pack(side="bottom", fill="x", padx=14, pady=(4, 8))
        self.lbl_pie = tk.Label(pie, text="", font=("Segoe UI", 9, "bold"), bg="white", fg=AZUL, anchor="w")
        self.lbl_pie.pack(side="left")
        tk.Label(pie, text="Clic en un encabezado: ordenar", font=("Segoe UI", 9), bg="white", fg="#b2babb").pack(side="right")

        cab = tk.Frame(self, bg="white"); cab.pack(fill="x", padx=14, pady=(14, 4))
        self.lbl_titulo = tk.Label(cab, text="", font=("Segoe UI", 16, "bold"), bg="white", fg=AZUL, anchor="w")
        self.lbl_titulo.pack(anchor="w")
        self.lbl_sub = tk.Label(cab, text="", font=("Segoe UI", 9), bg="white", fg=GRIS, anchor="w")
        self.lbl_sub.pack(anchor="w")

        fil = tk.Frame(self, bg="white"); fil.pack(fill="x", padx=14, pady=(8, 8))
        self.var_filtro = tk.StringVar(value="todos")
        self._chips = {}
        for clave, texto in (("todos", "Todos"), ("agotados", "🔴 Agotados"), ("bajo", "🟠 Bajo el mínimo"), ("sinvinc", "🔗 Sin vincular")):
            rb = tk.Radiobutton(fil, text=texto, value=clave, variable=self.var_filtro, indicatoron=0, command=self._pintar,
                                bg="#eef2f3", selectcolor="#cfe8fc", activebackground="#e1e8ea", relief="flat", offrelief="flat",
                                overrelief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=14, pady=6)
            rb.pack(side="left", padx=(0, 5))
            self._chips[clave] = (rb, texto)
        bus = tk.Frame(fil, bg="#eef2f3", highlightthickness=1, highlightbackground="#d5d8dc"); bus.pack(side="right")
        tk.Label(bus, text="🔎", bg="#eef2f3").pack(side="left", padx=(8, 0))
        self.var_bus = tk.StringVar()
        tk.Entry(bus, textvariable=self.var_bus, relief="flat", bg="#eef2f3", font=("Segoe UI", 10), width=26).pack(side="left", padx=4, pady=5)
        tk.Button(bus, text="✕", relief="flat", bd=0, bg="#eef2f3", fg=GRIS, cursor="hand2",
                  command=lambda: self.var_bus.set("")).pack(side="left", padx=(0, 6))
        self.var_bus.trace_add("write", lambda *a: self._buscar_pronto())

        self.cont = tk.Frame(self, bg="white"); self.cont.pack(fill="both", expand=True, padx=14)
        self.f_tabla = tk.Frame(self.cont, bg="white")
        cols = ("Estado", "Cod", "Prod", "Stock", "Min", "Costo", "Pub", "Margen", "Col", "Vinc")
        self.tree = ttk.Treeview(self.f_tabla, columns=cols, show="headings", selectmode="browse", style="Inv.Treeview")
        for c, t, a in zip(cols, ["ESTADO", "CÓDIGO", "PRODUCTO", "STOCK", "MÍN", "MI COSTO", "P. PÚBLICO", "MARGEN", "P. COLEGA", "CATÁLOGO"],
                           ["w", "w", "w", "center", "center", "e", "e", "e", "e", "center"]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=ANCHOS[c], anchor=a, stretch=(c == "Prod"))
        _con_scroll(self.f_tabla, self.tree)
        _hacer_ordenable(self.tree)
        self.tree.tag_configure("par", background="#f6f8f9")
        self.tree.tag_configure("AGOTADO", foreground="#a93226")
        self.tree.tag_configure("BAJO", foreground="#b9770e")
        self.tree.tag_configure("SIN STOCK", foreground="#95a5a6")
        self.tree.bind("<Configure>", lambda e: self._ajustar_columnas())

        self.f_vacio = tk.Frame(self.cont, bg="white")
        self.lbl_v_icono = tk.Label(self.f_vacio, text="", font=("Segoe UI Emoji", 40), bg="white")
        self.lbl_v_icono.pack(pady=(50, 6))
        self.lbl_v_txt = tk.Label(self.f_vacio, text="", font=("Segoe UI", 12), bg="white", fg=GRIS, justify="center", wraplength=800)
        self.lbl_v_txt.pack()
        self.lbl_v_extra = tk.Label(self.f_vacio, text="", font=("Segoe UI", 10), bg="white", fg="#7d6608", justify="center", wraplength=800)

    # ============================================================ datos
    def cargar(self, prov_id, prov_nombre):
        """Lee el inventario y se queda con los productos de este proveedor. Se llama al elegir proveedor."""
        cambio = prov_id != self._prov_id
        self._prov_id, self._prov_nombre = prov_id, prov_nombre or ""
        if cambio:
            self.var_filtro.set("todos")
            self.var_bus.set("")
        self._filas, self._otros = [], []
        if prov_id:
            conn = db.conectar()
            try:
                productos = conn.execute("SELECT codigo, nombre, laboratorio, costo_referencia, precio_publico, precio_mayoreo, stock_minimo "
                                         "FROM productos WHERE codigo NOT LIKE 'SERV_%'").fetchall()
                try:
                    stock = {str(c): _num(s) for c, s in conn.execute("SELECT codigo_producto, SUM(cantidad) FROM lotes GROUP BY codigo_producto")}
                except Exception:
                    stock = {}
                try:
                    vinc = {str(r[0]) for r in conn.execute("SELECT DISTINCT codigo_producto FROM vinculo_inventario")}
                except Exception:
                    vinc = set()
                provs = [r[0] for r in conn.execute("SELECT nombre FROM proveedores")]
            finally:
                conn.close()
            otros = Counter()
            for cod, nom, lab, costo, pub, may, smin in productos:
                if _mismo_lab(lab, self._prov_nombre):
                    st = stock.get(str(cod), 0.0)
                    try:
                        mn = int(float(smin))
                    except (TypeError, ValueError):
                        mn = 1
                    if st <= 0:
                        estado = "AGOTADO" if mn > 0 else "SIN STOCK"
                    else:
                        estado = "BAJO" if st <= mn else "OK"
                    self._filas.append({"cod": str(cod), "nom": nom or "", "stock": st, "min": mn, "costo": _num(costo), "pub": _num(pub),
                                        "may": _num(may), "vinc": str(cod) in vinc, "estado": estado,
                                        "txt": normalizar(f"{cod} {nom}")})
                elif (lab or "").strip() and not any(_mismo_lab(lab, p) for p in provs):
                    otros[lab.strip()] += 1
            self._otros = otros.most_common(8)
        self._actualizar_cabecera()
        self._pintar()

    def recargar(self):
        """Vuelve a leer lo mismo (para ver el stock al día al abrir la pestaña)."""
        self.cargar(self._prov_id, self._prov_nombre)

    def _actualizar_cabecera(self):
        f = self._filas
        if not self._prov_id:
            self.lbl_titulo.config(text="Inventario del proveedor")
            self.lbl_sub.config(text="Elige un proveedor en la lista de la izquierda.")
        else:
            self.lbl_titulo.config(text=self._prov_nombre)
            if f:
                valor = sum(max(x["stock"], 0) * x["costo"] for x in f)
                self.lbl_sub.config(text=f"{len(f)} productos en tu inventario   ·   Dinero en estante a tu costo: ${valor:,.2f}")
            else:
                self.lbl_sub.config(text="No hay productos de este proveedor en tu inventario.")
        cuentas = {"todos": len(f),
                   "agotados": sum(1 for x in f if x["estado"] in ("AGOTADO", "SIN STOCK")),
                   "bajo": sum(1 for x in f if x["estado"] == "BAJO"),
                   "sinvinc": sum(1 for x in f if not x["vinc"])}
        for clave, (rb, texto) in self._chips.items():
            rb.config(text=f"{texto}  ({cuentas[clave]})")
        self._mayoreo = any(x["may"] > 0 for x in f)
        self.tree["displaycolumns"] = [c for c in self.tree["columns"] if c != "Col" or self._mayoreo]

    # ============================================================ pintar
    def _buscar_pronto(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(200, self._pintar)

    def _vacio(self, icono, texto, extra=""):
        self.f_tabla.pack_forget()
        self.lbl_v_icono.config(text=icono)
        self.lbl_v_txt.config(text=texto)
        self.lbl_v_extra.pack_forget()
        if extra:
            self.lbl_v_extra.config(text=extra)
            self.lbl_v_extra.pack(pady=(14, 0))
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
            return self._vacio("👈", "Elige un proveedor de la lista de la izquierda\npara ver sus productos en tu inventario.")
        if not self._filas:
            self.lbl_pie.config(text="")
            extra = ""
            if self._otros:
                extra = ("Laboratorios que SÍ tienes en tu inventario y todavía no son proveedor:\n" +
                         ",  ".join(f"{lab} ({n})" for lab, n in self._otros) +
                         "\n\nSi alguno es este proveedor, agrégalo con ese mismo nombre.")
            return self._vacio("📦", f"Ningún producto de tu inventario tiene el laboratorio «{self._prov_nombre}».\n"
                                     "El nombre del proveedor debe coincidir con el campo Laboratorio del producto "
                                     "(no importan mayúsculas ni espacios).", extra)

        filtro = self.var_filtro.get()
        tokens = normalizar(self.var_bus.get()).split()
        vis = []
        for x in self._filas:
            if filtro == "agotados" and x["estado"] not in ("AGOTADO", "SIN STOCK"):
                continue
            if filtro == "bajo" and x["estado"] != "BAJO":
                continue
            if filtro == "sinvinc" and x["vinc"]:
                continue
            if tokens and not all(t in x["txt"] for t in tokens):
                continue
            vis.append(x)
        self.lbl_pie.config(text=f"Mostrando {len(vis)} de {len(self._filas)} productos")
        if not vis:
            return self._vacio("🔍", "No hay productos con ese filtro o búsqueda.")

        self.f_vacio.pack_forget()
        self.f_tabla.pack(fill="both", expand=True)
        self._ajustar_columnas()
        for n, x in enumerate(vis):
            margen = f"{(x['pub'] - x['costo']) / x['costo'] * 100:.0f}%" if x["costo"] > 0 and x["pub"] > 0 else ""
            tags = [x["estado"]] if x["estado"] in ("AGOTADO", "BAJO", "SIN STOCK") else []
            if n % 2:
                tags.append("par")
            self.tree.insert("", "end", iid=x["cod"], tags=tuple(tags), values=(
                ESTADOS[x["estado"]], x["cod"], x["nom"], f"{x['stock']:g}", x["min"],
                _m(x["costo"]) if x["costo"] else "—", _m(x["pub"]) if x["pub"] else "—", margen,
                _m(x["may"]) if x["may"] else "—", "✔ vinculado" if x["vinc"] else "—"))

    def _ajustar_columnas(self):
        cols = list(self.tree["displaycolumns"])
        if cols == ["#all"]:
            cols = list(self.tree["columns"])
        total = self.tree.winfo_width()
        if not cols or total < 200:
            return
        ancho = {c: ANCHOS[c] for c in cols}
        sobra = total - 4 - sum(ancho.values())
        if sobra >= 0:
            ancho["Prod"] += sobra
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