import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from datetime import datetime
from database import db
import config
import os
from modulos import impresion
import webbrowser
from urllib.parse import quote

class PestanaCaja(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)
        self.venta_items = []
        self.ultimo_ticket = None 
        self._migrar_bd()
        self.setup_ui()
        # Al abrir el programa, si hoy todavía no hay fondo de caja, se pregunta.
        self.after(600, self.verificar_fondo_inicial)

    def _migrar_bd(self):
        conn = db.conectar(); cursor = conn.cursor()
        try:
            cursor.execute("ALTER TABLE detalle_venta ADD COLUMN descripcion TEXT")
            conn.commit()
        except Exception:
            pass  
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS abonos_clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nota_id INTEGER,
                fecha TEXT,
                monto REAL,
                cajero TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS deudas_empleados (
                id INTEGER PRIMARY KEY AUTOINCREMENT, empleado TEXT, fecha TEXT,
                concepto TEXT, monto REAL, estado TEXT DEFAULT 'PENDIENTE'
            )
        """)
        conn.commit()
        conn.close()

    # =========================================================
    # CONFIGURACIÓN, PINES Y FONDO INICIAL
    # =========================================================
    def _leer_config(self, clave, defecto):
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave=?", (clave,))
        res = cursor.fetchone()
        conn.close()
        return str(res[0]) if res and res[0] is not None else defecto

    def verificar_pin(self):
        """PIN de ADMINISTRADOR (cancelaciones completas, etc.)."""
        pin = simpledialog.askstring("Seguridad", "Ingrese el PIN de Administrador:", show='*', parent=self)
        if not pin: return False
        pin_real = self._leer_config('pin_admin', "1234")
        if pin == pin_real: return True
        else:
            messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.")
            return False

    def verificar_pin_empleado(self, parent=None):
        """
        PIN de EMPLEADO: se usa para fiar, abonos y cancelaciones operativas.
        Se guarda en configuracion con la clave 'pin_devolucion' (la que escribe la pestaña Configuracion; por defecto 0000).
        El PIN de administrador también se acepta, por si el dueño autoriza.
        """
        parent = parent or self
        pin = simpledialog.askstring("Autorización", "Ingrese el PIN de Empleado:", show='*', parent=parent)
        if pin is None or not pin.strip(): return False
        pin = pin.strip()
        pin_emp = self._leer_config('pin_devolucion', self._leer_config('pin_empleado', "0000"))
        if pin in (pin_emp, self._leer_config('pin_admin', "1234")):
            return True
        messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.", parent=parent)
        return False

    def elegir_empleado(self, parent):
        """Ventanita para elegir a qué empleado se le carga la compra."""
        empleados = [e for e in config.LISTA_VENDEDORES if e.upper() not in ["BARAQUIEL", "ADMIN", "GRAL"]]
        if not empleados:
            messagebox.showwarning("Aviso", "No hay empleados registrados en la configuración.", parent=parent)
            return None
        win = tk.Toplevel(parent)
        win.title("Cuenta de Empleado"); win.geometry("320x170"); win.configure(bg="#F4F6F7")
        win.transient(parent); win.grab_set()
        tk.Label(win, text="¿A qué empleado se le carga?", font=("Segoe UI", 11, "bold"), bg="#F4F6F7").pack(pady=(15, 5))
        combo = ttk.Combobox(win, values=empleados, state="readonly", font=("Segoe UI", 11))
        combo.set(empleados[0]); combo.pack(fill="x", padx=25, pady=5)
        resultado = {"emp": None}
        def aceptar():
            resultado["emp"] = combo.get(); win.destroy()
        tk.Button(win, text="✅ Continuar", bg="#27ae60", fg="white", font=("Segoe UI", 10, "bold"), command=aceptar).pack(fill="x", padx=25, pady=10)
        win.wait_window()
        return resultado["emp"]

    def calcular_precio_socio(self):
        """
        Devuelve (items_con_precio_socio, nombres_sin_precio_socio) SIN modificar el carrito.
        Productos -> precio_mayoreo (el precio 2 / socio). Servicios -> se quedan como se capturaron.
        """
        conn = db.conectar(); cursor = conn.cursor()
        nuevos = []; sin_precio = []
        for it in self.venta_items:
            nuevo = dict(it)
            if not str(it["codigo"]).startswith("SERV_"):
                cursor.execute("SELECT precio_mayoreo FROM productos WHERE codigo=?", (it["codigo"],))
                r = cursor.fetchone()
                if r and r[0]: nuevo["precio"] = float(r[0])
                else: sin_precio.append(it["nombre"])
                nuevo["subtotal"] = nuevo["precio"] * nuevo["cantidad"]
            nuevos.append(nuevo)
        conn.close()
        return nuevos, sin_precio

    def _anular_deudas_de_venta(self, cursor, venta_id):
        """Al cancelar una venta, quita las deudas PENDIENTES que esa venta generó (clientes y empleados)."""
        cursor.execute("SELECT folio FROM ventas WHERE id=?", (venta_id,))
        r = cursor.fetchone()
        if not r or not r[0]: return
        folio = r[0]
        cursor.execute("DELETE FROM notas_clientes WHERE estado='PENDIENTE' AND concepto LIKE ?", (f"%Ticket {folio}",))
        cursor.execute("DELETE FROM deudas_empleados WHERE estado='PENDIENTE' AND concepto LIKE ?", (f"TICKET {folio}:%",))

    def verificar_fondo_inicial(self):
        """Si hoy no se ha registrado el fondo de caja, lo pregunta al abrir el programa."""
        hoy = datetime.now().strftime("%Y-%m-%d")
        clave = f"fondo_{hoy}"

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave=?", (clave,))
        if cursor.fetchone():
            conn.close()
            return  # Ya se registró el fondo de hoy

        # Sugerir el último fondo registrado (o $500 si es la primera vez)
        cursor.execute("SELECT valor FROM configuracion WHERE clave LIKE 'fondo_%' ORDER BY clave DESC LIMIT 1")
        ult = cursor.fetchone()
        conn.close()
        try: sugerido = float(ult[0]) if ult else 500.00
        except Exception: sugerido = 500.00

        fecha_mx = datetime.now().strftime("%d/%m/%Y")
        fondo = simpledialog.askfloat(
            "Apertura de Caja",
            f"☀️ Apertura de caja del {fecha_mx}\n\n¿Con cuánto efectivo inicia la caja hoy?",
            initialvalue=sugerido, minvalue=0, parent=self.winfo_toplevel()
        )

        if fondo is None:
            messagebox.showwarning(
                "Fondo sin registrar",
                "No se registró el fondo inicial de hoy.\nSe volverá a preguntar la próxima vez que abra el programa.",
                parent=self.winfo_toplevel()
            )
            return

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("INSERT INTO configuracion (clave, valor) VALUES (?, ?)", (clave, fondo))
        conn.commit(); conn.close()

    def setup_ui(self):
        # ================= 1. DIVISIÓN PRINCIPAL =================
        f_superior = tk.Frame(self, bg=config.COLOR_FONDO)
        f_superior.pack(fill="both", expand=True, padx=10, pady=(10, 0))

        # --- PANEL DERECHO (Solo Info de Cobro y Servicios) ---
        f_der = tk.Frame(f_superior, bg="#ecf0f1", width=420, highlightbackground="#bdc3c7", highlightthickness=1)
        f_der.pack(side="right", fill="y")
        f_der.pack_propagate(False)

        # --- PANEL IZQUIERDO (Buscador y Carrito) ---
        f_izq = tk.Frame(f_superior, bg="#F4F6F7")
        f_izq.pack(side="left", fill="both", expand=True, padx=(0, 10))

        # Buscador superior
        tk.Label(f_izq, text="Código/Nombre del Producto:", font=("Segoe UI", 13, "bold"), bg="#F4F6F7", fg="#2c3e50").pack(anchor="w")
        self.barcode_entry = tk.Entry(f_izq, font=("Arial", 24), bd=2, relief="groove")
        self.barcode_entry.pack(fill="x", pady=5, ipady=6)
        self.barcode_entry.bind("<KeyRelease>", self.buscar_producto_evento)
        self.barcode_entry.bind("<Return>", self.agregar_producto_directo)
        self.barcode_entry.focus()

        # Tabla de autocompletado rápido
        self.tree_busqueda = ttk.Treeview(f_izq, columns=("Cod", "Nom", "Pre", "Stk"), show="headings", style="Caja.Treeview", height=4)
        self.tree_busqueda.heading("Cod", text="CÓDIGO"); self.tree_busqueda.column("Cod", width=110, anchor="center")
        self.tree_busqueda.heading("Nom", text="NOMBRE DEL PRODUCTO"); self.tree_busqueda.column("Nom", width=520)
        self.tree_busqueda.heading("Pre", text="PRECIO"); self.tree_busqueda.column("Pre", width=110, anchor="center")
        self.tree_busqueda.heading("Stk", text="STOCK"); self.tree_busqueda.column("Stk", width=80, anchor="center")
        self.tree_busqueda.pack(fill="x", pady=(0, 10))
        self.tree_busqueda.bind("<Double-1>", self.agregar_desde_busqueda)

        # Carrito de Compras
        tk.Label(f_izq, text="🛒 VENTA ACTUAL:", font=("Segoe UI", 13, "bold"), bg="#F4F6F7", fg="#2c3e50").pack(anchor="w")
        self.tree_venta = ttk.Treeview(f_izq, columns=("Desc", "Cant", "Pre", "Imp"), show="headings", style="Caja.Treeview", height=4)
        self.tree_venta.heading("Desc", text="PRODUCTO / SERVICIO"); self.tree_venta.column("Desc", width=480)
        self.tree_venta.heading("Cant", text="CANT."); self.tree_venta.column("Cant", width=90, anchor="center")
        self.tree_venta.heading("Pre", text="PRECIO U."); self.tree_venta.column("Pre", width=130, anchor="center")
        self.tree_venta.heading("Imp", text="IMPORTE"); self.tree_venta.column("Imp", width=140, anchor="e")
        self.tree_venta.pack(fill="both", expand=True)

        # --- Llenado del Panel Derecho ---
        tk.Label(f_der, text="TOTAL A PAGAR", font=("Segoe UI", 16, "bold"), bg="#ecf0f1", fg="#7f8c8d").pack(pady=(25, 0))
        self.total_label = tk.Label(f_der, text="$0.00", font=("Arial", 56, "bold"), bg="#ecf0f1", fg="#27ae60")
        self.total_label.pack(fill="x", padx=10, pady=(0, 20))
        
        tk.Label(f_der, text="Atiende:", font=("Segoe UI", 12, "bold"), bg="#ecf0f1").pack(pady=(5, 0))
        self.combo_medico = ttk.Combobox(f_der, values=config.LISTA_VENDEDORES, font=("Segoe UI", 13), state="readonly")
        self.combo_medico.set(config.LISTA_VENDEDORES[0])
        self.combo_medico.pack(fill="x", padx=25, pady=(0, 15))
        
        self.tipo_precio = tk.StringVar(value="Público")
        f_radios = tk.Frame(f_der, bg="#ecf0f1")
        f_radios.pack(pady=5)
        tk.Radiobutton(f_radios, text="Público", variable=self.tipo_precio, value="Público", bg="#ecf0f1", font=("Segoe UI", 12, "bold")).pack(side="left", padx=10)
        tk.Radiobutton(f_radios, text="Colega", variable=self.tipo_precio, value="Mayoreo", bg="#ecf0f1", font=("Segoe UI", 12, "bold")).pack(side="left", padx=10)
        
        lf_servicios = tk.LabelFrame(f_der, text="🛠️ SERVICIOS MÉDICOS RÁPIDOS", bg="#ecf0f1", font=("Segoe UI", 11, "bold"), padx=10, pady=10)
        lf_servicios.pack(fill="x", padx=15, pady=20)
        tk.Button(lf_servicios, text="✂️ ESTÉTICA CANINA", bg="#8e44ad", fg="white", font=("Segoe UI", 11, "bold"), command=self.abrir_menu_estetica).pack(fill="x", pady=5, ipady=8)
        tk.Button(lf_servicios, text="🩺 COBRAR CONSULTA", bg="#2980b9", fg="white", font=("Segoe UI", 11, "bold"), command=lambda: self.agregar_servicio_rapido("CONSULTA MÉDICA", "SERV_CONSULTA")).pack(fill="x", pady=5, ipady=8)
        tk.Button(lf_servicios, text="✨ OTRO SERVICIO", bg="#7f8c8d", fg="white", font=("Segoe UI", 11, "bold"), command=self.agregar_servicio_personalizado).pack(fill="x", pady=5, ipady=8)

        # ================= 2. BARRA INFERIOR MAESTRA (Diseño Limpio) =================
        f_footer = tk.Frame(self, bg="#d5d8dc", bd=1, relief="solid")
        f_footer.pack(side="bottom", fill="x", padx=10, pady=10)

        # Fila 1: Contador y atajos rápidos
        f_foot_top = tk.Frame(f_footer, bg="#d5d8dc")
        f_foot_top.pack(fill="x", padx=10, pady=5)
        
        self.lbl_status_prods = tk.Label(f_foot_top, text="0 Productos en la venta actual.", bg="#d5d8dc", fg="#2c3e50", font=("Segoe UI", 11, "bold"))
        self.lbl_status_prods.pack(side="left")
        
        f_atajos = tk.Frame(f_foot_top, bg="#d5d8dc")
        f_atajos.pack(side="right")
        tk.Button(f_atajos, text="[DEL] Borrar Art.", bg="#bdc3c7", font=("Segoe UI", 10, "bold"), relief="flat", command=self.quitar_producto_carrito).pack(side="left", padx=3)
        tk.Button(f_atajos, text="[F10] Buscar", bg="#bdc3c7", font=("Segoe UI", 10, "bold"), relief="flat", command=lambda: self.barcode_entry.focus()).pack(side="left", padx=3)
        tk.Button(f_atajos, text="[F5] Retiro Caja", bg="#bdc3c7", font=("Segoe UI", 10, "bold"), relief="flat", command=self.retiro_dinero).pack(side="left", padx=3)

        tk.Frame(f_footer, bg="#a6acaf", height=1).pack(fill="x", padx=5) # Línea divisoria

        # Fila 2: Información de última venta y acciones principales
        f_foot_bot = tk.Frame(f_footer, bg="#ecf0f1")
        f_foot_bot.pack(fill="x")

        f_ultima_venta = tk.Frame(f_foot_bot, bg="#ecf0f1", pady=10, padx=10)
        f_ultima_venta.pack(side="left")
        
        tk.Label(f_ultima_venta, text="Última Venta:", font=("Segoe UI", 11, "bold"), bg="#ecf0f1", fg="#7f8c8d").pack(side="left", padx=(0, 5))
        self.lbl_ultimo_total = tk.Label(f_ultima_venta, text="Total: $0.00", font=("Segoe UI", 12, "bold"), bg="#ecf0f1", fg="#2c3e50")
        self.lbl_ultimo_total.pack(side="left", padx=5)
        self.lbl_ultimo_pago = tk.Label(f_ultima_venta, text="Pagó Con: $0.00", font=("Segoe UI", 12, "bold"), bg="#ecf0f1", fg="#2980b9")
        self.lbl_ultimo_pago.pack(side="left", padx=5)
        self.lbl_ultimo_cambio = tk.Label(f_ultima_venta, text="Cambio: $0.00", font=("Segoe UI", 12, "bold"), bg="#ecf0f1", fg="#27ae60")
        self.lbl_ultimo_cambio.pack(side="left", padx=5)

        # Botones de Acción Derecha
        f_acciones_der = tk.Frame(f_foot_bot, bg="#ecf0f1")
        f_acciones_der.pack(side="right")
        
        tk.Button(f_acciones_der, text="Reimprimir", bg="#f39c12", fg="white", font=("Segoe UI", 11, "bold"), command=self.reimprimir_ultimo, width=11).pack(side="left", padx=2, fill="y", pady=5)
        tk.Button(f_acciones_der, text="Ventas del Día", bg="#34495e", fg="white", font=("Segoe UI", 11, "bold"), command=self.abrir_ventas_del_dia, width=13).pack(side="left", padx=2, fill="y", pady=5)
        tk.Button(f_acciones_der, text="📒 Cuentas x Cobrar", bg="#16a085", fg="white", font=("Segoe UI", 11, "bold"), command=self.abrir_cuentas_cobrar, width=17).pack(side="left", padx=2, fill="y", pady=5)
        tk.Button(f_acciones_der, text="F12 - COBRAR", bg="#27ae60", fg="white", font=("Segoe UI", 16, "bold"), command=self.abrir_ventana_cobro, padx=15).pack(side="left", fill="y")

        # ================= ATAJOS DE TECLADO =================
        self.bind_all("<F12>", self.abrir_ventana_cobro)
        self.bind_all("<F10>", lambda e: self.barcode_entry.focus())
        self.bind_all("<F5>", lambda e: self.retiro_dinero())
        self.tree_venta.bind("<Delete>", lambda e: self.quitar_producto_carrito())

    def abrir_menu_estetica(self):
        top = tk.Toplevel(self)
        top.title("Estética Canina y Servicios de Baño")
        top.geometry("300x350")
        top.configure(bg="#F4F6F7")
        top.grab_set()
        
        tk.Label(top, text="SELECCIONE EL SERVICIO:", font=("Segoe UI", 11, "bold"), bg="#F4F6F7").pack(pady=10)
        servicios_estetica = ["Baño Simple", "Baño Medicado", "Corte y Baño", "Corte de Uñas", "Limpieza de Oídos", "Aseo Glándulas Anales"]
        for serv in servicios_estetica:
            tk.Button(top, text=f"🫧 {serv}", bg="#34495e", fg="white", font=("Segoe UI", 10, "bold"), 
                      command=lambda s=serv: [self.agregar_servicio_rapido(s, "SERV_ESTETICA"), top.destroy()]).pack(fill="x", padx=20, pady=5)

    def agregar_servicio_rapido(self, nombre_servicio, codigo_base):
        precio = simpledialog.askfloat("Costo del Servicio", f"Ingrese el costo para [{nombre_servicio}]:", minvalue=0, parent=self)
        if precio is None: return 
        codigo_unico = f"{codigo_base}_{int(datetime.now().timestamp())}_{len(self.venta_items)}"
        self.venta_items.append({"codigo": codigo_unico, "nombre": nombre_servicio.upper(), "cantidad": 1, "precio": precio, "subtotal": precio})
        self.actualizar_carrito()
        self.barcode_entry.focus()

    def agregar_servicio_personalizado(self):
        nombre = simpledialog.askstring("Descripción", "Escriba el nombre del servicio:", parent=self)
        if not nombre: return
        precio = simpledialog.askfloat("Costo del Servicio", f"Ingrese el costo para [{nombre.upper()}]:", minvalue=0, parent=self)
        if precio is None: return
        codigo_unico = f"SERV_VARIOS_{int(datetime.now().timestamp())}_{len(self.venta_items)}"
        self.venta_items.append({"codigo": codigo_unico, "nombre": nombre.upper(), "cantidad": 1, "precio": precio, "subtotal": precio})
        self.actualizar_carrito()
        self.barcode_entry.focus()

    def buscar_producto_evento(self, event):
        q = self.barcode_entry.get().strip()
        self.tree_busqueda.delete(*self.tree_busqueda.get_children())
        if not q: return
        p = "precio_mayoreo" if self.tipo_precio.get() == "Mayoreo" else "precio_publico"
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute(f"SELECT p.codigo, p.nombre, p.{p}, SUM(IFNULL(l.cantidad, 0)) FROM productos p LEFT JOIN lotes l ON p.codigo = l.codigo_producto WHERE p.nombre LIKE ? OR p.codigo LIKE ? GROUP BY p.codigo LIMIT 15", (f"%{q}%", f"%{q}%"))
        for r in cursor.fetchall(): self.tree_busqueda.insert("", "end", values=(r[0], r[1], f"${r[2]:.2f}", r[3] or 0))
        conn.close() 
        
    def agregar_desde_busqueda(self, event):
        sel = self.tree_busqueda.selection()
        if sel: 
            self.procesar_agregar(str(self.tree_busqueda.item(sel[0])["values"][0]))
            self.barcode_entry.delete(0, tk.END)
            self.tree_busqueda.delete(*self.tree_busqueda.get_children())

    def agregar_producto_directo(self, event):
        self.procesar_agregar(self.barcode_entry.get().strip())
        self.barcode_entry.delete(0, tk.END)
        self.tree_busqueda.delete(*self.tree_busqueda.get_children())

    def procesar_agregar(self, codigo):
        if not codigo: return
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT nombre, precio_publico, precio_mayoreo FROM productos WHERE codigo=?", (codigo,))
        prod = cursor.fetchone()
        if not prod: 
            conn.close(); return messagebox.showerror("Error", "El producto no existe.")
            
        cursor.execute("SELECT SUM(cantidad) FROM lotes WHERE codigo_producto=?", (codigo,))
        stock = cursor.fetchone()[0] or 0
        conn.close()
        
        cant_carro = sum(i["cantidad"] for i in self.venta_items if i["codigo"] == codigo)
        if cant_carro + 1 > stock: return messagebox.showwarning("Stock Insuficiente", f"Solo quedan {stock} disponibles.")
        
        precio = prod[2] if self.tipo_precio.get() == "Mayoreo" else prod[1]
        
        found = False
        for item in self.venta_items:
            if item["codigo"] == codigo: 
                item["cantidad"] += 1; item["subtotal"] = item["cantidad"] * precio; found = True; break
        if not found: self.venta_items.append({"codigo": codigo, "nombre": prod[0], "cantidad": 1, "precio": precio, "subtotal": precio})
        self.actualizar_carrito()

    def actualizar_carrito(self):
        self.tree_venta.delete(*self.tree_venta.get_children())
        total_prods = 0
        for i in self.venta_items: 
            total_prods += i["cantidad"]
            self.tree_venta.insert("", "end", values=(i["nombre"], i["cantidad"], f"${i['precio']:.2f}", f"${i['subtotal']:.2f}"))
        self.total_label.config(text=f"${sum(i['subtotal'] for i in self.venta_items):,.2f}")
        
        # Actualizar la barra de estado inferior
        self.lbl_status_prods.config(text=f"{total_prods:g} Productos en la venta actual.")

    def quitar_producto_carrito(self):
        sel = self.tree_venta.selection()
        if sel: del self.venta_items[self.tree_venta.index(sel[0])]; self.actualizar_carrito()

    def abrir_ventana_cobro(self, event=None):
        if not self.venta_items: return
        top = tk.Toplevel(self.winfo_toplevel()); top.title("Procesar Pago"); top.geometry("320x600")
        top.configure(bg="#F4F6F7"); top.grab_set()
        total = sum(i["subtotal"] for i in self.venta_items)
        tk.Label(top, text="SELECCIONE MÉTODO DE PAGO", font=("Segoe UI", 11, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(pady=15)
        tk.Label(top, text=f"Total a Pagar: ${total:,.2f}", font=("Segoe UI", 14, "bold"), fg="#c0392b", bg="#F4F6F7").pack(pady=(0, 10))
        
        def pay(metodo): 
            monto_recibido = total
            cliente_credito = None
            
            if metodo == "EFECTIVO":
                monto_recibido = simpledialog.askfloat("Efectivo", f"Total: ${total:.2f}\n¿Con cuánto paga el cliente?", minvalue=total, parent=top)
                if monto_recibido is None: return 
                cambio = monto_recibido - total
                messagebox.showinfo("Cambio", f"El cambio a entregar es:\n\n${cambio:,.2f}", parent=top)
            
            elif metodo == "TRANSFERENCIA":
                digitos = simpledialog.askstring("Transferencia", "Ingrese los últimos dígitos o referencia de pago:", parent=top)
                if digitos is None: return  
                metodo = f"TRANSF. {digitos.strip()}" if digitos.strip() else "TRANSFERENCIA"

            elif metodo == "TARJETA":
                digitos = simpledialog.askstring("Tarjeta", "Ingrese los últimos 4 dígitos o folio de autorización:", parent=top)
                if digitos is None: return  
                metodo = f"TARJ. {digitos.strip()}" if digitos.strip() else "TARJETA"

            elif metodo == "OTROS":
                detalle = simpledialog.askstring("Otros Métodos", "Especifique (ej. Link MercadoPago, Vales, Cheque):", parent=top)
                if detalle is None: return  
                metodo = f"OTRO: {detalle.strip().upper()}" if detalle.strip() else "OTROS"

            elif metodo == "CRÉDITO":
                # Fiar lo autoriza el EMPLEADO (PIN de empleado)
                if not self.verificar_pin_empleado(parent=top): return 
                cliente_credito = simpledialog.askstring("Crédito / Fiado", "Nombre completo del cliente a quien se le fía:", parent=top)
                if not cliente_credito: return
                monto_recibido = 0

            elif metodo == "ABONO":
                if total <= 0.01:
                    messagebox.showwarning("Aviso", "El total debe ser mayor a $0 para registrar un abono.", parent=top)
                    return
                # El abono también lo autoriza el EMPLEADO (PIN de empleado)
                if not self.verificar_pin_empleado(parent=top): return
                cliente_abono = simpledialog.askstring("Abono / Pago Parcial", "Nombre completo del cliente / paciente:", parent=top)
                if not cliente_abono: return
                monto_abonado = simpledialog.askfloat(
                    "Abono / Pago Parcial",
                    f"Total del servicio: ${total:,.2f}\n\n¿Cuánto abona el cliente HOY?\n(Debe ser menor al total; el resto quedará pendiente)",
                    minvalue=0.01, maxvalue=round(total - 0.01, 2), parent=top
                )
                if monto_abonado is None: return
                monto_recibido = monto_abonado
                cliente_credito = cliente_abono 
            
            elif metodo == "EMPLEADO":
                # Compra de empleado: precio socio automático, se descuenta inventario y queda como adeudo
                if not self.verificar_pin_empleado(parent=top): return
                emp = self.elegir_empleado(top)
                if not emp: return
                nuevos, sin_precio = self.calcular_precio_socio()
                total_socio = sum(i["subtotal"] for i in nuevos)
                aviso = ""
                if sin_precio:
                    aviso = "\n\n⚠️ Sin precio socio (se cobra a precio público):\n- " + "\n- ".join(sin_precio)
                if not messagebox.askyesno(
                    "Cuenta de Empleado",
                    f"Precio público: ${total:,.2f}\nPrecio socio:  ${total_socio:,.2f}\n\n"
                    f"Se cargará ${total_socio:,.2f} como adeudo a {emp}.{aviso}\n\n¿Continuar?",
                    parent=top
                ): return
                self.venta_items = nuevos
                self.actualizar_carrito()
                metodo = f"EMPLEADO {emp}"
                cliente_credito = emp
                monto_recibido = 0

            if self.finalizar_venta(metodo, monto_recibido, cliente_credito) is False:
                return
            top.destroy()
        
        metodos = [
            ("💵 EFECTIVO", "#27ae60"), ("💳 TARJETA", "#8e44ad"), ("🏦 TRANSFERENCIA", "#3498db"), 
            ("📦 OTROS", "#7f8c8d"), ("📝 CRÉDITO (FIAR)", "#e67e22"), ("🔖 ABONO (PAGO PARCIAL)", "#16a085"),
            ("👤 EMPLEADO (PRECIO SOCIO)", "#2c3e50")
        ]
        for m, c in metodos: tk.Button(top, text=m, bg=c, fg="white", font=("Segoe UI", 10, "bold"), height=2, command=lambda x=m: pay(x.split()[1])).pack(pady=4, fill="x", padx=25)

    def mostrar_opciones_ticket(self, folio_venta, total, venta_items, saldo_pendiente=None, recibido=None):
        ventana = tk.Toplevel(self)
        ventana.title("Generar Ticket")
        ventana.geometry("380x160")
        ventana.resizable(False, False)
        ventana.transient(self)
        ventana.grab_set()
        
        ventana.update_idletasks()
        x = (ventana.winfo_screenwidth() // 2) - (380 // 2)
        y = (ventana.winfo_screenheight() // 2) - (160 // 2)
        ventana.geometry(f"+{x}+{y}")

        tk.Label(ventana, text="¡Venta procesada con éxito!", font=("Segoe UI", 12, "bold")).pack(pady=(15, 5))
        tk.Label(ventana, text="¿Cómo desea entregar el comprobante?", font=("Segoe UI", 10)).pack(pady=5)

        def accion_whatsapp():
            ventana.destroy(); self.enviar_ticket_whatsapp(folio_venta, total, venta_items, saldo_pendiente, recibido)

        def accion_fisico():
            ventana.destroy(); self.imprimir_ticket_fisico(folio_venta, total, venta_items, saldo_pendiente, recibido)

        def accion_ninguno():
            ventana.destroy()

        frame_botones = tk.Frame(ventana); frame_botones.pack(pady=10)
        tk.Button(frame_botones, text="📲 WhatsApp", bg="#25D366", fg="white", font=("Segoe UI", 10, "bold"), cursor="hand2", command=accion_whatsapp, width=11).pack(side="left", padx=5)
        tk.Button(frame_botones, text="🖨️ Físico", bg="#0078D7", fg="white", font=("Segoe UI", 10, "bold"), cursor="hand2", command=accion_fisico, width=11).pack(side="left", padx=5)
        tk.Button(frame_botones, text="❌ Ninguno", bg="#DC3545", fg="white", font=("Segoe UI", 10, "bold"), cursor="hand2", command=accion_ninguno, width=11).pack(side="left", padx=5)

    def imprimir_ticket_fisico(self, folio_venta, total, venta_items, saldo_pendiente=None, recibido=None):
        fecha_hora = datetime.now().strftime("%d/%m/%Y %H:%M")
        ok, err = impresion.imprimir_ticket(folio_venta, fecha_hora, venta_items, total, recibido, saldo_pendiente)
        if not ok:
            messagebox.showerror("Error de Impresión", f"No se pudo enviar a la impresora:\n{err}", parent=self)

    def enviar_ticket_whatsapp(self, folio_venta, total, venta_items, saldo_pendiente=None, recibido=None):
        telefono = simpledialog.askstring("Enviar Ticket Digital", "Ingrese el número de WhatsApp del cliente a 10 dígitos:\n(Deje en blanco si desea cancelar)", parent=self)
        if not telefono or not telefono.strip(): return 
        telefono = telefono.replace(" ", "").replace("-", "")
        if len(telefono) == 10: telefono = "52" + telefono
        elif len(telefono) < 10: return messagebox.showwarning("Número Inválido", "El número debe tener al menos 10 dígitos.", parent=self)

        mensaje = "🏥 *CLÍNICA VETERINARIA BEETHOVEN*\n_Tu mascota en las mejores manos_ 🐾\n\n"
        mensaje += f"🧾 *Detalle de tu compra*\n▪️ *Folio:* #{folio_venta}\n▪️ *Fecha:* {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
        mensaje += "🛍️ *Productos / Servicios:*\n"
        for item in venta_items:
            mensaje += f"🔹 {item.get('cantidad', 1):g}x {item.get('nombre', 'Producto')} ➔ *${item.get('subtotal', 0):,.2f}*\n"
        mensaje += f"\n💰 *TOTAL PAGADO: ${total:,.2f}*\n"
        if saldo_pendiente is not None:
            mensaje += f"💵 *Abonado Hoy:* ${recibido:,.2f}\n⏳ *Saldo Pendiente:* ${saldo_pendiente:,.2f}\n"
        mensaje += "\n¡Gracias por confiar en nosotros! 🐶🐱\n_📍 Comitán de Domínguez, Chiapas_"
        
        try: webbrowser.open(f"https://web.whatsapp.com/send?phone={telefono}&text={quote(mensaje)}")
        except Exception: messagebox.showerror("Error", "No se pudo abrir el navegador.", parent=self)

    def finalizar_venta(self, metodo, monto_recibido, cliente=None):
        """Registra la venta completa o no registra nada. Devuelve False si falló."""
        total = sum(i["subtotal"] for i in self.venta_items)
        now = datetime.now()
        folio_venta = now.strftime("%Y%m%d%H%M%S")

        conn = db.conectar(); cursor = conn.cursor()
        try:
            # 1) Revisar existencias JUSTO al cobrar (otro movimiento pudo cambiarlas)
            faltantes = []
            for i in self.venta_items:
                if str(i["codigo"]).startswith("SERV_"): continue
                cursor.execute("SELECT IFNULL(SUM(cantidad),0) FROM lotes WHERE codigo_producto=?", (i["codigo"],))
                disponible = cursor.fetchone()[0]
                if i["cantidad"] > disponible:
                    faltantes.append(f"{i['nombre']} (pides {i['cantidad']:g}, hay {disponible:g})")
            if faltantes:
                conn.close()
                messagebox.showwarning("Stock insuficiente",
                                       "No se puede cobrar, falta existencia de:\n- " + "\n- ".join(faltantes), parent=self)
                return False

            # 2) Folio único (si dos cobros caen en el mismo segundo)
            base, n = folio_venta, 1
            while cursor.execute("SELECT 1 FROM ventas WHERE folio=?", (folio_venta,)).fetchone():
                n += 1
                folio_venta = f"{base}-{n}"

            cursor.execute("INSERT INTO ventas (fecha, folio, total, tipo_precio, metodo_pago, vendedor) VALUES (?,?,?,?,?,?)",
                           (now.isoformat(), folio_venta, total,
                            "Mayoreo" if str(metodo).startswith("EMPLEADO") else self.tipo_precio.get(),
                            metodo, self.combo_medico.get()))
            vid = cursor.lastrowid

            for i in self.venta_items:
                req = i["cantidad"]
                if not str(i["codigo"]).startswith("SERV_"):
                    cursor.execute("SELECT id, cantidad FROM lotes WHERE codigo_producto=? ORDER BY fecha_caducidad ASC", (i["codigo"],))
                    for lid, lcant in cursor.fetchall():
                        if req <= 0: break
                        take = min(req, lcant)
                        cursor.execute("UPDATE lotes SET cantidad = cantidad - ? WHERE id=?", (take, lid))
                        req -= take
                cursor.execute("INSERT INTO detalle_venta (venta_id, codigo_producto, cantidad, precio_unitario, subtotal, descripcion) VALUES (?,?,?,?,?,?)",
                               (vid, i["codigo"], i["cantidad"], i["precio"], i["subtotal"], i["nombre"]))

            saldo_pendiente = None
            if metodo == "CRÉDITO" and cliente:
                cursor.execute("INSERT INTO notas_clientes (cliente, fecha, concepto, monto, estado) VALUES (?,?,?,?,?)",
                               (cliente.upper(), now.strftime("%d/%m/%Y"), f"Ticket {folio_venta}", total, "PENDIENTE"))
            elif str(metodo).startswith("EMPLEADO") and cliente:
                saldo_pendiente = round(total, 2)
                resumen = ", ".join(f"{i['cantidad']:g}x {i['nombre']}" for i in self.venta_items)
                cursor.execute("INSERT INTO deudas_empleados (empleado, fecha, concepto, monto, estado) VALUES (?,?,?,?,?)",
                               (cliente, now.strftime("%d/%m/%Y"), f"TICKET {folio_venta}: {resumen}".upper(), total, "PENDIENTE"))
            elif metodo == "ABONO" and cliente:
                saldo_pendiente = round(total - monto_recibido, 2)
                cursor.execute("INSERT INTO notas_clientes (cliente, fecha, concepto, monto, estado) VALUES (?,?,?,?,?)",
                               (cliente.upper(), now.strftime("%d/%m/%Y"), f"Saldo pendiente Ticket {folio_venta}", saldo_pendiente, "PENDIENTE"))
                cursor.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)",
                               (now.isoformat(), "INGRESO", f"ABONO de {cliente.upper()} (Ticket {folio_venta})", monto_recibido))

            conn.commit()
        except Exception as e:
            try: conn.rollback()
            except Exception: pass
            messagebox.showerror("Error al cobrar",
                                 f"La venta NO se registró y el inventario no cambió.\nIntenta de nuevo.\n\nDetalle: {e}", parent=self)
            return False
        finally:
            try: conn.close()
            except Exception: pass

        self.ultimo_ticket = {
            "folio": folio_venta, "total": total, "metodo": metodo, 
            "recibido": monto_recibido, "items": list(self.venta_items),
            "saldo_pendiente": saldo_pendiente
        }

        cambio_final = max(0, float(monto_recibido) - total) if monto_recibido else 0
        pago_str = f"${monto_recibido:,.2f}" if monto_recibido else f"${total:,.2f}"
        
        self.lbl_ultimo_total.config(text=f"Total: ${total:,.2f}")
        self.lbl_ultimo_pago.config(text=f"Pagó Con: {pago_str}")
        self.lbl_ultimo_cambio.config(text=f"Cambio: ${cambio_final:,.2f}")
        
        ok_cajon, err_cajon = impresion.abrir_cajon()
        if not ok_cajon:
            try:
                with open("errores_hardware.log", "a", encoding="utf-8") as lg:
                    lg.write(f"{datetime.now().isoformat()} cajon: {err_cajon}\n")
            except Exception:
                pass
        
        self.mostrar_opciones_ticket(folio_venta, total, list(self.venta_items), saldo_pendiente, monto_recibido)
        self.venta_items = []
        self.actualizar_carrito()

    def reimprimir_ultimo(self):
        if self.ultimo_ticket:
            self.mostrar_opciones_ticket(self.ultimo_ticket["folio"], self.ultimo_ticket["total"], self.ultimo_ticket["items"],
                                         self.ultimo_ticket.get("saldo_pendiente"), self.ultimo_ticket.get("recibido"))
        else: messagebox.showwarning("Sin datos", "No hay ninguna venta reciente en esta sesión.", parent=self)

    def retiro_dinero(self):
        m = simpledialog.askfloat("Retiro de Efectivo", "Ingrese el monto a retirar de caja:", minvalue=0, parent=self)
        if m is not None:
            mot = simpledialog.askstring("Motivo", "Escriba la razón del retiro:", parent=self)
            if mot: 
                conn = db.conectar(); cursor = conn.cursor()
                cursor.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (datetime.now().isoformat(), "RETIRO", mot.upper(), m))
                conn.commit(); conn.close()
                messagebox.showinfo("OK", "Retiro de caja registrado correctamente.")

    # =========================================================
    # CUENTAS POR COBRAR (movido desde Finanzas: lo usa el empleado)
    # =========================================================
    def abrir_cuentas_cobrar(self):
        top = tk.Toplevel(self.winfo_toplevel())
        top.title("Cuentas por Cobrar y Abonos")
        top.geometry("1000x620")
        top.minsize(900, 560)
        top.configure(bg="#F4F6F7")
        top.grab_set()

        f_header = tk.Frame(top, bg="#27ae60")
        f_header.pack(fill="x")
        tk.Label(f_header, text="💰 CONTROL DE CRÉDITOS Y ABONOS", font=("Segoe UI", 16, "bold"), bg="#27ae60", fg="white", anchor="w", padx=15).pack(fill="x", pady=(8, 0))
        tk.Label(f_header, text="1) Elija al cliente   ➜   2) Elija el documento a pagar   ➜   3) Registrar Abono o Liquidar",
                 font=("Segoe UI", 9), bg="#27ae60", fg="#eafaf1", anchor="w", padx=15).pack(fill="x", pady=(0, 8))

        f_split = tk.Frame(top, bg="#F4F6F7")
        f_split.pack(fill="both", expand=True, padx=10, pady=10)

        # ================= PANEL IZQUIERDO (Lista de Deudores) =================
        f_izq = tk.Frame(f_split, bg="white", highlightbackground="#bdc3c7", highlightthickness=1)
        f_izq.pack(side="left", fill="both", expand=True, padx=(0, 5))

        f_busqueda = tk.Frame(f_izq, bg="white")
        f_busqueda.pack(fill="x", padx=10, pady=10)
        tk.Label(f_busqueda, text="🔍 Buscar Cliente:", font=("Segoe UI", 10, "bold"), bg="white", fg="#7f8c8d").pack(anchor="w")
        e_buscar_cliente = ttk.Entry(f_busqueda, font=("Segoe UI", 12))
        e_buscar_cliente.pack(fill="x", pady=(2, 5))

        cols_cli = ("Cliente", "Deuda Total")
        tree_clientes = ttk.Treeview(f_izq, columns=cols_cli, show="headings", style="Premium.Treeview")
        tree_clientes.heading("Cliente", text="Nombre del Cliente")
        tree_clientes.heading("Deuda Total", text="Deuda Total")
        tree_clientes.column("Cliente", width=200, anchor="w")
        tree_clientes.column("Deuda Total", width=100, anchor="e")
        tree_clientes.pack(fill="both", expand=True, padx=10, pady=5)

        # ================= PANEL DERECHO (Detalle y Abonos) =================
        f_der = tk.Frame(f_split, bg="white", highlightbackground="#bdc3c7", highlightthickness=1)
        f_der.pack(side="right", fill="both", expand=True, padx=(5, 0))

        f_info = tk.Frame(f_der, bg="#ecf0f1", padx=15, pady=15)
        f_info.pack(fill="x")

        lbl_cliente_nombre = tk.Label(f_info, text="Seleccione un cliente...", font=("Segoe UI", 14, "bold"), bg="#ecf0f1", fg="#2c3e50")
        lbl_cliente_nombre.pack(anchor="w")

        f_saldos = tk.Frame(f_info, bg="#ecf0f1")
        f_saldos.pack(fill="x", pady=(10, 0))
        tk.Label(f_saldos, text="Saldo Actual:", font=("Segoe UI", 12, "bold"), bg="#ecf0f1", fg="#7f8c8d").pack(side="left")
        lbl_saldo_actual = tk.Label(f_saldos, text="$0.00", font=("Segoe UI", 16, "bold"), bg="#ecf0f1", fg="#c0392b")
        lbl_saldo_actual.pack(side="left", padx=10)

        # FOOTER primero (side=bottom) para que los botones SIEMPRE queden visibles
        f_footer_der = tk.Frame(f_der, bg="#e0e0e0", bd=1, relief="solid")
        f_footer_der.pack(fill="x", side="bottom", pady=10, padx=10)

        tk.Label(f_der, text="Documentos Pendientes:", font=("Segoe UI", 10, "bold"), bg="white", fg="#7f8c8d").pack(anchor="w", padx=15, pady=(10, 0))
        cols_det = ("ID", "Fecha", "Concepto", "Resta")
        tree_detalles = ttk.Treeview(f_der, columns=cols_det, show="headings")
        tree_detalles.heading("ID", text="Folio")
        tree_detalles.heading("Fecha", text="Fecha")
        tree_detalles.heading("Concepto", text="Concepto / Detalles")
        tree_detalles.heading("Resta", text="Resta")
        tree_detalles.column("ID", width=50, anchor="center")
        tree_detalles.column("Fecha", width=80, anchor="center")
        tree_detalles.column("Concepto", width=250, anchor="w")
        tree_detalles.column("Resta", width=80, anchor="e")
        tree_detalles.pack(fill="both", expand=True, padx=15, pady=5)

        cliente_seleccionado = {"nombre": "", "saldo": 0}

        def registrar_abono():
            sel = tree_detalles.selection()
            if not sel: return messagebox.showwarning("Aviso", "Seleccione un documento de la tabla para abonar.", parent=top)

            val = tree_detalles.item(sel[0])["values"]
            id_nota = val[0]; concepto = val[2]
            resta_actual = float(str(val[3]).replace("$", "").replace(",", ""))

            monto_abono = simpledialog.askfloat("Registrar Abono", f"Deuda: {concepto}\nResta: ${resta_actual:,.2f}\n\n¿Cuánto dinero está entregando el cliente HOY?", minvalue=0.1, maxvalue=resta_actual, parent=top)
            if not monto_abono: return

            cajero = self.combo_medico.get()
            ahora = datetime.now().isoformat()
            conn2 = db.conectar(); cursor2 = conn2.cursor()

            # 1. Ingreso en caja
            motivo_caja = f"ABONO de {cliente_seleccionado['nombre']} (Folio {id_nota})"
            cursor2.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (ahora, "INGRESO", motivo_caja, monto_abono))

            # 2. Historial de abonos
            cursor2.execute("INSERT INTO abonos_clientes (nota_id, fecha, monto, cajero) VALUES (?,?,?,?)", (id_nota, ahora, monto_abono, cajero))

            # 3. Actualizar la deuda
            nuevo_saldo = round(resta_actual - monto_abono, 2)
            if nuevo_saldo <= 0.01:
                cursor2.execute("UPDATE notas_clientes SET monto=0, estado='LIQUIDADO' WHERE id=?", (id_nota,))
                msg = f"¡Deuda liquidada por completo!\nSe ingresaron ${monto_abono:,.2f} a la caja."
            else:
                cursor2.execute("UPDATE notas_clientes SET monto=? WHERE id=?", (nuevo_saldo, id_nota))
                msg = f"Abono registrado exitosamente.\nSe ingresaron ${monto_abono:,.2f} a la caja.\nRestante: ${nuevo_saldo:,.2f}"

            conn2.commit(); conn2.close()
            messagebox.showinfo("Éxito", msg, parent=top)
            cargar_clientes()

        def liquidar_todo():
            if not cliente_seleccionado["nombre"]:
                return messagebox.showwarning("Aviso", "Seleccione un cliente primero.", parent=top)
            saldo_total = cliente_seleccionado["saldo"]
            if saldo_total <= 0: return

            if messagebox.askyesno("Liquidar Adeudo", f"¿El cliente {cliente_seleccionado['nombre']} va a pagar la totalidad de su deuda (${saldo_total:,.2f}) en este momento?", parent=top):
                cajero = self.combo_medico.get()
                ahora = datetime.now().isoformat()
                conn3 = db.conectar(); cursor3 = conn3.cursor()

                cursor3.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (ahora, "INGRESO", f"LIQUIDACIÓN TOTAL de {cliente_seleccionado['nombre']}", saldo_total))

                cursor3.execute("SELECT id, monto FROM notas_clientes WHERE cliente=? AND estado='PENDIENTE'", (cliente_seleccionado["nombre"],))
                for nid, nmonto in cursor3.fetchall():
                    cursor3.execute("INSERT INTO abonos_clientes (nota_id, fecha, monto, cajero) VALUES (?,?,?,?)", (nid, ahora, nmonto, cajero))
                cursor3.execute("UPDATE notas_clientes SET monto=0, estado='LIQUIDADO' WHERE cliente=? AND estado='PENDIENTE'", (cliente_seleccionado["nombre"],))

                conn3.commit(); conn3.close()
                messagebox.showinfo("Éxito", f"Se liquidó la deuda total.\nSe ingresaron ${saldo_total:,.2f} a la caja.", parent=top)
                cargar_clientes()

        tk.Button(f_footer_der, text="💵 Registrar Abono (Parcial)", bg="#f39c12", fg="white", font=("Segoe UI", 10, "bold"), command=registrar_abono, height=2).pack(side="left", expand=True, fill="x", padx=5, pady=5)
        tk.Button(f_footer_der, text="✅ Liquidar Adeudo Total", bg="#27ae60", fg="white", font=("Segoe UI", 10, "bold"), command=liquidar_todo, height=2).pack(side="left", expand=True, fill="x", padx=5, pady=5)

        # ================= LÓGICA =================
        def cargar_clientes(event=None):
            previo = cliente_seleccionado["nombre"]
            tree_clientes.delete(*tree_clientes.get_children())
            busqueda = e_buscar_cliente.get().strip()

            conn1 = db.conectar(); cursor1 = conn1.cursor()
            sql = "SELECT cliente, SUM(monto) FROM notas_clientes WHERE estado='PENDIENTE' "
            params = []
            if busqueda:
                sql += " AND cliente LIKE ? "
                params.append(f"%{busqueda}%")
            sql += " GROUP BY cliente HAVING SUM(monto) > 0 ORDER BY cliente ASC"

            cursor1.execute(sql, tuple(params))
            reseleccionar = None
            for r in cursor1.fetchall():
                iid = tree_clientes.insert("", "end", values=(r[0], f"${r[1]:,.2f}"))
                if previo and r[0] == previo: reseleccionar = iid
            conn1.close()

            if reseleccionar:
                tree_clientes.selection_set(reseleccionar)   # dispara mostrar_detalle
            else:
                mostrar_detalle(None)

        def mostrar_detalle(event):
            sel = tree_clientes.selection()
            if not sel:
                lbl_cliente_nombre.config(text="Seleccione un cliente..."); lbl_saldo_actual.config(text="$0.00")
                tree_detalles.delete(*tree_detalles.get_children())
                cliente_seleccionado.update({"nombre": "", "saldo": 0})
                return

            cliente = tree_clientes.item(sel[0])["values"][0]
            saldo_str = str(tree_clientes.item(sel[0])["values"][1])

            cliente_seleccionado.update({"nombre": cliente, "saldo": float(saldo_str.replace("$", "").replace(",", ""))})
            lbl_cliente_nombre.config(text=f"ESTADO DE CUENTA: {cliente}")
            lbl_saldo_actual.config(text=saldo_str)

            tree_detalles.delete(*tree_detalles.get_children())
            conn_det = db.conectar(); cursor_det = conn_det.cursor()
            cursor_det.execute("SELECT id, fecha, concepto, monto FROM notas_clientes WHERE cliente=? AND estado='PENDIENTE' ORDER BY id DESC", (cliente,))
            for r in cursor_det.fetchall():
                tree_detalles.insert("", "end", values=(r[0], r[1], r[2], f"${r[3]:,.2f}"))
            conn_det.close()

            # Deja seleccionado el primer documento para que "Registrar Abono" funcione directo
            hijos = tree_detalles.get_children()
            if hijos: tree_detalles.selection_set(hijos[0])

        e_buscar_cliente.bind("<KeyRelease>", cargar_clientes)
        tree_clientes.bind("<<TreeviewSelect>>", mostrar_detalle)

        cargar_clientes()

    def abrir_ventas_del_dia(self):
        top = tk.Toplevel(self)
        top.title("Auditoría y Historial de Tickets")
        top.geometry("1000x700")
        top.minsize(900, 620)
        top.configure(bg="#F4F6F7")
        top.grab_set()

        tk.Label(top, text="AUDITORÍA DE VENTAS DEL DÍA", font=("Segoe UI", 16, "bold"), bg="#34495e", fg="white", anchor="w", padx=15, pady=8).pack(fill="x")

        f_split = tk.Frame(top, bg="#F4F6F7")
        f_split.pack(fill="both", expand=True, padx=10, pady=10)

        # ================= PANEL IZQUIERDO =================
        f_izq = tk.Frame(f_split, bg="white", highlightbackground="#bdc3c7", highlightthickness=1)
        f_izq.pack(side="left", fill="both", expand=True, padx=(0, 5))

        f_busqueda = tk.Frame(f_izq, bg="white")
        f_busqueda.pack(fill="x", padx=10, pady=10)
        tk.Label(f_busqueda, text="🔍 Buscar (Folio, Producto, Cajero o Pago):", font=("Segoe UI", 9, "bold"), bg="white", fg="#7f8c8d").pack(anchor="w")
        e_buscar_ticket = ttk.Entry(f_busqueda, font=("Segoe UI", 11))
        e_buscar_ticket.pack(fill="x", pady=(2, 5))

        # Tabla con columna de Pago
        cols_tk = ("Folio", "Arts", "Hora", "Total", "Pago")
        tree_tickets = ttk.Treeview(f_izq, columns=cols_tk, show="headings", style="Premium.Treeview")
        for col in cols_tk: tree_tickets.heading(col, text=col)
        tree_tickets.column("Folio", width=50, anchor="center"); tree_tickets.column("Arts", width=40, anchor="center")
        tree_tickets.column("Hora", width=60, anchor="center"); tree_tickets.column("Total", width=80, anchor="e")
        tree_tickets.column("Pago", width=90, anchor="center")
        tree_tickets.pack(fill="both", expand=True, padx=10, pady=5)

        f_filtro_fecha = tk.Frame(f_izq, bg="#ecf0f1", pady=8, padx=10)
        f_filtro_fecha.pack(fill="x", side="bottom")
        tk.Label(f_filtro_fecha, text="Del día:", bg="#ecf0f1", font=("Segoe UI", 9, "bold"), fg="#2c3e50").pack(side="left")
        
        combo_fecha_tickets = ttk.Combobox(f_filtro_fecha, state="readonly", width=15, font=("Segoe UI", 10))
        combo_fecha_tickets.pack(side="left", padx=10)

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT date(fecha) FROM ventas ORDER BY 1 DESC LIMIT 30")
        fechas = [r[0] for r in cursor.fetchall()]
        if not fechas: fechas = [datetime.now().strftime("%Y-%m-%d")]
        combo_fecha_tickets['values'] = fechas; combo_fecha_tickets.current(0)
        conn.close()

        # ================= PANEL DERECHO =================
        f_der = tk.Frame(f_split, bg="white", highlightbackground="#bdc3c7", highlightthickness=1)
        f_der.pack(side="right", fill="both", expand=True, padx=(5, 0))

        f_info = tk.Frame(f_der, bg="#ecf0f1", padx=15, pady=10)
        f_info.pack(fill="x")
        lbl_ticket_title = tk.Label(f_info, text="Ticket --", font=("Segoe UI", 12, "bold"), bg="#ecf0f1", fg="#2c3e50"); lbl_ticket_title.pack(anchor="w")
        lbl_cajero = tk.Label(f_info, text="Cajero: --", font=("Segoe UI", 10), bg="#ecf0f1", fg="#34495e"); lbl_cajero.pack(anchor="w")
        lbl_fecha_hora = tk.Label(f_info, text="Fecha: --", font=("Segoe UI", 10), bg="#ecf0f1", fg="#34495e"); lbl_fecha_hora.pack(anchor="w")

        cols_det = ("Cant", "Descripción", "Importe")
        tree_detalles = ttk.Treeview(f_der, columns=cols_det, show="headings", height=6)
        tree_detalles.heading("Cant", text="Cant"); tree_detalles.column("Cant", width=50, anchor="center")
        tree_detalles.heading("Descripción", text="Descripción"); tree_detalles.column("Descripción", width=250, anchor="w")
        tree_detalles.heading("Importe", text="Importe"); tree_detalles.column("Importe", width=80, anchor="e")
        # El .pack() de este Treeview se hace MÁS ABAJO, después del footer,
        # para que los botones de cancelación siempre queden visibles.

        # FOOTER DERECHO
        f_der_bottom = tk.Frame(f_der, bg="#e0e0e0", bd=1, relief="solid")
        f_der_bottom.pack(fill="x", side="bottom", pady=5, padx=5)

        f_totales_bg = tk.Frame(f_der_bottom, bg="#ecf0f1", pady=15)
        f_totales_bg.pack(fill="x", padx=2, pady=(2, 0))
        f_grid = tk.Frame(f_totales_bg, bg="#ecf0f1"); f_grid.pack(anchor="center")
        
        tk.Label(f_grid, text="Total:", font=("Segoe UI", 16, "bold"), bg="#ecf0f1", fg="#2c3e50").grid(row=0, column=0, sticky="e", padx=(0,10))
        lbl_total_ticket = tk.Label(f_grid, text="$0.00", font=("Segoe UI", 20, "bold"), bg="#ecf0f1", fg="#27ae60")
        lbl_total_ticket.grid(row=0, column=1, sticky="w")
        
        tk.Label(f_grid, text="Pago Con:", font=("Segoe UI", 11, "bold"), bg="#ecf0f1", fg="#7f8c8d").grid(row=1, column=0, sticky="e", padx=(0,10))
        lbl_pago_con = tk.Label(f_grid, text="$0.00", font=("Segoe UI", 11, "bold"), bg="#ecf0f1", fg="#7f8c8d")
        lbl_pago_con.grid(row=1, column=1, sticky="w")

        f_botones_ticket = tk.Frame(f_der_bottom, bg="#e0e0e0", pady=10)
        f_botones_ticket.pack(fill="x", padx=5)

        tree_detalles.pack(fill="both", expand=True, padx=15, pady=10)

        # ================= LÓGICA Y EVENTOS =================
        ticket_seleccionado = {}

        def cargar_tickets(event=None):
            tree_tickets.delete(*tree_tickets.get_children())
            fecha_sel = combo_fecha_tickets.get(); busqueda = e_buscar_ticket.get().strip()

            conn2 = db.conectar(); cursor2 = conn2.cursor()

            sql = "SELECT v.id, SUM(d.cantidad), time(v.fecha), v.total, v.metodo_pago FROM ventas v LEFT JOIN detalle_venta d ON v.id = d.venta_id WHERE date(v.fecha)=?"
            params = [fecha_sel]

            if busqueda:
                sql += " AND (v.id LIKE ? OR v.vendedor LIKE ? OR v.metodo_pago LIKE ? OR d.descripcion LIKE ?)"
                termino = f"%{busqueda}%"; params.extend([termino, termino, termino, termino])

            sql += " GROUP BY v.id ORDER BY v.id DESC"
            cursor2.execute(sql, tuple(params))

            for r in cursor2.fetchall():
                pago_corto = str(r[4]).split()[0] if r[4] else "N/A"
                tree_tickets.insert("", "end", values=(r[0], f"{r[1]:g}" if r[1] else "0", r[2], f"${r[3]:,.2f}", pago_corto))
            conn2.close()

        def mostrar_detalle(event):
            sel = tree_tickets.selection()
            if not sel: return
            folio = tree_tickets.item(sel[0])["values"][0]

            conn3 = db.conectar(); cursor3 = conn3.cursor()
            cursor3.execute("SELECT datetime(fecha), vendedor, metodo_pago, total FROM ventas WHERE id=?", (folio,))
            vinfo = cursor3.fetchone()
            if not vinfo: conn3.close(); return

            lbl_ticket_title.config(text=f"Ticket #{folio}"); lbl_cajero.config(text=f"Cajero: {vinfo[1] or 'General'}")
            lbl_fecha_hora.config(text=f"{vinfo[0]}")
            lbl_total_ticket.config(text=f"${vinfo[3]:,.2f}"); lbl_pago_con.config(text=f"{vinfo[2]}")

            tree_detalles.delete(*tree_detalles.get_children())
            cursor3.execute("SELECT cantidad, descripcion, subtotal, codigo_producto, precio_unitario FROM detalle_venta WHERE venta_id=?", (folio,))

            items_lista = []
            for cant, desc, sub, cod, pu in cursor3.fetchall():
                if not desc:
                    cursor3.execute("SELECT nombre FROM productos WHERE codigo=?", (cod,))
                    p = cursor3.fetchone()
                    desc = p[0] if p else "Servicio/Eliminado"
                tree_detalles.insert("", "end", values=(f"{cant:g}", desc, f"${sub:,.2f}"))
                items_lista.append({"nombre": desc, "cantidad": cant, "subtotal": sub, "precio": pu if pu else (sub/cant if cant else 0)})

            ticket_seleccionado.clear()
            ticket_seleccionado.update({"folio": folio, "total": vinfo[3], "metodo": vinfo[2], "items": items_lista})
            conn3.close()

        def imprimir_copia_ticket():
            if not ticket_seleccionado: return messagebox.showwarning("Aviso", "Seleccione un ticket.", parent=top)
            self.imprimir_ticket_fisico(ticket_seleccionado["folio"], ticket_seleccionado["total"], ticket_seleccionado["items"])
            messagebox.showinfo("Imprimiendo", "Copia enviada a la impresora.", parent=top)

        def cancelar_ticket_desde_caja():
            if not ticket_seleccionado: return messagebox.showwarning("Aviso", "Seleccione un ticket para cancelar.", parent=top)
            folio = ticket_seleccionado["folio"]

            if not self.verificar_pin(): return
            motivo = simpledialog.askstring("Justificar", "Motivo de la cancelación de este ticket:", parent=top)
            if not motivo: return

            if messagebox.askyesno("Confirmar", f"¿Seguro que desea cancelar la venta #{folio}?\nLos productos volverán al inventario.", parent=top):
                conn4 = db.conectar(); cursor4 = conn4.cursor()
                cursor4.execute("SELECT codigo_producto, cantidad FROM detalle_venta WHERE venta_id=?", (folio,))
                for cod, cant in cursor4.fetchall():
                    if not str(cod).startswith("SERV_"):
                        cursor4.execute("SELECT id FROM lotes WHERE codigo_producto=? LIMIT 1", (cod,))
                        lote = cursor4.fetchone()
                        if lote: cursor4.execute("UPDATE lotes SET cantidad = cantidad + ? WHERE id=?", (cant, lote[0]))
                        else: cursor4.execute("INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)", (cod, cant, "2030-01-01"))

                self._anular_deudas_de_venta(cursor4, folio)
                cursor4.execute("DELETE FROM detalle_venta WHERE venta_id=?", (folio,))
                cursor4.execute("DELETE FROM ventas WHERE id=?", (folio,))
                texto_alerta = f"🚨 VENTA CANCELADA (${ticket_seleccionado['total']:,.2f}): {motivo.strip()}"
                cursor4.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (datetime.now().isoformat(), "RETIRO", texto_alerta, 0.00))
                conn4.commit(); conn4.close()

                messagebox.showinfo("Cancelado", "Ticket cancelado. Reflejado en Corte Z.", parent=top)

                lbl_ticket_title.config(text="Ticket --"); lbl_cajero.config(text="Cajero: --"); lbl_fecha_hora.config(text="Fecha: --")
                lbl_total_ticket.config(text="$0.00"); lbl_pago_con.config(text="--")
                tree_detalles.delete(*tree_detalles.get_children()); ticket_seleccionado.clear()
                cargar_tickets()

        def cancelar_ticket_empleado():
            """Cancelación operativa para empleados: PIN de empleado + motivo obligatorio."""
            if not ticket_seleccionado:
                return messagebox.showwarning("Aviso", "Seleccione un ticket para cancelar.", parent=top)

            folio = ticket_seleccionado["folio"]

            if not self.verificar_pin_empleado(parent=top): return

            motivo = simpledialog.askstring("Justificar", "Motivo de la cancelación de este ticket:", parent=top)
            if not motivo or not motivo.strip():
                return messagebox.showwarning("Aviso", "Debe escribir un motivo para cancelar.", parent=top)

            if not messagebox.askyesno(
                "Confirmar",
                f"¿Seguro que desea cancelar la venta #{folio}?\nLos productos volverán al inventario.",
                parent=top
            ):
                return

            conn5 = db.conectar(); cursor5 = conn5.cursor()

            cursor5.execute("SELECT codigo_producto, cantidad FROM detalle_venta WHERE venta_id=?", (folio,))
            for cod, cant in cursor5.fetchall():
                if not str(cod).startswith("SERV_"):
                    cursor5.execute("SELECT id FROM lotes WHERE codigo_producto=? LIMIT 1", (cod,))
                    lote = cursor5.fetchone()
                    if lote:
                        cursor5.execute("UPDATE lotes SET cantidad = cantidad + ? WHERE id=?", (cant, lote[0]))
                    else:
                        cursor5.execute(
                            "INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)",
                            (cod, cant, "2030-01-01")
                        )

            self._anular_deudas_de_venta(cursor5, folio)
            cursor5.execute("DELETE FROM detalle_venta WHERE venta_id=?", (folio,))
            cursor5.execute("DELETE FROM ventas WHERE id=?", (folio,))

            texto_alerta = f"🚨 VENTA CANCELADA POR EMPLEADO (${ticket_seleccionado['total']:,.2f}): {motivo.strip()}"
            cursor5.execute(
                "INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)",
                (datetime.now().isoformat(), "RETIRO", texto_alerta, 0.00)
            )

            conn5.commit(); conn5.close()

            messagebox.showinfo("Cancelado", "Ticket cancelado por el empleado. Reflejado en Finanzas.", parent=top)

            lbl_ticket_title.config(text="Ticket --"); lbl_cajero.config(text="Cajero: --"); lbl_fecha_hora.config(text="Fecha: --")
            lbl_total_ticket.config(text="$0.00"); lbl_pago_con.config(text="--")
            tree_detalles.delete(*tree_detalles.get_children()); ticket_seleccionado.clear()

            cargar_tickets()

        tk.Button(f_botones_ticket, text="🔒 Cancelar Venta Completa", bg="#c0392b", fg="white", font=("Segoe UI", 10, "bold"), command=cancelar_ticket_desde_caja, cursor="hand2", height=2).pack(side="left", expand=True, fill="x", padx=(10, 5))
        tk.Button(f_botones_ticket, text="👤 Cancelar Venta (Empleado)", bg="#e67e22", fg="white", font=("Segoe UI", 10, "bold"), command=cancelar_ticket_empleado, cursor="hand2", height=2).pack(side="left", expand=True, fill="x", padx=5)
        tk.Button(f_botones_ticket, text="🖨️ Imprimir Copia", bg="#7f8c8d", fg="white", font=("Segoe UI", 10, "bold"), command=imprimir_copia_ticket, cursor="hand2", height=2).pack(side="left", expand=True, fill="x", padx=(5, 10))

        combo_fecha_tickets.bind("<<ComboboxSelected>>", cargar_tickets)
        e_buscar_ticket.bind("<KeyRelease>", cargar_tickets)
        tree_tickets.bind("<<TreeviewSelect>>", mostrar_detalle)

        cargar_tickets()