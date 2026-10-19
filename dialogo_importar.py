"""
dialogo_importar.py
Ventana para importar UNO O VARIOS PDFs de precios de un proveedor en una sola revision.

Flujo:
  1. Se eligen los PDFs (Ctrl/Shift + clic para varios).
  2. Cada PDF se lee con su propio formato (se detecta solo) y su propia vigencia.
  3. Todo se junta en UNA tabla de revision: NUEVO / SUBIO / BAJO / IGUAL.
  4. Nada se guarda hasta «CONFIRMAR E IMPORTAR».

Tambien define _boton(), el boton con el estilo de toda la pantalla de proveedores
(lo usa vista_catalogos.py).
"""
import os
import re
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from database import db
import catalogo
from lector_pdf import leer_pdf, PERFILES


# ------------------------------------------------------------------ utilidades
def _m(v):
    return "—" if v is None else f"${v:,.2f}"


def _a_float(txt):
    try:
        return float(str(txt).replace("$", "").replace(",", "").replace("▲", "").replace("▼", "").replace("%", "").strip())
    except ValueError:
        return None


def _hacer_ordenable(tree):
    """Click en el encabezado de una columna para ordenar (numerico o alfabetico)."""
    estado = {}

    def ordenar(col):
        rev = not estado.get(col, False)
        estado[col] = rev
        datos = [(tree.set(i, col), i) for i in tree.get_children("")]
        if all(_a_float(v) is not None for v, _ in datos if v not in ("", "—")):
            clave = lambda t: (_a_float(t[0]) is None, _a_float(t[0]) or 0)
        else:
            clave = lambda t: t[0].lower()
        datos.sort(key=clave, reverse=rev)
        for pos, (_, iid) in enumerate(datos):
            tree.move(iid, "", pos)

    for c in tree["columns"]:
        tree.heading(c, command=lambda col=c: ordenar(col))


def _con_scroll(padre, tree):
    sb = ttk.Scrollbar(padre, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)


def _oscurecer(color, factor=0.85):
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


def _boton(padre, texto, color, cmd, grande=False, suave=False):
    """
    Boton plano con efecto al pasar el mouse.
      solido (por defecto): fondo de color, texto blanco  -> accion principal
      suave=True:           fondo gris claro, texto de color -> acciones secundarias
      grande=True:          mas alto y con letra mas grande
    """
    if suave:
        bg, fg, hover = "#eef2f3", color, "#dde4e6"
    else:
        bg, fg, hover = color, "white", _oscurecer(color)
    b = tk.Button(padre, text=texto, bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
                  relief="flat", bd=0, cursor="hand2", command=cmd,
                  font=("Segoe UI", 11 if grande else 9, "bold"),
                  padx=18 if grande else 12, pady=9 if grande else 6)
    b.bind("<Enter>", lambda e: b.config(bg=hover))
    b.bind("<Leave>", lambda e: b.config(bg=bg))
    return b


# ------------------------------------------------------------------ ventana principal
class DialogoImportarVarios(tk.Toplevel):
    ESTADOS = {"NUEVO": "🆕 NUEVO", "SUBIO": "▲ SUBIÓ", "BAJO": "▼ BAJÓ", "IGUAL": "= IGUAL", "SIN PRECIO": "⚠ SIN PRECIO"}
    IVA_OPC = {"Según el PDF": None, "Incluido": "Incl.", "No incluido": "No incl.", "No indicado": "?"}

    def __init__(self, padre, rutas, prov_id, prov_nombre, al_terminar):
        super().__init__(padre)
        self.prov_id, self.prov_nombre, self.al_terminar = prov_id, prov_nombre, al_terminar
        self.archivos = []            # uno por PDF: ruta, nombre, perfil, vigencia, filas, avisos
        self.filas_crudas = []        # filas de todos los PDFs ya combinadas (mismos dict que en archivos[i]["filas"])
        self.filas = []               # filas_crudas ya comparadas contra la base de datos
        self._repetidos = 0
        self._arch_actual = None      # archivo cuyos datos se muestran en los controles de arriba
        self.title(f"Importar listas de precios — {prov_nombre}")
        # el tamaño se ajusta a la pantalla para que nunca se corten los botones de abajo
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1180, sw - 60), min(800, sh - 110)
        self.geometry(f"{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h) // 2 - 20, 0)}")
        self.minsize(900, 560)
        self.transient(padre.winfo_toplevel())
        self.configure(bg="white")
        self._nombres_perfil = {v["nombre"]: k for k, v in PERFILES.items()}

        # ---------- barra de botones: se empaqueta PRIMERO, abajo, para que siempre quede visible
        barra = tk.Frame(self, bg="white"); barra.pack(side="bottom", fill="x")
        tk.Frame(self, height=1, bg="#d5d8dc").pack(side="bottom", fill="x")
        f_b = tk.Frame(barra, bg="white"); f_b.pack(fill="x", padx=14, pady=10)
        _boton(f_b, "✅  CONFIRMAR E IMPORTAR", "#27ae60", self.confirmar, grande=True).pack(side="right")
        _boton(f_b, "Cancelar", "#7f8c8d", self.destroy, suave=True).pack(side="right", padx=(0, 8))
        _boton(f_b, "🗑  Quitar seleccionadas", "#c0392b", self.quitar, suave=True).pack(side="left")
        _boton(f_b, "✏  Editar (doble clic)", "#2980b9", self.editar_fila, suave=True).pack(side="left", padx=8)

        # ---------- encabezado
        tk.Label(self, text=f"Importar listas de precios · {prov_nombre}", font=("Segoe UI", 14, "bold"), bg="white", fg="#2C3E50").pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(self, text="Puedes cargar varios PDFs juntos. Revisa que los precios se leyeron bien: nada se guarda hasta que presiones «CONFIRMAR E IMPORTAR».",
                 font=("Segoe UI", 9), bg="white", fg="gray").pack(anchor="w", padx=14)

        # ---------- archivos
        f_arch = tk.Frame(self, bg="white"); f_arch.pack(fill="x", padx=14, pady=(10, 0))
        f_lista = tk.Frame(f_arch, bg="white"); f_lista.pack(side="left", fill="x", expand=True)
        cols_a = ("Arch", "Formato", "Vig", "Prod")
        self.tree_arch = ttk.Treeview(f_lista, columns=cols_a, show="headings", selectmode="browse", height=4)
        for c, t, w, a in zip(cols_a, ["ARCHIVO", "FORMATO DETECTADO", "VIGENCIA", "PRODUCTOS"], [470, 210, 110, 100], ["w", "w", "center", "center"]):
            self.tree_arch.heading(c, text=t); self.tree_arch.column(c, width=w, anchor=a, stretch=(c == "Arch"))
        _con_scroll(f_lista, self.tree_arch)
        self.tree_arch.bind("<<TreeviewSelect>>", self._al_elegir_archivo)
        f_acc = tk.Frame(f_arch, bg="white"); f_acc.pack(side="right", fill="y", padx=(12, 0))
        _boton(f_acc, "➕  Agregar PDFs", "#2980b9", self.pedir_mas).pack(fill="x", pady=(0, 6))
        _boton(f_acc, "✖  Quitar archivo", "#c0392b", self.quitar_archivo, suave=True).pack(fill="x")

        # ---------- ajustes del archivo elegido
        f_op = tk.LabelFrame(self, text=" Archivo elegido ", bg="white", fg="#2C3E50", font=("Segoe UI", 9, "bold"), bd=1, relief="groove")
        f_op.pack(fill="x", padx=14, pady=(10, 0))
        f_in = tk.Frame(f_op, bg="white"); f_in.pack(fill="x", padx=10, pady=8)
        tk.Label(f_in, text="Formato:", bg="white").pack(side="left")
        self.cb_perfil = ttk.Combobox(f_in, values=list(self._nombres_perfil.keys()), state="readonly", width=26)
        self.cb_perfil.pack(side="left", padx=(5, 18))
        self.cb_perfil.bind("<<ComboboxSelected>>", lambda e: self._cambiar_perfil())
        tk.Label(f_in, text="Vigencia (AAAA-MM-DD):", bg="white").pack(side="left")
        self.e_vig = ttk.Entry(f_in, width=12); self.e_vig.pack(side="left", padx=(5, 18))
        self.e_vig.bind("<FocusOut>", lambda e: self._guardar_vig())
        self.e_vig.bind("<Return>", lambda e: self._guardar_vig())
        _boton(f_in, "↔  Invertir costo / público", "#8e44ad", self.invertir_columnas, suave=True).pack(side="left")

        # ---------- opciones generales
        f_g = tk.Frame(self, bg="white"); f_g.pack(fill="x", padx=14, pady=(8, 0))
        tk.Label(f_g, text="Precios con IVA (todos los archivos):", bg="white").pack(side="left")
        self.cb_iva = ttk.Combobox(f_g, values=list(self.IVA_OPC.keys()), state="readonly", width=13)
        self.cb_iva.current(0); self.cb_iva.pack(side="left", padx=6)
        self.var_solo_cambios = tk.BooleanVar(value=False)
        tk.Checkbutton(f_g, text="Mostrar solo lo que cambió", variable=self.var_solo_cambios, bg="white",
                       activebackground="white", command=self._pintar).pack(side="left", padx=(24, 0))
        self.var_desc = tk.BooleanVar(value=False)
        tk.Checkbutton(f_g, text="Descontinuar los que ya no aparecen en estos PDFs", variable=self.var_desc,
                       bg="white", activebackground="white").pack(side="left", padx=(16, 0))

        self.lbl_resumen = tk.Label(self, text="", font=("Segoe UI", 10, "bold"), bg="white", fg="#2C3E50", anchor="w")
        self.lbl_resumen.pack(fill="x", padx=14, pady=(8, 0))
        self.lbl_avisos = tk.Label(self, text="", font=("Segoe UI", 9), bg="white", fg="#b9770e", anchor="w", justify="left", wraplength=1000)
        self.lbl_avisos.pack(fill="x", padx=14)
        self.lbl_avisos.bind("<Configure>", lambda e: self.lbl_avisos.config(wraplength=max(e.width - 10, 300)))

        # ---------- tabla de revision (ocupa el espacio que sobra)
        f_tree = tk.Frame(self, bg="white"); f_tree.pack(fill="both", expand=True, padx=14, pady=(6, 8))
        cols = ("Estado", "Cod", "Prod", "Costo", "Pub", "Antes", "Formato")
        self.tree = ttk.Treeview(f_tree, columns=cols, show="headings", selectmode="extended")
        for c, t, w, a in zip(cols, ["ESTADO", "CÓDIGO", "PRODUCTO", "COSTO", "P. PÚBLICO / LISTA", "COSTO ANTES", "FORMATO"],
                              [105, 80, 440, 90, 150, 115, 120], ["w", "w", "w", "e", "e", "e", "w"]):
            self.tree.heading(c, text=t); self.tree.column(c, width=w, anchor=a, stretch=(c == "Prod"))
        _con_scroll(f_tree, self.tree)
        _hacer_ordenable(self.tree)
        self.tree.tag_configure("NUEVO", background="#d6eaf8")
        self.tree.tag_configure("SUBIO", background="#fadbd8")
        self.tree.tag_configure("BAJO", background="#d5f5e3")
        self.tree.tag_configure("SIN PRECIO", background="#fcf3cf")
        self.tree.bind("<Double-1>", lambda e: self.editar_fila())

        self.update_idletasks()
        self.agregar_archivos(rutas)
        if not self.archivos:
            self.destroy()
            return
        try:
            self.wait_visibility(); self.grab_set()
        except tk.TclError:
            pass

    # -------------------------------------------------- manejo de archivos
    def agregar_archivos(self, rutas):
        self.config(cursor="watch"); self.update_idletasks()
        errores = []
        for r in rutas:
            if any(a["ruta"] == r for a in self.archivos):
                continue
            try:
                res = leer_pdf(r)                   # el formato se detecta solo por el contenido del PDF
            except Exception as e:
                errores.append(f"• {os.path.basename(r)}: {e}")
                continue
            self.archivos.append({"ruta": r, "nombre": os.path.basename(r), "perfil": res["perfil"],
                                  "vigencia": res["vigencia"], "filas": res["filas"], "avisos": res["avisos"]})
        self.config(cursor="")
        if errores:
            messagebox.showerror("No se pudieron leer estos PDFs", "\n\n".join(errores), parent=self)
        if self.archivos:
            self._refrescar_archivos(self._arch_actual if self._arch_actual is not None else 0)
            self.reanalizar()

    def pedir_mas(self):
        rutas = filedialog.askopenfilenames(parent=self, title="Agregar listas de precios (PDF)", filetypes=[("Archivos PDF", "*.pdf")])
        if rutas:
            self.agregar_archivos(list(self.tk.splitlist(rutas)))

    def quitar_archivo(self):
        """Saca un PDF completo de esta importación (no borra el PDF ni nada ya guardado)."""
        i = self._arch_actual
        if i is None or i >= len(self.archivos):
            return messagebox.showinfo("Quitar archivo", "Primero elige un archivo de la lista de arriba.", parent=self)
        nombre = self.archivos[i]["nombre"]
        if not messagebox.askyesno("Quitar archivo", f"¿Quitar «{nombre}» de esta importación?\n\n"
                                                      "No se borra el PDF ni nada de lo ya guardado.", parent=self):
            return
        del self.archivos[i]
        self._arch_actual = None
        self._refrescar_archivos(0)
        if not self.archivos:
            self.cb_perfil.set("")
            self.e_vig.delete(0, tk.END)
        self.reanalizar()

    def _refrescar_archivos(self, sel=None):
        self.tree_arch.delete(*self.tree_arch.get_children())
        for i, a in enumerate(self.archivos):
            self.tree_arch.insert("", "end", iid=str(i),
                                  values=(a["nombre"], PERFILES[a["perfil"]]["nombre"], a["vigencia"] or "s/f", len(a["filas"])))
        if self.archivos:
            sel = sel if (sel is not None and sel < len(self.archivos)) else 0
            self._arch_actual = None            # fuerza a _al_elegir_archivo a recargar los controles
            self.tree_arch.selection_set(str(sel))

    def _al_elegir_archivo(self, event=None):
        sel = self.tree_arch.selection()
        if not sel:
            return
        i = int(sel[0])
        self._arch_actual = i
        a = self.archivos[i]
        self.cb_perfil.set(PERFILES[a["perfil"]]["nombre"])
        self.e_vig.delete(0, tk.END)
        self.e_vig.insert(0, a["vigencia"] or "")

    def _guardar_vig(self):
        i = self._arch_actual
        if i is None or i >= len(self.archivos):
            return
        txt = self.e_vig.get().strip()
        if txt == (self.archivos[i]["vigencia"] or ""):
            return
        self.archivos[i]["vigencia"] = txt
        if self.tree_arch.exists(str(i)):
            self.tree_arch.set(str(i), "Vig", txt or "s/f")

    def _cambiar_perfil(self):
        i = self._arch_actual
        perfil_id = self._nombres_perfil.get(self.cb_perfil.get())
        if i is None or perfil_id is None:
            return
        a = self.archivos[i]
        self.config(cursor="watch"); self.update_idletasks()
        try:
            res = leer_pdf(a["ruta"], perfil_id)
        except Exception as e:
            self.config(cursor="")
            return messagebox.showerror("No se pudo leer el PDF", str(e), parent=self)
        self.config(cursor="")
        a.update(perfil=res["perfil"], filas=res["filas"], avisos=res["avisos"])
        if not a["vigencia"]:
            a["vigencia"] = res["vigencia"]
        self._refrescar_archivos(i)
        self.reanalizar()

    def invertir_columnas(self):
        """Por si un PDF trae las columnas costo/publico al reves de lo que dice su formato."""
        i = self._arch_actual
        if i is None:
            return messagebox.showinfo("Invertir", "Primero elige un archivo de la lista de arriba.", parent=self)
        n = 0
        for f in self.archivos[i]["filas"]:
            if f.get("costo") is not None and f.get("publico") is not None:
                f["costo"], f["publico"] = f["publico"], f["costo"]
                n += 1
        if not n:
            return messagebox.showinfo("Invertir", "Ese archivo no tiene productos con los dos precios.", parent=self)
        self.reanalizar()

    # -------------------------------------------------- combinar + comparar contra la base
    def _combinar(self):
        """
        Junta las filas de todos los PDFs. Si el mismo producto (misma clave) sale en dos PDFs distintos,
        se queda el del PDF con vigencia mas nueva (a igualdad, el cargado despues).
        Repetidos dentro del MISMO pdf se respetan (hay codigos que de verdad se repiten).
        """
        ganador = {}
        for i, a in enumerate(self.archivos):
            for f in a["filas"]:
                f["perfil"] = a["perfil"]           # la clave del producto incluye el formato
                k = catalogo.clave_fila(f)
                cand = (a["vigencia"] or "", i)
                if k not in ganador or cand > ganador[k]:
                    ganador[k] = cand
        self.filas_crudas, self._repetidos = [], 0
        for i, a in enumerate(self.archivos):
            for f in a["filas"]:
                if ganador[catalogo.clave_fila(f)][1] != i:
                    self._repetidos += 1
                    continue
                f["_arch"], f["archivo"], f["perfil"] = i, a["nombre"], a["perfil"]
                self.filas_crudas.append(f)

    def reanalizar(self):
        self._combinar()
        conn = db.conectar()
        try:
            self.filas = catalogo.analizar_importacion(conn, self.prov_id, self.filas_crudas)
        finally:
            conn.close()
        self._pintar()

    def _pintar(self):
        self.tree.delete(*self.tree.get_children())
        conteo = {}
        for i, f in enumerate(self.filas):
            conteo[f["estado"]] = conteo.get(f["estado"], 0) + 1
            if self.var_solo_cambios.get() and f["estado"] == "IGUAL":
                continue
            nombre = f["nombre"] + (f" · {f['presentacion']}" if f.get("presentacion") else "")
            antes = _m(f["costo_ant"]) if f["estado"] in ("SUBIO", "BAJO") else ""
            self.tree.insert("", "end", iid=str(i), tags=(f["estado"],),
                             values=(self.ESTADOS[f["estado"]], f.get("codigo") or "", nombre, _m(f["costo"]), _m(f["publico"]),
                                     antes, PERFILES[f["perfil"]]["nombre"]))
        self.lbl_resumen.config(text=f"{len(self.filas)} productos leídos de {len(self.archivos)} archivo(s):  {conteo.get('NUEVO', 0)} nuevos  ·  "
                                     f"{conteo.get('SUBIO', 0)} subieron  ·  {conteo.get('BAJO', 0)} bajaron  ·  "
                                     f"{conteo.get('IGUAL', 0)} sin cambio  ·  {conteo.get('SIN PRECIO', 0)} sin precio")
        avisos = []
        aprox = sum(1 for f in self.filas if f["aprox"])
        if aprox:
            avisos.append(f"{aprox} productos se emparejaron con uno existente por nombre muy parecido.")
        if self._repetidos:
            avisos.append(f"{self._repetidos} productos salían en más de un PDF; se usó el de la vigencia más nueva.")
        for a in self.archivos:                      # costo mayor al publico en casi todo el archivo = columnas al reves
            con = [f for f in a["filas"] if f.get("costo") is not None and f.get("publico") is not None]
            mal = sum(1 for f in con if f["costo"] > f["publico"])
            if con and mal / len(con) > 0.5:
                avisos.append(f"«{a['nombre']}»: {mal} de {len(con)} productos tienen COSTO mayor al precio público. "
                              "Probablemente las columnas vienen al revés: elige el archivo y usa «Invertir costo / público».")
        lector = [f"{a['nombre']}: {x}" for a in self.archivos for x in a["avisos"]]
        if lector:
            avisos.append("Avisos del lector: " + " | ".join(lector[:3]) + (" ..." if len(lector) > 3 else ""))
        self.lbl_avisos.config(text="⚠ " + "  ".join(avisos) if avisos else "")

    # -------------------------------------------------- edicion de filas
    def quitar(self):
        sel = [int(i) for i in self.tree.selection()]
        if not sel:
            return
        ids = {id(self.filas_crudas[i]) for i in sel}
        for a in self.archivos:
            a["filas"] = [f for f in a["filas"] if id(f) not in ids]
        self._refrescar_archivos(self._arch_actual)
        self.reanalizar()

    def editar_fila(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            return
        _FormFila(self, self.filas_crudas[int(sel[0])], self.reanalizar)

    # -------------------------------------------------- guardar
    def confirmar(self):
        self._guardar_vig()
        if not self.filas:
            return messagebox.showwarning("Aviso", "No hay productos para importar.", parent=self)
        for a in self.archivos:
            v = a["vigencia"]
            if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                return messagebox.showwarning("Vigencia", f"La vigencia de «{a['nombre']}» debe tener el formato AAAA-MM-DD "
                                                          "(ejemplo: 2026-01-01) o dejarse vacía.", parent=self)

        conn = db.conectar()
        # una lista más vieja que la ya cargada DE ESA MISMA MARCA/FORMATO (no se compara Arena contra Hill's)
        viejas = []
        for a in self.archivos:
            actual = catalogo.vigencia_actual(conn, self.prov_id, a["perfil"], [a["nombre"]])
            if a["vigencia"] and actual and a["vigencia"] < actual:
                viejas.append(f"• {a['nombre']}: {a['vigencia']}  (ya cargada: {actual})")
        if viejas:
            if not messagebox.askyesno("Lista más vieja",
                                       "Estos archivos son MÁS VIEJOS que lo que ya está cargado:\n\n" + "\n".join(viejas) +
                                       "\n\nSi continúas, esos precios regresarán a los de la lista vieja.\n\n¿Importar de todos modos?", parent=self):
                conn.close(); return
        if self.var_desc.get():
            ausentes = catalogo.contar_ausentes(conn, self.prov_id, self.filas)
            if ausentes > 0 and not messagebox.askyesno("Descontinuados",
                                                         f"Se marcarán {ausentes} productos como descontinuados (ya no aparecen en estos PDFs).\n¿Continuar?", parent=self):
                conn.close(); return

        for f in self.filas:                        # cada fila lleva la vigencia de SU archivo
            f["vigencia_fila"] = self.archivos[f["_arch"]]["vigencia"]
        cuenta = catalogo.aplicar_importacion(conn, self.prov_id, self.filas, self.archivos[0]["nombre"], self.archivos[0]["vigencia"],
                                              descontinuar=self.var_desc.get(), iva_forzado=self.IVA_OPC[self.cb_iva.get()])
        if len(self.archivos) == 1:                 # con un solo PDF queda vinculado para el botón «ABRIR PDF»
            conn.execute("UPDATE proveedores SET ruta_pdf=? WHERE id=?", (self.archivos[0]["ruta"], self.prov_id))
        conn.commit(); conn.close()

        msg = (f"Importación terminada ({len(self.archivos)} archivo(s)):\n\n• {cuenta['nuevos']} productos nuevos\n"
               f"• {cuenta['cambiaron']} con precio distinto\n• {cuenta['iguales']} sin cambio")
        if cuenta["descontinuados"]:
            msg += f"\n• {cuenta['descontinuados']} descontinuados"
        messagebox.showinfo("Listo", msg, parent=self)
        self.al_terminar()
        self.destroy()


# ------------------------------------------------------------------ ventanita para corregir una fila
class _FormFila(tk.Toplevel):
    """Ventanita para corregir una fila leída del PDF."""
    def __init__(self, padre, fila, al_guardar):
        super().__init__(padre)
        self.fila, self.al_guardar = fila, al_guardar
        self.title("Editar producto")
        self.configure(bg="white")
        self.transient(padre); self.resizable(False, False)
        self.entradas = {}
        for r, (clave, etiqueta, ancho) in enumerate([("codigo", "Código:", 20), ("nombre", "Producto:", 70),
                                                       ("costo", "Costo ($):", 14), ("publico", "P. público / lista ($):", 14)]):
            tk.Label(self, text=etiqueta, bg="white").grid(row=r, column=0, sticky="e", padx=(14, 8), pady=6)
            e = ttk.Entry(self, width=ancho); e.grid(row=r, column=1, sticky="w", padx=(0, 14), pady=6)
            v = fila.get(clave)
            e.insert(0, "" if v is None else str(v))
            self.entradas[clave] = e
        f_b = tk.Frame(self, bg="white"); f_b.grid(row=4, column=0, columnspan=2, sticky="e", padx=14, pady=(6, 14))
        _boton(f_b, "Cancelar", "#7f8c8d", self.destroy, suave=True).pack(side="left", padx=(0, 8))
        _boton(f_b, "Guardar", "#27ae60", self.guardar).pack(side="left")
        try:
            self.wait_visibility(); self.grab_set()
        except tk.TclError:
            pass

    def guardar(self):
        nums = {}
        for k in ("costo", "publico"):
            txt = self.entradas[k].get().replace("$", "").replace(",", "").strip()
            if txt == "":
                nums[k] = None
            else:
                try: nums[k] = float(txt)
                except ValueError:
                    return messagebox.showwarning("Error", "Los precios deben ser números (ejemplo: 1234.50).", parent=self)
        nombre = self.entradas["nombre"].get().strip()
        if not nombre:
            return messagebox.showwarning("Error", "El producto necesita un nombre.", parent=self)
        self.fila.update({"codigo": self.entradas["codigo"].get().strip(), "nombre": nombre, **nums})
        self.al_guardar()
        self.destroy()