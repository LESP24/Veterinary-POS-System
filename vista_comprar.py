"""
vista_comprar.py
Panel «QUÉ COMPRAR» de la pestaña de proveedores.

Responde en una pantalla: ¿qué se acabó? ¿qué se está acabando? ¿cuánto pido? ¿alguien lo vende más barato?

  - Filtros rápidos con contador (Para comprar / Más vendidos / Sin ventas / Precio distinto / Todo).
  - Buscador instantáneo (nombre, código o laboratorio).
  - El estado se ve con un punto de color; ya no se pinta toda la fila.
  - Las columnas que no aportan nada (VENDIDO/ALCANZA sin ventas, MEJOR PRECIO sin catálogo vinculado) se ocultan solas.
  - Los números de «cuántos días de ventas mirar / cuántos días cubrir / cuándo avisar» viven en ⚙ Ajustes.
  - Clic derecho sobre un producto: vincular con catálogo o actualizar mi costo.
"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime

from database import db
import sugerencias
from lector_pdf import normalizar
from dialogo_importar import _m, _hacer_ordenable, _con_scroll, _boton

AZUL = "#2C3E50"
GRIS = "#7f8c8d"

# (valor, texto del filtro)
VISTAS = [(0, "🛒 Para comprar"), (1, "⭐ Más vendidos"), (2, "⚪ Sin ventas"), (3, "💡 Precio distinto"), (4, "📦 Todo el inventario")]

# anchos base de cada columna y hasta cuánto se pueden achicar si la ventana es angosta (en ese orden)
ANCHOS = {"Estado": 120, "Cod": 125, "Prod": 300, "Lab": 140, "Stock": 65, "Min": 55, "Vend": 85, "Alcanza": 85,
          "Sug": 90, "Costo": 95, "Mejor": 115, "Prov": 120, "Dif": 115}
RECORTES = [("Lab", 80), ("Prov", 90), ("Cod", 105), ("Estado", 105), ("Mejor", 100), ("Dif", 100), ("Prod", 150)]   # PRODUCTO se achica al final

ESTADOS = {"AGOTADO": "🔴 Agotado", "POR AGOTARSE": "🟠 Por agotarse", "SIN VENTAS": "⚪ Sin ventas",
           "SOBRESTOCK": "🔵 Sobrestock", "OK": "🟢 OK", "AGOTADO SIN VENTAS": "⚫ Sin stock"}

MENSAJE_VACIO = {
    0: ("🎉", "No hay productos por comprar ahora mismo."),
    1: ("📊", "Todavía no hay ventas registradas."),
    2: ("👍", "Todos los productos con stock han tenido ventas."),
    3: ("💡", "No hay productos con un precio distinto al que tienes registrado.\n"
              "Vincula tus productos con el catálogo de precios para que aparezcan aquí."),
    4: ("📦", "No hay productos en el inventario."),
}


class PanelComprar(tk.Frame):
    """
    verificar_pin()      -> True si el PIN de administrador es correcto
    al_cambiar_costo()   -> se llama después de actualizar un costo (para refrescar otras pestañas)
    """

    def __init__(self, parent, verificar_pin, al_cambiar_costo):
        super().__init__(parent, bg="white")
        self._pin, self._al_costo = verificar_pin, al_cambiar_costo
        self._dias, self._cob, self._aviso = 90, 30, 15      # ajustes (⚙)
        self._res = None
        self._filas = {}
        self._visibles = []
        self._after = None
        self._estilos()
        self._construir()
        self.cargar()

    # ============================================================ interfaz
    def _estilos(self):
        st = ttk.Style()
        st.configure("Comp.Treeview", rowheight=30, font=("Segoe UI", 10), background="white", fieldbackground="white", borderwidth=0)
        st.configure("Comp.Treeview.Heading", font=("Segoe UI", 9, "bold"), background=AZUL, foreground="white", relief="flat", padding=(6, 8))

    def _construir(self):
        # ---------- pie (se empaqueta primero, abajo, para que nunca quede tapado)
        pie = tk.Frame(self, bg="white"); pie.pack(side="bottom", fill="x", padx=14, pady=(4, 8))
        self.lbl_pie = tk.Label(pie, text="", font=("Segoe UI", 9, "bold"), bg="white", fg=AZUL, anchor="w")
        self.lbl_pie.pack(side="left")
        tk.Label(pie, text="Ctrl + clic: elegir varios   ·   Clic derecho: vincular / actualizar costo   ·   Clic en un encabezado: ordenar",
                 font=("Segoe UI", 9), bg="white", fg="#b2babb").pack(side="right")

        # ---------- cabecera
        cab = tk.Frame(self, bg="white"); cab.pack(fill="x", padx=14, pady=(14, 4))
        der = tk.Frame(cab, bg="white"); der.pack(side="right", anchor="n")
        izq = tk.Frame(cab, bg="white"); izq.pack(side="left", fill="x", expand=True, padx=(0, 12))
        tk.Label(izq, text="Qué comprar", font=("Segoe UI", 16, "bold"), bg="white", fg=AZUL, anchor="w").pack(anchor="w")
        self.lbl_sub = tk.Label(izq, text="", font=("Segoe UI", 9), bg="white", fg=GRIS, anchor="w", justify="left", wraplength=600)
        self.lbl_sub.pack(anchor="w", fill="x")
        izq.bind("<Configure>", lambda e: self.lbl_sub.config(wraplength=max(e.width - 10, 200)))

        _boton(der, "📋  ARMAR PEDIDO", "#27ae60", self.armar_pedido, grande=True).pack(side="left", padx=(0, 10))
        _boton(der, "⚙  Ajustes", "#2C3E50", self.ajustes, suave=True).pack(side="left", padx=3)
        _boton(der, "🔄  Actualizar", "#2C3E50", self.cargar, suave=True).pack(side="left", padx=3)

        # ---------- filtros + buscador
        fil = tk.Frame(self, bg="white"); fil.pack(fill="x", padx=14, pady=(8, 6))
        chips = tk.Frame(fil, bg="white"); chips.pack(side="left")
        self.var_vista = tk.IntVar(value=0)
        self._chips = {}
        for val, texto in VISTAS:
            rb = tk.Radiobutton(chips, text=texto, value=val, variable=self.var_vista, indicatoron=0, command=self._pintar,
                                bg="#eef2f3", selectcolor="#cfe8fc", activebackground="#e1e8ea", relief="flat", offrelief="flat",
                                overrelief="flat", bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"), padx=14, pady=6)
            rb.grid(row=0, column=val, padx=(0, 5))
            self._chips[val] = (rb, texto)

        bus = tk.Frame(fil, bg="#eef2f3", highlightthickness=1, highlightbackground="#d5d8dc"); bus.pack(side="right")
        tk.Label(bus, text="🔎", bg="#eef2f3").pack(side="left", padx=(8, 0))
        self.var_bus = tk.StringVar()
        tk.Entry(bus, textvariable=self.var_bus, relief="flat", bg="#eef2f3", font=("Segoe UI", 10), width=26).pack(side="left", padx=4, pady=5)
        tk.Button(bus, text="✕", relief="flat", bd=0, bg="#eef2f3", fg=GRIS, cursor="hand2",
                  command=lambda: self.var_bus.set("")).pack(side="left", padx=(0, 6))
        self.var_bus.trace_add("write", lambda *a: self._buscar_pronto())

        # ---------- acciones
        acc = tk.Frame(self, bg="white"); acc.pack(fill="x", padx=14, pady=(2, 6))
        _boton(acc, "⚡  Vincular todo automático", "#8e44ad", self.vincular_auto, suave=True).pack(side="left")
        tk.Frame(acc, width=1, bg="#d5d8dc").pack(side="left", fill="y", padx=14)
        tk.Label(acc, text="Con el producto elegido:", bg="white", fg=GRIS, font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        _boton(acc, "🔗  Vincular con catálogo", "#2980b9", self.vincular_catalogo, suave=True).pack(side="left", padx=(0, 6))
        _boton(acc, "💲  Actualizar mi costo", "#e67e22", self.actualizar_costo, suave=True).pack(side="left")

        # ---------- avisos (solo ocupan espacio cuando hay algo que decir)
        self.slot_aviso = tk.Frame(self, bg="white"); self.slot_aviso.pack(fill="x", padx=14)
        self.f_aviso = tk.Frame(self.slot_aviso, bg="#fef9e7", highlightthickness=1, highlightbackground="#f7dc6f")
        self.lbl_aviso = tk.Label(self.f_aviso, text="", font=("Segoe UI", 9), bg="#fef9e7", fg="#7d6608", anchor="w", justify="left", wraplength=900)
        self.lbl_aviso.pack(fill="x", padx=10, pady=6)
        self.f_aviso.bind("<Configure>", lambda e: self.lbl_aviso.config(wraplength=max(e.width - 30, 300)))

        # ---------- contenido: tabla o mensaje vacio
        self.cont = tk.Frame(self, bg="white"); self.cont.pack(fill="both", expand=True, padx=14, pady=(6, 0))
        self.f_tabla = tk.Frame(self.cont, bg="white")
        cols = ("Estado", "Cod", "Prod", "Lab", "Stock", "Min", "Vend", "Alcanza", "Sug", "Costo", "Mejor", "Prov", "Dif")
        self.tree = ttk.Treeview(self.f_tabla, columns=cols, show="headings", selectmode="extended", style="Comp.Treeview")
        for c, t, w, a in zip(cols, ["ESTADO", "CÓDIGO", "PRODUCTO", "LABORATORIO", "STOCK", "MÍN", "VENDIDO", "ALCANZA", "COMPRAR",
                                     "MI COSTO", "MEJOR PRECIO", "PROVEEDOR", "VS. MI COSTO"],
                              [120, 125, 300, 140, 65, 55, 85, 85, 90, 95, 115, 120, 115],
                              ["w", "w", "w", "w", "center", "center", "center", "center", "center", "e", "e", "w", "center"]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a, stretch=(c == "Prod"))
        _con_scroll(self.f_tabla, self.tree)
        _hacer_ordenable(self.tree)
        self.tree.tag_configure("par", background="#f6f8f9")
        self.tree.tag_configure("AGOTADO", foreground="#a93226")
        self.tree.tag_configure("POR AGOTARSE", foreground="#b9770e")
        self.tree.tag_configure("SIN VENTAS", foreground="#7f8c8d")
        self.tree.tag_configure("AGOTADO SIN VENTAS", foreground="#95a5a6")
        self.tree.tag_configure("SOBRESTOCK", foreground="#21618c")
        self.tree.tag_configure("barato", foreground="#1e8449")
        self.tree.bind("<Button-3>", self._menu_contextual)
        self.tree.bind("<Configure>", lambda e: self._ajustar_columnas())

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="🔗  Vincular con catálogo", command=self.vincular_catalogo)
        self.menu.add_command(label="💲  Actualizar mi costo", command=self.actualizar_costo)

        self.f_vacio = tk.Frame(self.cont, bg="white")
        self.lbl_v_icono = tk.Label(self.f_vacio, text="", font=("Segoe UI Emoji", 40), bg="white")
        self.lbl_v_icono.pack(pady=(50, 6))
        self.lbl_v_txt = tk.Label(self.f_vacio, text="", font=("Segoe UI", 12), bg="white", fg=GRIS, justify="center")
        self.lbl_v_txt.pack()

    # ============================================================ datos
    def cargar(self):
        """Corre el análisis de inventario + ventas + catálogo y lo muestra. Se llama al abrir la pestaña y al actualizar."""
        conn = db.conectar()
        try:
            res = sugerencias.analizar(conn, self._dias, self._cob, self._aviso)
        except Exception as e:
            conn.close()
            self._res, self._filas, self._visibles = None, {}, []
            self.lbl_sub.config(text="")
            self.lbl_pie.config(text="")
            self._quitar_aviso()
            return self._vacio("⚠", f"No pude analizar el inventario:\n{e}")
        conn.close()
        for f in res["filas"]:
            f["_txt"] = normalizar(f"{f['codigo']} {f['nombre']} {f['lab']}")
        self._res = res
        self._filas = {f["codigo"]: f for f in res["filas"]}
        self._actualizar_cabecera()
        self._pintar()

    def _actualizar_cabecera(self):
        res = self._res
        filas = res["filas"]
        n = lambda est: sum(1 for f in filas if f["estado"] == est)
        detenido = sum(f["detenido"] for f in filas)
        oport = sum(1 for f in filas if f["dif_pct"] is not None and f["dif_pct"] <= -3)
        sin_vinc = sum(1 for f in filas if f["n_ofertas"] == 0 and f["estado"] in ("AGOTADO", "POR AGOTARSE"))
        hay = res["hay_ventas"]

        partes = [f"🔴 {n('AGOTADO')} agotados" + (" que sí se venden" if hay else ""), f"🟠 {n('POR AGOTARSE')} por agotarse"]
        if hay:
            partes.append(f"⚪ {n('SIN VENTAS')} sin ventas (${detenido:,.0f} detenidos en estante)")
        partes.append(f"💡 {oport} con mejor precio en catálogo")
        self.lbl_sub.config(text="   ·   ".join(partes))

        cuentas = {0: n("AGOTADO") + n("POR AGOTARSE"),
                   1: sum(1 for f in filas if (f["vendido"] if res["fechas_ok"] else f["vendido_total"]) and
                          (f["vendido"] if res["fechas_ok"] else f["vendido_total"]) > 0),
                   2: sum(1 for f in filas if f["estado"] == "SIN VENTAS" and f["stock"] > 0),
                   3: sum(1 for f in filas if f["dif_pct"] is not None and abs(f["dif_pct"]) >= 3),
                   4: len(filas)}
        for val, (rb, texto) in self._chips.items():
            rb.config(text=f"{texto}  ({cuentas[val]})")
            if val in (1, 2) and not hay:                       # sin ventas esos dos filtros no sirven: se esconden
                rb.grid_remove()
                if self.var_vista.get() == val:
                    self.var_vista.set(0)
            else:
                rb.grid()

        avisos = []
        if not hay:
            avisos.append("ℹ Aún no hay ventas registradas: por ahora se compara el stock contra el mínimo de cada producto "
                          "(solo aparecen los que tienen mínimo mayor a 0). Cuando haya ventas, aquí aparecerá qué se vende, "
                          "qué no y cuánto comprar.")
        elif not res["fechas_ok"]:
            avisos.append("ℹ No pude leer la fecha de las ventas: se usan totales históricos y el stock mínimo (menos preciso).")
        elif res["dias_base"] < self._dias:
            avisos.append(f"ℹ El sistema solo tiene {res['dias_base']} días de ventas; las estimaciones mejoran con el tiempo.")
        if sin_vinc:
            avisos.append(f"🔗 {sin_vinc} productos por comprar aún no están vinculados al catálogo de precios "
                          "(usa «Vincular todo automático» o vincúlalos uno por uno).")
        if avisos:
            self.lbl_aviso.config(text="\n".join(avisos))
            self.f_aviso.pack(fill="x", pady=(2, 0))
        else:
            self._quitar_aviso()

    def _quitar_aviso(self):
        self.f_aviso.pack_forget()

    # ============================================================ pintar
    def _buscar_pronto(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(200, self._pintar)

    def _vacio(self, icono, texto):
        self.f_tabla.pack_forget()
        self.lbl_v_icono.config(text=icono)
        self.lbl_v_txt.config(text=texto)
        self.f_vacio.pack(fill="both", expand=True)

    def _lista_vista(self, vista):
        res = self._res
        filas = res["filas"]
        orden_estado = {"AGOTADO": 0, "POR AGOTARSE": 1}
        if vista == 0:
            vis = [f for f in filas if f["estado"] in orden_estado]
            vis.sort(key=lambda f: (orden_estado[f["estado"]], f["alcance"] if f["alcance"] is not None else -1, f["nombre"].lower()))
        elif vista == 1:
            clave = (lambda f: f["vendido"]) if res["fechas_ok"] else (lambda f: f["vendido_total"])
            vis = sorted([f for f in filas if clave(f) and clave(f) > 0], key=clave, reverse=True)[:60]
        elif vista == 2:
            vis = sorted([f for f in filas if f["estado"] == "SIN VENTAS" and f["stock"] > 0], key=lambda f: f["detenido"], reverse=True)
        elif vista == 3:
            vis = sorted([f for f in filas if f["dif_pct"] is not None and abs(f["dif_pct"]) >= 3], key=lambda f: f["dif_pct"])
        else:
            vis = sorted(filas, key=lambda f: f["nombre"].lower())
        return vis

    def _pintar(self):
        if self._after:
            try:
                self.after_cancel(self._after)
            except ValueError:
                pass
            self._after = None
        self.tree.delete(*self.tree.get_children())
        if self._res is None:
            return

        vista = self.var_vista.get()
        tokens = normalizar(self.var_bus.get()).split()
        base = self._lista_vista(vista)
        vis = [f for f in base if all(t in f["_txt"] for t in tokens)] if tokens else base
        self._visibles = vis

        if not vis:
            self.lbl_pie.config(text="")
            if tokens:
                return self._vacio("🔍", "No hay productos con esa búsqueda en este filtro.")
            icono, txt = MENSAJE_VACIO[vista]
            return self._vacio(icono, txt)

        # columnas que no aportan nada se ocultan solas
        ocultas = set()
        if not self._res["hay_ventas"]:
            ocultas |= {"Vend", "Alcanza"}
        if not any(f["n_ofertas"] for f in vis):
            ocultas |= {"Mejor", "Prov", "Dif"}
        self.tree["displaycolumns"] = [c for c in self.tree["columns"] if c not in ocultas]

        self.f_vacio.pack_forget()
        self.f_tabla.pack(fill="both", expand=True)
        self._ajustar_columnas()
        for n, f in enumerate(vis):
            vend = f"{f['vendido']:g}" if f["vendido"] is not None else f"{f['vendido_total']:g}*"
            alcanza = f"{f['alcance']:.0f} d" if f["alcance"] is not None else "—"
            dif = f"{f['dif_pct']:+.0f}%" if f["dif_pct"] is not None else ""
            if f["dif_pct"] is not None and f["n_ofertas"] > 1:
                dif += f"  ({f['n_ofertas']} ofertas)"
            tags = [f["estado"]] if f["estado"] in ("AGOTADO", "POR AGOTARSE", "SIN VENTAS", "AGOTADO SIN VENTAS", "SOBRESTOCK") else []
            if f["dif_pct"] is not None and f["dif_pct"] <= -3:
                tags.append("barato")
            if n % 2:
                tags.append("par")
            self.tree.insert("", "end", iid=f["codigo"], tags=tuple(tags), values=(
                ESTADOS.get(f["estado"], f["estado"]), f["codigo"], f["nombre"], f["lab"], f"{f['stock']:g}", f["minimo"], vend, alcanza,
                f["sugerido"] if f["sugerido"] else "", _m(f["costo"]) if f["costo"] else "—",
                _m(f["mejor_costo"]) if f["mejor_costo"] is not None else "", f["mejor_prov"], dif))

        # pie: cuántos productos y cuánto costaría el pedido sugerido
        a_pedir = [f for f in vis if f["sugerido"] > 0]
        total = sum(((f["mejor_costo"] if f["mejor_costo"] is not None else f["costo"]) or 0) * f["sugerido"] for f in a_pedir)
        pie = f"Mostrando {len(vis)} de {len(base)} productos"
        if a_pedir:
            pie += f"   ·   Pedido sugerido: {len(a_pedir)} productos"
            if total > 0:
                pie += f", estimado ${total:,.2f}"
        self.lbl_pie.config(text=pie)

    def _ajustar_columnas(self):
        """
        Reparte el ancho disponible entre las columnas visibles. Sin esto, al aparecer columnas nuevas
        (MEJOR PRECIO, PROVEEDOR, VS. MI COSTO) la de PRODUCTO conservaba su ancho de antes y las nuevas
        quedaban fuera de la pantalla, a la derecha.
        """
        cols = list(self.tree["displaycolumns"])
        if cols == ["#all"]:
            cols = list(self.tree["columns"])
        total = self.tree.winfo_width()
        if not cols or total < 200:
            return
        ancho = {c: ANCHOS[c] for c in cols}
        sobra = total - 4 - sum(ancho.values())
        if sobra >= 0:
            ancho["Prod"] = ancho.get("Prod", 0) + sobra          # lo que sobra se lo lleva PRODUCTO
        else:
            falta = -sobra                                         # no cabe: se achican las columnas más flexibles
            for c, minimo in RECORTES:
                if c in ancho and falta > 0:
                    r = min(falta, ancho[c] - minimo)
                    if r > 0:
                        ancho[c] -= r
                        falta -= r
        for c, w in ancho.items():
            if self.tree.column(c, "width") != w:
                self.tree.column(c, width=w)

    def _menu_contextual(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        self.menu.tk_popup(event.x_root, event.y_root)

    # ============================================================ ajustes
    def ajustes(self):
        top = tk.Toplevel(self)
        top.title("Ajustes de «Qué comprar»")
        top.configure(bg="white")
        top.transient(self.winfo_toplevel()); top.resizable(False, False)
        tk.Label(top, text="¿Cómo calculo lo que hay que comprar?", font=("Segoe UI", 12, "bold"), bg="white", fg=AZUL).grid(
            row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(14, 10))

        filas = [("Mirar las ventas de los últimos", ttk.Combobox(top, values=["30", "60", "90", "180"], state="readonly", width=6), "días", self._dias),
                 ("Pedir lo suficiente para", ttk.Spinbox(top, from_=7, to=180, width=6), "días de venta", self._cob),
                 ("Marcar «por agotarse» si alcanza menos de", ttk.Spinbox(top, from_=3, to=60, width=6), "días", self._aviso)]
        widgets = []
        for r, (texto, w, sufijo, valor) in enumerate(filas, start=1):
            tk.Label(top, text=texto, bg="white").grid(row=r, column=0, sticky="e", padx=(16, 8), pady=6)
            w.grid(row=r, column=1, pady=6)
            w.set(valor)
            tk.Label(top, text=sufijo, bg="white", fg=GRIS).grid(row=r, column=2, sticky="w", padx=(8, 16), pady=6)
            widgets.append(w)

        def guardar():
            try:
                d, c, a = (int(float(w.get())) for w in widgets)
                if d <= 0 or c <= 0 or a <= 0:
                    raise ValueError
            except ValueError:
                return messagebox.showwarning("Ajustes", "Escribe números mayores a 0.", parent=top)
            self._dias, self._cob, self._aviso = d, c, a
            top.destroy()
            self.cargar()

        f_b = tk.Frame(top, bg="white"); f_b.grid(row=4, column=0, columnspan=3, sticky="e", padx=16, pady=(8, 14))
        _boton(f_b, "Cancelar", "#7f8c8d", top.destroy, suave=True).pack(side="left", padx=(0, 8))
        _boton(f_b, "Guardar", "#27ae60", guardar).pack(side="left")
        try:
            top.wait_visibility(); top.grab_set()
        except tk.TclError:
            pass

    # ============================================================ pedido
    def _filas_elegidas(self):
        sel = self.tree.selection()
        if sel:
            return [self._filas[i] for i in sel if i in self._filas]
        return [f for f in self._visibles if f["sugerido"] > 0]

    def armar_pedido(self):
        if self._res is None:
            return
        texto = sugerencias.texto_pedido(self._filas_elegidas())
        if not texto:
            return messagebox.showinfo("Pedido", "No hay productos con cantidad sugerida en esta vista.\n"
                                                 "Cambia a «Para comprar» o selecciona productos con COMPRAR > 0.")
        top = tk.Toplevel(self)
        top.title("Pedido sugerido")
        top.configure(bg="white")
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"580x{min(560, sh - 120)}+{max((sw - 580) // 2, 0)}+{max((sh - 560) // 2 - 20, 0)}")
        top.transient(self.winfo_toplevel())
        f_b = tk.Frame(top, bg="white"); f_b.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        tk.Label(top, text="Pedido sugerido", font=("Segoe UI", 13, "bold"), bg="white", fg=AZUL).pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(top, text="Puedes editar el texto antes de copiarlo.", font=("Segoe UI", 9), bg="white", fg=GRIS).pack(anchor="w", padx=14)
        caja = tk.Text(top, font=("Consolas", 10), wrap="word", relief="solid", bd=1)
        caja.pack(fill="both", expand=True, padx=14, pady=8)
        caja.insert("1.0", texto)

        def copiar():
            self.clipboard_clear(); self.clipboard_append(caja.get("1.0", "end").strip())
            messagebox.showinfo("Copiado", "Listo: pégalo en WhatsApp.", parent=top)

        def guardar():
            ruta = filedialog.asksaveasfilename(parent=top, defaultextension=".txt", filetypes=[("Texto", "*.txt")],
                                                initialfile=f"pedido_{datetime.now().strftime('%Y%m%d')}.txt")
            if ruta:
                with open(ruta, "w", encoding="utf-8") as fh:
                    fh.write(caja.get("1.0", "end").strip())

        _boton(f_b, "📋  COPIAR", "#27ae60", copiar, grande=True).pack(side="right")
        _boton(f_b, "💾  Guardar .txt", "#2C3E50", guardar, suave=True).pack(side="right", padx=(0, 8))

    # ============================================================ vincular / costo
    def vincular_catalogo(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            return messagebox.showinfo("Vincular", "Selecciona UN producto de la lista y te muestro cuál es en el catálogo de los proveedores.")
        cod = sel[0]
        conn = db.conectar()
        cands = sugerencias.candidatos_catalogo(conn, cod)
        conn.close()
        if not cands:
            return messagebox.showinfo("Vincular", "No encontré nada parecido en los catálogos. Importa primero la lista de precios del proveedor.")
        DialogoVincular(self, cod, self._filas[cod]["nombre"], cands, self.cargar)

    def vincular_auto(self):
        conn = db.conectar()
        try:
            n = sugerencias.auto_vincular(conn)
        finally:
            conn.close()
        messagebox.showinfo("Vincular automático", f"Se vincularon {n} productos con seguridad.\n\n"
                            "Solo liga los que tienen nombre casi idéntico y el mismo laboratorio/proveedor. "
                            "Los dudosos se hacen a mano: elige el producto y usa «Vincular con catálogo».")
        self.cargar()

    def actualizar_costo(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            return messagebox.showinfo("Actualizar costo", "Selecciona UN producto que tenga «MEJOR PRECIO».")
        f = self._filas.get(sel[0])
        if not f or f["mejor_costo"] is None:
            return messagebox.showinfo("Actualizar costo", "Ese producto aún no está vinculado a un precio del catálogo.")
        nota = ""
        if (f["mejor_iva"] or "?") == "?":
            nota = "\n\n⚠ El proveedor no indica si ese precio lleva IVA. Verifica antes de cambiarlo."
        if not messagebox.askyesno("Actualizar mi costo",
                                   f"{f['nombre']}\n\nMi costo registrado: {_m(f['costo'])}\nPrecio de {f['mejor_prov']}: {_m(f['mejor_costo'])}"
                                   f"  (lista {f['mejor_vigencia'] or 's/f'}){nota}\n\n¿Cambiar mi costo en el inventario?\n"
                                   "(El precio de venta NO se modifica.)"):
            return
        if not self._pin():
            return
        conn = db.conectar()
        conn.execute("UPDATE productos SET costo_referencia=? WHERE codigo=?", (f["mejor_costo"], f["codigo"]))
        conn.commit(); conn.close()
        self.cargar()
        self._al_costo()


# ------------------------------------------------------------------ ventana: vincular producto del inventario con el catálogo
class DialogoVincular(tk.Toplevel):
    def __init__(self, padre, codigo, nombre, candidatos, al_terminar):
        super().__init__(padre)
        self.codigo, self.al_terminar = codigo, al_terminar
        self.title("Vincular con el catálogo de proveedores")
        self.configure(bg="white")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(900, sw - 60), min(480, sh - 120)
        self.geometry(f"{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h) // 2 - 20, 0)}")
        self.transient(padre.winfo_toplevel())

        f_b = tk.Frame(self, bg="white"); f_b.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        tk.Label(self, text=f"Tu producto: {nombre}", font=("Segoe UI", 12, "bold"), bg="white", fg=AZUL, wraplength=w - 40, justify="left").pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(self, text="Selecciona TODAS las opciones que son este mismo producto (de uno o varios proveedores) y presiona «Vincular».\n"
                            "Con eso el sistema compara sus precios contra tu costo.",
                 font=("Segoe UI", 9), bg="white", fg=GRIS, justify="left").pack(anchor="w", padx=14, pady=(0, 6))
        f_t = tk.Frame(self, bg="white"); f_t.pack(fill="both", expand=True, padx=14, pady=4)
        cols = ("Par", "Prod", "Prov", "Costo", "Pub")
        self.tree = ttk.Treeview(f_t, columns=cols, show="headings", selectmode="extended")
        for c, t, ancho in zip(cols, ["PARECIDO", "PRODUCTO EN EL CATÁLOGO", "PROVEEDOR", "COSTO", "P. PÚBLICO"], [80, 440, 120, 90, 100]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=ancho, anchor="w" if c in ("Prod", "Prov") else "center", stretch=(c == "Prod"))
        for score, pid, nom, pres, costo, pub, prov in candidatos:
            self.tree.insert("", "end", iid=str(pid), values=(f"{score * 100:.0f}%", nom + (f" · {pres}" if pres else ""), prov, _m(costo), _m(pub)))
        _con_scroll(f_t, self.tree)

        _boton(f_b, "🔗  VINCULAR", "#2980b9", self.vincular, grande=True).pack(side="right")
        _boton(f_b, "Cerrar", "#7f8c8d", self.destroy, suave=True).pack(side="right", padx=(0, 8))
        _boton(f_b, "Quitar vínculos actuales", "#c0392b", self.quitar, suave=True).pack(side="left")

    def vincular(self):
        ids = [int(i) for i in self.tree.selection()]
        if not ids:
            return messagebox.showinfo("Vincular", "Selecciona al menos una opción.", parent=self)
        conn = db.conectar(); sugerencias.vincular(conn, self.codigo, ids); conn.close()
        self.al_terminar(); self.destroy()

    def quitar(self):
        conn = db.conectar(); sugerencias.desvincular(conn, self.codigo); conn.close()
        self.al_terminar(); self.destroy()