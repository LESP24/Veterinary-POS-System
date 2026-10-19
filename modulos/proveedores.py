import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from datetime import datetime
import os
from database import db
import config
import catalogo
import sugerencias
from dialogo_importar import DialogoImportarVarios
from vista_catalogos import PanelCatalogo
from vista_comprar import PanelComprar
from vista_comparador import PanelComparador
from vista_inventario import PanelInventario


# ------------------------------------------------------------------ utilidades de formato
def _m(v):
    return "—" if v is None else f"${v:,.2f}"


def _fecha_corta(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y")
    except Exception:
        return iso or ""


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


# ------------------------------------------------------------------ pestaña principal
class PestanaProveedores(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)
        self.verificar_tablas()
        self.proveedor_seleccionado_id = None
        self.proveedor_seleccionado_nombre = ""
        self.setup_ui()
        self.cargar_proveedores()

    def verificar_tablas(self):
        # Aseguramos que las tablas existan para evitar errores
        conn = db.conectar()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS proveedores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE
            )
        """)
        # Agregamos la columna para guardar la ruta del PDF del proveedor sin borrar datos
        try:
            conn.execute("ALTER TABLE proveedores ADD COLUMN ruta_pdf TEXT")
        except:
            pass

        conn.execute("""
            CREATE TABLE IF NOT EXISTS notas_proveedores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                proveedor_id INTEGER,
                fecha TEXT,
                concepto TEXT,
                monto REAL,
                estado TEXT DEFAULT 'PENDIENTE',
                FOREIGN KEY(proveedor_id) REFERENCES proveedores(id)
            )
        """)
        conn.commit()
        catalogo.crear_tablas(conn)      # catálogo de precios + historial
        sugerencias.crear_tablas(conn)   # vínculo inventario <-> catálogo
        conn.close()

    def verificar_pin(self):
        pin = simpledialog.askstring("Seguridad", "Ingrese el PIN de Administrador:", show='*', parent=self)
        if not pin: return False
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave='pin_admin'")
        res = cursor.fetchone()
        conn.close()
        pin_real = res[0] if res else "1234"
        if pin == pin_real: return True
        else:
            messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.")
            return False

    # ============================================================ INTERFAZ
    def setup_ui(self):
        # --- PANEL IZQUIERDO (LISTA DE PROVEEDORES) ---
        f_izq = tk.Frame(self, bg="#F4F6F7", width=250)
        f_izq.pack(side="left", fill="y", padx=10, pady=10)
        f_izq.pack_propagate(False)

        tk.Label(f_izq, text="PROVEEDORES", font=("Segoe UI", 14, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(pady=10)

        cols_prov = ("ID", "PROVEEDOR")
        self.tree_prov = ttk.Treeview(f_izq, columns=cols_prov, show="headings")
        self.tree_prov.heading("ID", text="ID"); self.tree_prov.column("ID", width=40, anchor="center")
        self.tree_prov.heading("PROVEEDOR", text="PROVEEDOR"); self.tree_prov.column("PROVEEDOR", width=180, anchor="w")
        self.tree_prov.pack(fill="both", expand=True, pady=5)
        self.tree_prov.bind("<<TreeviewSelect>>", self.seleccionar_proveedor)

        tk.Button(f_izq, text="➕ AGREGAR PROVEEDOR", bg="#27ae60", fg="white", font=("Segoe UI", 10, "bold"), command=self.agregar_proveedor).pack(fill="x", pady=5)
        tk.Button(f_izq, text="🗑️ ELIMINAR PROVEEDOR", bg="#c0392b", fg="white", font=("Segoe UI", 10, "bold"), command=self.eliminar_proveedor).pack(fill="x", pady=5)

        # --- PANEL DERECHO (PESTAÑAS) ---
        f_der = tk.Frame(self, bg="#ecf0f1")
        f_der.pack(side="right", fill="both", expand=True, padx=10, pady=10)

        style = ttk.Style()
        style.configure("TNotebook.Tab", font=("Segoe UI", 10, "bold"))
        self.notebook = ttk.Notebook(f_der)
        self.notebook.pack(fill="both", expand=True)

        self._ui_lista_precios()
        self._ui_comprar()
        self._ui_comparador()
        self._ui_cuentas()
        self._ui_inventario()
        self.notebook.bind("<<NotebookTabChanged>>", self._al_cambiar_tab)

    # ------------------------------------------------------------ pestaña 1: lista de precios del proveedor
    def _ui_lista_precios(self):
        self.tab_precios = tk.Frame(self.notebook, bg="white")
        self.notebook.add(self.tab_precios, text=" 📄 LISTA DE PRECIOS ")
        # el diseño de esta pestaña vive en vista_catalogos.py (PanelCatalogo)
        self.panel_cat = PanelCatalogo(
            self.tab_precios,
            importar=self.importar_pdf,
            vaciar=self.vaciar_catalogo,
            abrir=self.abrir_pdf,
            vincular=self.adjuntar_pdf,
            historial=lambda tree: self.ver_historial(tree),
        )
        self.panel_cat.pack(fill="both", expand=True)
        self.tree_cat = self.panel_cat.tree

    # ------------------------------------------------------------ pestaña: qué comprar
    def _ui_comprar(self):
        self.tab_comprar = tk.Frame(self.notebook, bg="white")
        self.notebook.add(self.tab_comprar, text=" 🛒 QUÉ COMPRAR ")
        # el diseño y la lógica de esta pestaña viven en vista_comprar.py (PanelComprar)
        self.panel_comprar = PanelComprar(self.tab_comprar, verificar_pin=self.verificar_pin,
                                          al_cambiar_costo=self.cargar_datos_proveedor)
        self.panel_comprar.pack(fill="both", expand=True)

    def _al_cambiar_tab(self, event=None):
        try:
            tab = self.notebook.nametowidget(self.notebook.select())
            if tab is self.tab_comprar:
                self.cargar_comprar()
            elif tab is self.tab_inv:
                self.panel_inv.recargar()
        except Exception:
            pass

    def cargar_comprar(self):
        self.panel_comprar.cargar()


    # ------------------------------------------------------------ pestaña 2: comparador global
    def _ui_comparador(self):
        self.tab_comp = tk.Frame(self.notebook, bg="white")
        self.notebook.add(self.tab_comp, text=" 🔎 COMPARADOR / BUSCADOR ")
        # el diseño y la lógica de esta pestaña viven en vista_comparador.py (PanelComparador)
        self.panel_comp = PanelComparador(self.tab_comp, historial=lambda tree: self.ver_historial(tree))
        self.panel_comp.pack(fill="both", expand=True)
        self.tree_comp = self.panel_comp.tree

    # ------------------------------------------------------------ pestaña 3: cuentas y notas
    def _ui_cuentas(self):
        self.tab_cuentas = tk.Frame(self.notebook, bg="white")
        self.notebook.add(self.tab_cuentas, text=" 💰 CUENTAS Y NOTAS (DEBE / PAGADO) ")

        f_reg = tk.Frame(self.tab_cuentas, bg="#F4F6F7", pady=10, padx=10)
        f_reg.pack(fill="x")
        tk.Label(f_reg, text="📄 REGISTRAR NUEVA CUENTA / DEUDA", font=("Segoe UI", 11, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(anchor="w", pady=(0,10))

        f_reg_inputs = tk.Frame(f_reg, bg="#F4F6F7")
        f_reg_inputs.pack(fill="x")

        tk.Label(f_reg_inputs, text="Concepto / Factura:", bg="#F4F6F7", font=("Segoe UI", 10)).pack(side="left")
        self.e_concepto = ttk.Entry(f_reg_inputs, width=40, font=("Segoe UI", 10)); self.e_concepto.pack(side="left", padx=10)

        tk.Label(f_reg_inputs, text="Monto ($):", bg="#F4F6F7", font=("Segoe UI", 10)).pack(side="left")
        self.e_monto = ttk.Entry(f_reg_inputs, width=15, font=("Segoe UI", 10)); self.e_monto.pack(side="left", padx=10)

        tk.Button(f_reg_inputs, text="➕ REGISTRAR DEUDA", bg="#27ae60", fg="white", font=("Segoe UI", 9, "bold"), command=self.registrar_deuda).pack(side="left", padx=10)

        f_totales = tk.Frame(self.tab_cuentas, bg="white", pady=10)
        f_totales.pack(fill="x", padx=10)

        self.lbl_total_prov = tk.Label(f_totales, text="Total Pendiente con este Proveedor: $0.00", font=("Segoe UI", 12, "bold"), bg="white", fg="#c0392b")
        self.lbl_total_prov.pack(side="left")

        tk.Button(f_totales, text="🗑️ ELIMINAR NOTA", bg="#e74c3c", fg="white", font=("Segoe UI", 9, "bold"), command=self.eliminar_nota).pack(side="right", padx=5)
        tk.Button(f_totales, text="💵 REGISTRAR ABONO", bg="#8e44ad", fg="white", font=("Segoe UI", 9, "bold"), command=self.registrar_abono_proveedor).pack(side="right", padx=5)
        tk.Button(f_totales, text="☑ MARCAR COMO PAGADO", bg="#2980b9", fg="white", font=("Segoe UI", 9, "bold"), command=self.liquidar_nota).pack(side="right", padx=5)

        cols_notas = ("ID", "FECHA", "CONCEPTO / DETALLE DE LA CUENTA", "MONTO", "ESTADO")
        self.tree_notas = ttk.Treeview(self.tab_cuentas, columns=cols_notas, show="headings", style="Premium.Treeview")
        for c, w in zip(cols_notas, [40, 100, 350, 100, 100]):
            self.tree_notas.heading(c, text=c); self.tree_notas.column(c, width=w, anchor="center" if w<200 else "w")
        self.tree_notas.pack(fill="both", expand=True, padx=10, pady=5)

        self.tree_notas.tag_configure("PENDIENTE", background="#fadbd8", foreground="#78281f")
        self.tree_notas.tag_configure("PAGADO", background="#d5f5e3", foreground="#145a32")

    # ------------------------------------------------------------ pestaña 4: inventario asociado
    def _ui_inventario(self):
        self.tab_inv = tk.Frame(self.notebook, bg="white")
        self.notebook.add(self.tab_inv, text=" 📦 INVENTARIO ASOCIADO ")
        # el diseño y la lógica de esta pestaña viven en vista_inventario.py (PanelInventario)
        self.panel_inv = PanelInventario(self.tab_inv)
        self.panel_inv.pack(fill="both", expand=True)

    # ============================================================ LÓGICA DE PDF
    def adjuntar_pdf(self):
        if not self.proveedor_seleccionado_id:
            return messagebox.showwarning("Aviso", "Seleccione un proveedor de la lista de la izquierda primero.")

        ruta = filedialog.askopenfilename(title="Seleccionar Lista de Precios en PDF", filetypes=[("Archivos PDF", "*.pdf")])
        if ruta:
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("UPDATE proveedores SET ruta_pdf=? WHERE id=?", (ruta, self.proveedor_seleccionado_id))
            conn.commit(); conn.close()
            messagebox.showinfo("Éxito", "El PDF ha sido vinculado correctamente a este proveedor.")

    def abrir_pdf(self):
        if not self.proveedor_seleccionado_id:
            return messagebox.showwarning("Aviso", "Seleccione un proveedor primero.")

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT ruta_pdf FROM proveedores WHERE id=?", (self.proveedor_seleccionado_id,))
        res = cursor.fetchone()
        conn.close()

        if res and res[0] and os.path.exists(res[0]):
            os.startfile(res[0])
        else:
            messagebox.showwarning("No encontrado", "No se encontró ningún archivo asociado.\n\nPosibles causas:\n1. Aún no has vinculado un PDF.\n2. El archivo PDF fue movido a otra carpeta o eliminado de tu computadora.")

    def importar_pdf(self):
        """Elige UNO O VARIOS PDFs (Ctrl/Shift + clic) y los revisa juntos en una sola ventana."""
        if not self.proveedor_seleccionado_id:
            return messagebox.showwarning("Aviso", "Seleccione primero el proveedor al que pertenece la lista.")
        rutas = filedialog.askopenfilenames(title="Seleccionar listas de precios (PDF): puedes elegir varias",
                                            filetypes=[("Archivos PDF", "*.pdf")])
        if not rutas:
            return
        DialogoImportarVarios(self, list(self.tk.splitlist(rutas)), self.proveedor_seleccionado_id,
                              self.proveedor_seleccionado_nombre, self.al_importar)

    def vaciar_catalogo(self):
        """Borra SOLO los precios importados de este proveedor (no toca inventario, ventas ni cuentas) para volver a cargar limpio."""
        if not self.proveedor_seleccionado_id:
            return messagebox.showwarning("Aviso", "Seleccione un proveedor primero.")
        if not messagebox.askyesno("Vaciar catálogo",
                                   f"Se borrarán TODOS los precios importados de {self.proveedor_seleccionado_nombre} y su historial de cambios.\n\n"
                                   "No se toca el inventario, las ventas ni las cuentas.\nDespués puedes volver a importar los PDFs.\n\n¿Continuar?"):
            return
        if not self.verificar_pin():
            return
        pid = self.proveedor_seleccionado_id
        conn = db.conectar()
        sub = "(SELECT id FROM precios_proveedor WHERE proveedor_id=?)"
        conn.execute(f"DELETE FROM historial_precios WHERE precio_id IN {sub}", (pid,))
        conn.execute(f"DELETE FROM vinculo_inventario WHERE precio_id IN {sub}", (pid,))
        conn.execute("DELETE FROM precios_proveedor WHERE proveedor_id=?", (pid,))
        conn.commit(); conn.close()
        self.al_importar()

    def al_importar(self):
        self.cargar_catalogo()
        self.cargar_comparador()
        self.cargar_comprar()

    # ============================================================ CATÁLOGO DEL PROVEEDOR
    def cargar_catalogo(self):
        # el panel lee la base de datos y se dibuja solo (ver vista_catalogos.py)
        self.panel_cat.cargar(self.proveedor_seleccionado_id, self.proveedor_seleccionado_nombre)

    # ============================================================ COMPARADOR GLOBAL
    def cargar_comparador(self):
        self.panel_comp.refrescar()

    def ver_historial(self, tree):
        sel = tree.selection()
        if not sel:
            return messagebox.showinfo("Historial", "Selecciona un producto primero.")
        pid = int(sel[0])
        conn = db.conectar()
        filas = catalogo.historial(conn, pid)
        conn.close()
        top = tk.Toplevel(self)
        top.title("Historial de precios")
        top.geometry("620x320")
        tk.Label(top, text=tree.set(sel[0], "Prod"), font=("Segoe UI", 11, "bold"), wraplength=580, justify="left").pack(anchor="w", padx=10, pady=8)
        cols = ("Fecha", "Vig", "Costo", "Pub", "Arch")
        t = ttk.Treeview(top, columns=cols, show="headings")
        for c, txt, w in zip(cols, ["IMPORTADO", "VIGENCIA", "COSTO", "P. PÚBLICO", "ARCHIVO"], [110, 90, 90, 100, 200]):
            t.heading(c, text=txt); t.column(c, width=w, anchor="w")
        for f, vig, costo, pub, arch in filas:
            t.insert("", "end", values=(_fecha_corta(f), vig or "s/f", _m(costo), _m(pub), arch or ""))
        t.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    # ============================================================ LÓGICA PROVEEDORES
    def cargar_proveedores(self):
        self.tree_prov.delete(*self.tree_prov.get_children())
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT id, nombre FROM proveedores ORDER BY nombre ASC")
        for r in cursor.fetchall(): self.tree_prov.insert("", "end", values=r)
        conn.close()

    def agregar_proveedor(self):
        nom = simpledialog.askstring("Nuevo Proveedor", "Nombre del Laboratorio o Proveedor:", parent=self)
        if nom:
            try:
                conn = db.conectar(); cursor = conn.cursor()
                cursor.execute("INSERT INTO proveedores (nombre) VALUES (?)", (nom.upper(),))
                conn.commit(); conn.close()
                self.cargar_proveedores()
            except: messagebox.showerror("Error", "El proveedor ya existe.")

    def eliminar_proveedor(self):
        sel = self.tree_prov.selection()
        if not sel: return
        pid = self.tree_prov.item(sel[0])["values"][0]
        if not self.verificar_pin(): return
        if messagebox.askyesno("Borrar", "Se eliminará el proveedor, su catálogo de precios y su historial de cuentas. ¿Continuar?"):
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("DELETE FROM historial_precios WHERE precio_id IN (SELECT id FROM precios_proveedor WHERE proveedor_id=?)", (pid,))
            cursor.execute("DELETE FROM vinculo_inventario WHERE precio_id IN (SELECT id FROM precios_proveedor WHERE proveedor_id=?)", (pid,))
            cursor.execute("DELETE FROM precios_proveedor WHERE proveedor_id=?", (pid,))
            cursor.execute("DELETE FROM notas_proveedores WHERE proveedor_id=?", (pid,))
            cursor.execute("DELETE FROM proveedores WHERE id=?", (pid,))
            conn.commit(); conn.close()
            self.cargar_proveedores(); self.proveedor_seleccionado_id = None; self.cargar_datos_proveedor()
            self.cargar_comparador()

    def seleccionar_proveedor(self, event):
        sel = self.tree_prov.selection()
        if sel:
            self.proveedor_seleccionado_id = self.tree_prov.item(sel[0])["values"][0]
            self.proveedor_seleccionado_nombre = self.tree_prov.item(sel[0])["values"][1]
            self.cargar_datos_proveedor()

    def cargar_datos_proveedor(self):
        self.tree_notas.delete(*self.tree_notas.get_children())
        self.panel_inv.cargar(self.proveedor_seleccionado_id, self.proveedor_seleccionado_nombre)
        self.cargar_catalogo()
        if not self.proveedor_seleccionado_id:
            self.lbl_total_prov.config(text="Total Pendiente con este Proveedor: $0.00")
            return

        conn = db.conectar(); cursor = conn.cursor()

        cursor.execute("SELECT id, fecha, concepto, monto, estado FROM notas_proveedores WHERE proveedor_id=? ORDER BY id DESC", (self.proveedor_seleccionado_id,))
        total_deuda = 0
        for r in cursor.fetchall():
            if r[4] == "PENDIENTE": total_deuda += float(r[3])
            self.tree_notas.insert("", "end", values=(r[0], r[1], r[2], f"${r[3]:,.2f}", r[4]), tags=(r[4],))

        self.lbl_total_prov.config(text=f"Total Pendiente con {self.proveedor_seleccionado_nombre}: ${total_deuda:,.2f}")
        conn.close()

    # ============================================================ LÓGICA DE CUENTAS Y ABONOS
    def registrar_deuda(self):
        if not self.proveedor_seleccionado_id: return messagebox.showwarning("Aviso", "Seleccione un proveedor primero.")
        conc = self.e_concepto.get().strip()
        try: monto = float(self.e_monto.get())
        except: return messagebox.showwarning("Error", "El monto debe ser un número válido.")

        if not conc or monto <= 0: return

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("INSERT INTO notas_proveedores (proveedor_id, fecha, concepto, monto, estado) VALUES (?,?,?,?,?)",
                       (self.proveedor_seleccionado_id, datetime.now().strftime("%d/%m/%Y"), conc.upper(), monto, "PENDIENTE"))
        conn.commit(); conn.close()

        self.e_concepto.delete(0, tk.END); self.e_monto.delete(0, tk.END)
        self.cargar_datos_proveedor()

    def registrar_abono_proveedor(self):
        sel = self.tree_notas.selection()
        if not sel: return messagebox.showwarning("Aviso", "Seleccione una cuenta PENDIENTE de la lista.")

        vals = self.tree_notas.item(sel[0])["values"]
        nid, estado = vals[0], vals[4]
        deuda = float(vals[3].replace('$', '').replace(',', ''))

        if estado == "PAGADO" or deuda <= 0:
            return messagebox.showinfo("Info", "Esta cuenta ya está liquidada completamente.")

        abono = simpledialog.askfloat("Abono a Proveedor", f"Deuda actual de la nota: ${deuda:,.2f}\n\n¿Cuánto dinero está entregando (abonando) al proveedor?", minvalue=1, maxvalue=deuda, parent=self)
        if not abono: return

        origen_caja = messagebox.askyesno("Origen de los fondos", f"¿Los ${abono:,.2f} se están tomando físicamente de la CAJA DE LA CLÍNICA?\n\n(Diga 'NO' si se pagó con dinero de otros negocios o cuenta personal externa).", parent=self)

        if origen_caja:
            if not self.verificar_pin(): return

        nueva_deuda = deuda - abono
        nuevo_estado = 'PAGADO' if nueva_deuda <= 0 else 'PENDIENTE'
        fecha_hoy = datetime.now().strftime("%d/%m/%y")

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("UPDATE notas_proveedores SET monto=?, estado=?, concepto = concepto || ? WHERE id=?",
                       (nueva_deuda, nuevo_estado, f" | Abono ${abono:,.2f} ({fecha_hoy})", nid))

        if origen_caja:
            motivo_retiro = f"ABONO PROVEEDOR: {self.proveedor_seleccionado_nombre} (Nota #{nid})"
            cursor.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)",
                           (datetime.now().isoformat(), "RETIRO", motivo_retiro, abono))
            msg_final = f"Abono de ${abono:,.2f} aplicado.\n\nSe ha registrado un RETIRO en la caja de Finanzas de la clínica."
        else:
            msg_final = f"Abono de ${abono:,.2f} aplicado a la deuda.\n\n(Como se pagó con fondos externos, la caja de la veterinaria quedó intacta)."

        conn.commit(); conn.close()

        messagebox.showinfo("Éxito", msg_final)
        self.cargar_datos_proveedor()

    def liquidar_nota(self):
        sel = self.tree_notas.selection()
        if not sel: return
        nid = self.tree_notas.item(sel[0])["values"][0]
        if messagebox.askyesno("Liquidar", "¿Marcar esta cuenta como PAGADA sin registrar retiro de caja?\n(Útil si se pagó desde cuenta de banco personal y no de caja física)"):
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("UPDATE notas_proveedores SET estado='PAGADO' WHERE id=?", (nid,))
            conn.commit(); conn.close()
            self.cargar_datos_proveedor()

    def eliminar_nota(self):
        sel = self.tree_notas.selection()
        if not sel: return
        nid = self.tree_notas.item(sel[0])["values"][0]
        if not self.verificar_pin(): return
        if messagebox.askyesno("Borrar", "¿Eliminar este registro de deuda?"):
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("DELETE FROM notas_proveedores WHERE id=?", (nid,))
            conn.commit(); conn.close()
            self.cargar_datos_proveedor()