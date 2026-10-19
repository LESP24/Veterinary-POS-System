"""
vista_comparador.py
Panel «COMPARADOR / BUSCADOR» de la pestaña de proveedores.

Para qué sirve: ver en UNA tabla quién vende cada producto en TODAS las listas de precios cargadas, y cuál es el más barato.

  - Compara SOLO: los productos con el mismo nombre en proveedores distintos se agrupan automáticamente
    (sin importar mayúsculas, acentos ni cómo escriban «100ml» / «100 ML»). Al abrir la pestaña ya los ves,
    ordenados por la mayor diferencia de precio.
  - También puedes buscar uno en particular (nombre, código o ingrediente activo).
  - Si dos productos NO son el mismo, selecciónalos y usa «Separar»: ya no se vuelven a agrupar solos.
  - Si dos SÍ son el mismo pero se llaman distinto, usa «Unir como mismo producto».
  - El más barato del grupo sale en verde; los demás muestran cuánto más cuestan (en % y en pesos).
  - ⏳ marca las listas con más de 6 meses; (*) avisa si los precios no tienen el mismo trato de IVA.
  - «Buscar similares» propone, para un producto, los que parecen ser el mismo en otros proveedores.
"""
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

from database import db
import catalogo
from dialogo_importar import _m, _hacer_ordenable, _con_scroll, _boton

AZUL = "#2C3E50"
GRIS = "#7f8c8d"
NARANJA = "#b9770e"

EJEMPLOS = ["enrofloxacina", "meloxicam", "amoxicilina", "ivermectina", "cefalexina"]

# anchos base de cada columna y hasta cuánto se pueden achicar si la ventana es angosta (en ese orden)
ANCHOS = {"Grupo": 70, "Prod": 380, "Prov": 130, "Costo": 95, "Pub": 150, "Dif": 170, "IVA": 50, "Vig": 105}
RECORTES = [("Prov", 100), ("Dif", 120), ("Pub", 120), ("Vig", 90), ("Prod", 160)]


class PanelComparador(tk.Frame):
    """historial(tree) -> muestra el historial de precios del producto seleccionado en 'tree'."""

    def __init__(self, parent, historial):
        super().__init__(parent, bg="white")
        self._historial = historial
        self._after = None
        self._estilos()
        self._construir()
        self.refrescar()

    # ============================================================ interfaz
    def _estilos(self):
        st = ttk.Style()
        st.configure("Comp2.Treeview", rowheight=30, font=("Segoe UI", 10), background="white", fieldbackground="white", borderwidth=0)
        st.configure("Comp2.Treeview.Heading", font=("Segoe UI", 9, "bold"), background=AZUL, foreground="white", relief="flat", padding=(6, 8))

    def _construir(self):
        # ---------- pie (primero, abajo, para que nunca quede tapado)
        pie = tk.Frame(self, bg="white"); pie.pack(side="bottom", fill="x", padx=14, pady=(4, 8))
        self.lbl_pie = tk.Label(pie, text="", font=("Segoe UI", 9), bg="white", fg=GRIS, anchor="w", justify="left", wraplength=900)
        self.lbl_pie.pack(side="left", fill="x", expand=True)
        pie.bind("<Configure>", lambda e: self.lbl_pie.config(wraplength=max(e.width - 40, 300)))

        # ---------- cabecera
        cab = tk.Frame(self, bg="white"); cab.pack(fill="x", padx=14, pady=(14, 4))
        tk.Label(cab, text="Comparar precios", font=("Segoe UI", 16, "bold"), bg="white", fg=AZUL, anchor="w").pack(anchor="w")
        tk.Label(cab, text="Los productos con el mismo nombre en distintos proveedores se comparan solos. También puedes buscar uno en particular.",
                 font=("Segoe UI", 9), bg="white", fg=GRIS, anchor="w").pack(anchor="w")

        # ---------- buscador grande
        f_bus = tk.Frame(self, bg="white"); f_bus.pack(fill="x", padx=14, pady=(10, 6))
        caja = tk.Frame(f_bus, bg="#eef2f3", highlightthickness=1, highlightbackground="#d5d8dc"); caja.pack(side="left")
        tk.Label(caja, text="🔎", bg="#eef2f3", font=("Segoe UI", 12)).pack(side="left", padx=(10, 0))
        self.var_bus = tk.StringVar()
        self.entry = tk.Entry(caja, textvariable=self.var_bus, relief="flat", bg="#eef2f3", font=("Segoe UI", 12), width=46)
        self.entry.pack(side="left", padx=6, pady=8)
        tk.Button(caja, text="✕", relief="flat", bd=0, bg="#eef2f3", fg=GRIS, cursor="hand2",
                  command=lambda: self.var_bus.set("")).pack(side="left", padx=(0, 8))
        self.var_bus.trace_add("write", lambda *a: self._buscar_pronto())
        self.var_solo = tk.BooleanVar(value=True)
        tk.Checkbutton(f_bus, text="Al buscar, mostrar solo los que se comparan entre proveedores", variable=self.var_solo, bg="white",
                       activebackground="white", command=self.refrescar).pack(side="left", padx=(16, 0))

        # ---------- acciones sobre lo seleccionado
        acc = tk.Frame(self, bg="white"); acc.pack(fill="x", padx=14, pady=(2, 6))
        tk.Label(acc, text="Con lo seleccionado:", bg="white", fg=GRIS, font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        _boton(acc, "🔗  Unir como mismo producto", "#2980b9", self.unir_seleccionados, suave=True).pack(side="left", padx=(0, 6))
        _boton(acc, "✂  Separar", "#7f8c8d", self.separar_seleccionados, suave=True).pack(side="left", padx=(0, 6))
        _boton(acc, "🔍  Buscar similares", "#8e44ad", self.buscar_similares, suave=True).pack(side="left", padx=(0, 6))
        _boton(acc, "📜  Historial", "#2C3E50", lambda: self._historial(self.tree), suave=True).pack(side="left")
        self.lbl_info = tk.Label(self, text="", font=("Segoe UI", 9), bg="white", fg=GRIS, anchor="w", justify="left", wraplength=900)
        self.lbl_info.pack(fill="x", padx=14)
        self.lbl_info.bind("<Configure>", lambda e: self.lbl_info.config(wraplength=max(e.width - 10, 300)))

        # ---------- contenido: tabla o mensaje
        self.cont = tk.Frame(self, bg="white"); self.cont.pack(fill="both", expand=True, padx=14, pady=(4, 0))
        self.f_tabla = tk.Frame(self.cont, bg="white")
        cols = ("Grupo", "Prod", "Prov", "Costo", "Pub", "Dif", "IVA", "Vig")
        self.tree = ttk.Treeview(self.f_tabla, columns=cols, show="headings", selectmode="extended", style="Comp2.Treeview")
        for c, t, a in zip(cols, ["GRUPO", "PRODUCTO", "PROVEEDOR", "COSTO", "P. PÚBLICO / LISTA", "VS. MÁS BARATO", "IVA", "VIGENCIA"],
                           ["center", "w", "w", "e", "e", "center", "center", "center"]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=ANCHOS[c], anchor=a, stretch=(c == "Prod"))
        _con_scroll(self.f_tabla, self.tree)
        _hacer_ordenable(self.tree)
        self.tree.tag_configure("g1", background="#f4f6f7")
        self.tree.tag_configure("barato", background="#d5f5e3")
        self.tree.tag_configure("viejo", foreground="#95a5a6")
        self.tree.bind("<Configure>", lambda e: self._ajustar_columnas())

        self.f_vacio = tk.Frame(self.cont, bg="white")
        self.lbl_v_icono = tk.Label(self.f_vacio, text="", font=("Segoe UI Emoji", 40), bg="white")
        self.lbl_v_icono.pack(pady=(40, 6))
        self.lbl_v_txt = tk.Label(self.f_vacio, text="", font=("Segoe UI", 12), bg="white", fg=GRIS, justify="center")
        self.lbl_v_txt.pack()
        self.f_ejemplos = tk.Frame(self.f_vacio, bg="white")
        tk.Label(self.f_ejemplos, text="Prueba con:", bg="white", fg=GRIS, font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        for e in EJEMPLOS:
            _boton(self.f_ejemplos, e, "#2980b9", lambda x=e: self.var_bus.set(x), suave=True).pack(side="left", padx=3)

    # ============================================================ búsqueda
    def _buscar_pronto(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(250, self.refrescar)

    def _vacio(self, icono, texto, ejemplos=False):
        self.f_tabla.pack_forget()
        self.lbl_v_icono.config(text=icono)
        self.lbl_v_txt.config(text=texto)
        self.f_ejemplos.pack_forget()
        if ejemplos:
            self.f_ejemplos.pack(pady=16)
        self.f_vacio.pack(fill="both", expand=True)

    def refrescar(self):
        """Vuelve a comparar. Se llama al abrir la pestaña, al escribir y después de importar o vaciar listas."""
        if self._after:
            try:
                self.after_cancel(self._after)
            except ValueError:
                pass
            self._after = None
        self.tree.delete(*self.tree.get_children())
        self.lbl_info.config(text="")
        texto = self.var_bus.get().strip()
        buscando = len(texto) >= 2
        solo = self.var_solo.get() or not buscando          # sin búsqueda solo se listan los que se comparan
        conn = db.conectar()
        try:
            grupos = catalogo.grupos_auto(conn, texto if buscando else "", solo_comparables=solo)
        finally:
            conn.close()

        if not grupos:
            self.lbl_pie.config(text="", fg=GRIS)
            if buscando:
                return self._vacio("🤷", f"No encontré «{texto}» entre los productos que se comparan.\n"
                                         "Prueba con otra palabra, o quita la casilla «solo los que se comparan» para ver todo.", ejemplos=True)
            return self._vacio("📭", "Todavía no hay productos con el mismo nombre en dos o más proveedores.\n"
                                     "Cuando cargues las listas de otros proveedores, aparecerán aquí solos, con el más barato marcado.\n"
                                     "Mientras tanto puedes buscar un producto en particular.", ejemplos=True)

        def brecha(g):
            precios = [r[6] for r in g[1] if r[6] is not None]
            return (max(precios) - min(precios)) / min(precios) if len(precios) > 1 and min(precios) > 0 else 0.0

        if buscando:                                          # comparables primero, luego por nombre
            grupos.sort(key=lambda g: (len({r[1] for r in g[1]}) < 2, g[1][0][3].lower()))
        else:                                                 # la mayor diferencia de precio arriba
            grupos.sort(key=lambda g: (-brecha(g), g[1][0][3].lower()))

        self.f_vacio.pack_forget()
        self.f_tabla.pack(fill="both", expand=True)
        self._ajustar_columnas()

        hoy = datetime.now()
        hay_mezcla_iva, comparables, total = False, 0, 0
        for n, (tipo, g) in enumerate(grupos):
            precios = [r[6] for r in g if r[6] is not None]
            minimo = min(precios) if len(g) > 1 and precios else None
            if len({r[1] for r in g}) > 1:
                comparables += 1
            mezcla = len({r[10] or "?" for r in g}) > 1 if len(g) > 1 else False
            hay_mezcla_iva = hay_mezcla_iva or mezcla
            for r in g:
                pid, _p, _cod, nom, pres, _cat, costo, pub, _ca, _pa, iva, vig, _act, gid, prov = r
                total += 1
                tags, dif = [], ""
                if minimo is not None and costo is not None:
                    if abs(costo - minimo) < 0.005:
                        tags.append("barato"); dif = "✔ más barato"
                    elif minimo > 0:
                        dif = f"+{(costo - minimo) / minimo * 100:.0f}%  (+{_m(costo - minimo)})"
                    if mezcla:
                        dif += " *"
                if "barato" not in tags and n % 2:
                    tags.append("g1")
                vig_txt = vig or "s/f"
                try:
                    if vig and (hoy - datetime.strptime(vig, "%Y-%m-%d")).days > 180:
                        tags.append("viejo"); vig_txt = "⏳ " + vig
                except ValueError:
                    pass
                nombre = nom + (f" · {pres}" if pres else "")
                etiqueta = f"#{gid}" if tipo == "manual" and gid else ("auto" if tipo == "auto" else "")
                self.tree.insert("", "end", iid=str(pid), tags=tuple(tags),
                                 values=(etiqueta, nombre, prov, _m(costo), _m(pub), dif, iva or "?", vig_txt))

        if buscando:
            info = f"{total} resultados."
        else:
            info = f"{comparables} productos se venden en 2 o más proveedores. Los de mayor diferencia de precio van primero."
        info += "  Verde = el más barato.  «auto» = agrupado solo por tener el mismo nombre."
        if hay_mezcla_iva:
            info += "  (*) Esos precios no tienen el mismo trato de IVA: compáralos con cuidado."
        info += "  ⏳ = lista con más de 6 meses."
        self.lbl_info.config(text=info)
        if comparables:
            self.lbl_pie.config(text="¿Dos productos agrupados NO son el mismo? Selecciónalos y usa «Separar»: ya no se vuelven a agrupar solos. "
                                     "¿Son el mismo pero se llaman distinto? Usa «Unir como mismo producto».", fg=GRIS)
        else:
            self.lbl_pie.config(text="Ningún resultado se compara todavía con otro proveedor. Carga las listas de los demás proveedores, "
                                     "o selecciona un producto y usa «Buscar similares».", fg=NARANJA)

    def _ajustar_columnas(self):
        """Reparte el ancho disponible para que ninguna columna quede fuera de la pantalla."""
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

    # ============================================================ acciones
    def _ids(self):
        return [int(i) for i in self.tree.selection()]

    def unir_seleccionados(self):
        ids = self._ids()
        if len(ids) < 2:
            return messagebox.showinfo("Unir", "Selecciona 2 o más renglones (Ctrl + clic) que sean el MISMO producto de distintos proveedores.")
        conn = db.conectar(); catalogo.unir(conn, ids); conn.close()
        self.refrescar()

    def separar_seleccionados(self):
        ids = self._ids()
        if not ids:
            return messagebox.showinfo("Separar", "Selecciona los renglones que NO son el mismo producto que los de su grupo.\n"
                                                  "Ya no se volverán a agrupar solos por tener el mismo nombre.")
        conn = db.conectar(); catalogo.separar(conn, ids); conn.close()
        self.refrescar()

    def buscar_similares(self):
        ids = self._ids()
        if len(ids) != 1:
            return messagebox.showinfo("Similares", "Selecciona UN producto y te muestro cuáles parecen el mismo en otros proveedores.")
        conn = db.conectar()
        lista = catalogo.similares(conn, ids[0])
        conn.close()
        if not lista:
            return messagebox.showinfo("Similares", "No encontré productos parecidos en otros proveedores.")
        DialogoSimilares(self, ids[0], self.tree.set(str(ids[0]), "Prod"), lista, self.refrescar)


# ------------------------------------------------------------------ ventana: productos parecidos en otros proveedores
class DialogoSimilares(tk.Toplevel):
    def __init__(self, padre, base_id, base_nombre, lista, al_terminar):
        super().__init__(padre)
        self.base_id, self.al_terminar = base_id, al_terminar
        self.title("Posibles coincidencias en otros proveedores")
        self.configure(bg="white")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(860, sw - 60), min(440, sh - 120)
        self.geometry(f"{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h) // 2 - 20, 0)}")
        self.transient(padre.winfo_toplevel())

        f_b = tk.Frame(self, bg="white"); f_b.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        tk.Label(self, text=f"Producto base: {base_nombre}", font=("Segoe UI", 12, "bold"), bg="white", fg=AZUL,
                 wraplength=w - 40, justify="left").pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(self, text="Selecciona los que SÍ son el mismo producto (Ctrl + clic) y presiona «Unir».",
                 font=("Segoe UI", 9), bg="white", fg=GRIS).pack(anchor="w", padx=14, pady=(0, 6))
        f_t = tk.Frame(self, bg="white"); f_t.pack(fill="both", expand=True, padx=14, pady=4)
        cols = ("Par", "Prod", "Prov", "Costo", "Pub")
        self.tree = ttk.Treeview(f_t, columns=cols, show="headings", selectmode="extended")
        for c, t, ancho in zip(cols, ["PARECIDO", "PRODUCTO", "PROVEEDOR", "COSTO", "P. PÚBLICO"], [80, 400, 120, 90, 100]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=ancho, anchor="w" if c in ("Prod", "Prov") else "center", stretch=(c == "Prod"))
        for score, pid, nom, costo, pub, prov in lista:
            self.tree.insert("", "end", iid=str(pid), values=(f"{score * 100:.0f}%", nom, prov, _m(costo), _m(pub)))
        _con_scroll(f_t, self.tree)

        _boton(f_b, "🔗  UNIR CON EL PRODUCTO BASE", "#2980b9", self.unir, grande=True).pack(side="right")
        _boton(f_b, "Cerrar", "#7f8c8d", self.destroy, suave=True).pack(side="right", padx=(0, 8))

    def unir(self):
        ids = [int(i) for i in self.tree.selection()]
        if not ids:
            return messagebox.showinfo("Unir", "Selecciona al menos uno de la lista.", parent=self)
        conn = db.conectar(); catalogo.unir(conn, [self.base_id] + ids); conn.close()
        self.al_terminar()
        self.destroy()