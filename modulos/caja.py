import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from datetime import datetime
from database import db
import config
import os
import webbrowser
from urllib.parse import quote

class PestanaCaja(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)
        self.venta_items = []
        self.ultimo_ticket = None 
        self._migrar_bd()
        self.setup_ui()

    def _migrar_bd(self):
        conn = db.conectar(); cursor = conn.cursor()
        try:
            cursor.execute("ALTER TABLE detalle_venta ADD COLUMN descripcion TEXT")
            conn.commit()
        except Exception:
            pass  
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

    def setup_ui(self):
        # ================= 1. DIVISIÓN PRINCIPAL =================
        f_superior = tk.Frame(self, bg=config.COLOR_FONDO)
        f_superior.pack(fill="both", expand=True, padx=10, pady=(10, 0))

        # --- PANEL DERECHO (Solo Info de Cobro y Servicios) ---
        f_der = tk.Frame(f_superior, bg="#ecf0f1", width=320, highlightbackground="#bdc3c7", highlightthickness=1)
        f_der.pack(side="right", fill="y")
        f_der.pack_propagate(False)

        # --- PANEL IZQUIERDO (Buscador y Carrito) ---
        f_izq = tk.Frame(f_superior, bg="#F4F6F7")
        f_izq.pack(side="left", fill="both", expand=True, padx=(0, 10))

        # Buscador superior
        tk.Label(f_izq, text="Código/Nombre del Producto:", font=("Segoe UI", 11, "bold"), bg="#F4F6F7", fg="#2c3e50").pack(anchor="w")
        self.barcode_entry = tk.Entry(f_izq, font=("Arial", 20), bd=2, relief="groove")
        self.barcode_entry.pack(fill="x", pady=5)
        self.barcode_entry.bind("<KeyRelease>", self.buscar_producto_evento)
        self.barcode_entry.bind("<Return>", self.agregar_producto_directo)
        self.barcode_entry.focus()

        # Tabla de autocompletado rápido
        self.tree_busqueda = ttk.Treeview(f_izq, columns=("Cod", "Nom", "Pre", "Stk"), show="headings", height=4)
        self.tree_busqueda.heading("Cod", text="CÓDIGO"); self.tree_busqueda.column("Cod", width=90, anchor="center")
        self.tree_busqueda.heading("Nom", text="NOMBRE DEL PRODUCTO"); self.tree_busqueda.column("Nom", width=350)
        self.tree_busqueda.heading("Pre", text="PRECIO"); self.tree_busqueda.column("Pre", width=90, anchor="center")
        self.tree_busqueda.heading("Stk", text="STOCK"); self.tree_busqueda.column("Stk", width=60, anchor="center")
        self.tree_busqueda.pack(fill="x", pady=(0, 10))
        self.tree_busqueda.bind("<Double-1>", self.agregar_desde_busqueda)

        # Carrito de Compras
        tk.Label(f_izq, text="🛒 VENTA ACTUAL:", font=("Segoe UI", 11, "bold"), bg="#F4F6F7", fg="#2c3e50").pack(anchor="w")
        self.tree_venta = ttk.Treeview(f_izq, columns=("Desc", "Cant", "Pre", "Imp"), show="headings", style="Premium.Treeview")
        self.tree_venta.heading("Desc", text="PRODUCTO / SERVICIO"); self.tree_venta.column("Desc", width=300)
        self.tree_venta.heading("Cant", text="CANT."); self.tree_venta.column("Cant", width=60, anchor="center")
        self.tree_venta.heading("Pre", text="PRECIO U."); self.tree_venta.column("Pre", width=90, anchor="center")
        self.tree_venta.heading("Imp", text="IMPORTE"); self.tree_venta.column("Imp", width=90, anchor="e")
        self.tree_venta.pack(fill="both", expand=True)

        # --- Llenado del Panel Derecho ---
        tk.Label(f_der, text="TOTAL A PAGAR", font=("Segoe UI", 14, "bold"), bg="#ecf0f1", fg="#7f8c8d").pack(pady=(25, 0))
        self.total_label = tk.Label(f_der, text="$0.00", font=("Arial", 45, "bold"), bg="#ecf0f1", fg="#27ae60")
        self.total_label.pack(fill="x", padx=10, pady=(0, 20))
        
        tk.Label(f_der, text="Atiende:", font=("Segoe UI", 10, "bold"), bg="#ecf0f1").pack(pady=(5, 0))
        self.combo_medico = ttk.Combobox(f_der, values=config.LISTA_VENDEDORES, font=("Segoe UI", 11), state="readonly")
        self.combo_medico.set(config.LISTA_VENDEDORES[0])
        self.combo_medico.pack(fill="x", padx=25, pady=(0, 15))
        
        self.tipo_precio = tk.StringVar(value="Público")
        f_radios = tk.Frame(f_der, bg="#ecf0f1")
        f_radios.pack(pady=5)
        tk.Radiobutton(f_radios, text="Público", variable=self.tipo_precio, value="Público", bg="#ecf0f1", font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)
        tk.Radiobutton(f_radios, text="Colega", variable=self.tipo_precio, value="Mayoreo", bg="#ecf0f1", font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)
        
        lf_servicios = tk.LabelFrame(f_der, text="🛠️ SERVICIOS MÉDICOS RÁPIDOS", bg="#ecf0f1", font=("Segoe UI", 9, "bold"), padx=10, pady=10)
        lf_servicios.pack(fill="x", padx=15, pady=20)
        tk.Button(lf_servicios, text="✂️ ESTÉTICA CANINA", bg="#8e44ad", fg="white", font=("Segoe UI", 9, "bold"), command=self.abrir_menu_estetica).pack(fill="x", pady=3)
        tk.Button(lf_servicios, text="🩺 COBRAR CONSULTA", bg="#2980b9", fg="white", font=("Segoe UI", 9, "bold"), command=lambda: self.agregar_servicio_rapido("CONSULTA MÉDICA", "SERV_CONSULTA")).pack(fill="x", pady=3)
        tk.Button(lf_servicios, text="✨ OTRO SERVICIO", bg="#7f8c8d", fg="white", font=("Segoe UI", 9, "bold"), command=self.agregar_servicio_personalizado).pack(fill="x", pady=3)

        # ================= 2. BARRA INFERIOR MAESTRA (Diseño Limpio) =================
        f_footer = tk.Frame(self, bg="#d5d8dc", bd=1, relief="solid")
        f_footer.pack(side="bottom", fill="x", padx=10, pady=10)

        # Fila 1: Contador y atajos rápidos
        f_foot_top = tk.Frame(f_footer, bg="#d5d8dc")
        f_foot_top.pack(fill="x", padx=10, pady=5)
        
        self.lbl_status_prods = tk.Label(f_foot_top, text="0 Productos en la venta actual.", bg="#d5d8dc", fg="#2c3e50", font=("Segoe UI", 9, "bold"))
        self.lbl_status_prods.pack(side="left")
        
        f_atajos = tk.Frame(f_foot_top, bg="#d5d8dc")
        f_atajos.pack(side="right")
        tk.Button(f_atajos, text="[DEL] Borrar Art.", bg="#bdc3c7", font=("Segoe UI", 8, "bold"), relief="flat", command=self.quitar_producto_carrito).pack(side="left", padx=3)
        tk.Button(f_atajos, text="[F10] Buscar", bg="#bdc3c7", font=("Segoe UI", 8, "bold"), relief="flat", command=lambda: self.barcode_entry.focus()).pack(side="left", padx=3)
        tk.Button(f_atajos, text="[F5] Retiro Caja", bg="#bdc3c7", font=("Segoe UI", 8, "bold"), relief="flat", command=self.retiro_dinero).pack(side="left", padx=3)

        tk.Frame(f_footer, bg="#a6acaf", height=1).pack(fill="x", padx=5) # Línea divisoria

        # Fila 2: Información de última venta y acciones principales
        f_foot_bot = tk.Frame(f_footer, bg="#ecf0f1")
        f_foot_bot.pack(fill="x")

        f_ultima_venta = tk.Frame(f_foot_bot, bg="#ecf0f1", pady=10, padx=10)
        f_ultima_venta.pack(side="left")
        
        tk.Label(f_ultima_venta, text="Última Venta:", font=("Segoe UI", 9, "bold"), bg="#ecf0f1", fg="#7f8c8d").pack(side="left", padx=(0, 5))
        self.lbl_ultimo_total = tk.Label(f_ultima_venta, text="Total: $0.00", font=("Segoe UI", 10, "bold"), bg="#ecf0f1", fg="#2c3e50")
        self.lbl_ultimo_total.pack(side="left", padx=5)
        self.lbl_ultimo_pago = tk.Label(f_ultima_venta, text="Pagó Con: $0.00", font=("Segoe UI", 10, "bold"), bg="#ecf0f1", fg="#2980b9")
        self.lbl_ultimo_pago.pack(side="left", padx=5)
        self.lbl_ultimo_cambio = tk.Label(f_ultima_venta, text="Cambio: $0.00", font=("Segoe UI", 10, "bold"), bg="#ecf0f1", fg="#27ae60")
        self.lbl_ultimo_cambio.pack(side="left", padx=5)

        # Botones de Acción Derecha
        f_acciones_der = tk.Frame(f_foot_bot, bg="#ecf0f1")
        f_acciones_der.pack(side="right")
        
        tk.Button(f_acciones_der, text="Reimprimir", bg="#f39c12", fg="white", font=("Segoe UI", 9, "bold"), command=self.reimprimir_ultimo, width=12).pack(side="left", padx=2, fill="y", pady=5)
        tk.Button(f_acciones_der, text="Ventas del Día", bg="#34495e", fg="white", font=("Segoe UI", 9, "bold"), command=self.abrir_ventas_del_dia, width=15).pack(side="left", padx=2, fill="y", pady=5)
        tk.Button(f_acciones_der, text="F12 - COBRAR", bg="#27ae60", fg="white", font=("Segoe UI", 14, "bold"), command=self.abrir_ventana_cobro, padx=15).pack(side="left", fill="y")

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
        top = tk.Toplevel(self.winfo_toplevel()); top.title("Procesar Pago"); top.geometry("320x510")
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
                if not self.verificar_pin(): return 
                cliente_credito = simpledialog.askstring("Crédito / Fiado", "Nombre completo del cliente a quien se le fía:", parent=top)
                if not cliente_credito: return
                monto_recibido = 0

            elif metodo == "ABONO":
                cliente_abono = simpledialog.askstring("Abono / Pago Parcial", "Nombre completo del cliente / paciente:", parent=top)
                if not cliente_abono: return
                if total <= 0.01:
                    messagebox.showwarning("Aviso", "El total debe ser mayor a $0 para registrar un abono.", parent=top)
                    return
                monto_abonado = simpledialog.askfloat(
                    "Abono / Pago Parcial",
                    f"Total del servicio: ${total:,.2f}\n\n¿Cuánto abona el cliente HOY?\n(Debe ser menor al total; el resto quedará pendiente)",
                    minvalue=0.01, maxvalue=round(total - 0.01, 2), parent=top
                )
                if monto_abonado is None: return
                if not self.verificar_pin(): return
                monto_recibido = monto_abonado
                cliente_credito = cliente_abono 
            
            self.finalizar_venta(metodo, monto_recibido, cliente_credito)
            top.destroy()
        
        metodos = [
            ("💵 EFECTIVO", "#27ae60"), ("💳 TARJETA", "#8e44ad"), ("🏦 TRANSFERENCIA", "#3498db"), 
            ("📦 OTROS", "#7f8c8d"), ("📝 CRÉDITO (FIAR)", "#e67e22"), ("🔖 ABONO (PAGO PARCIAL)", "#16a085")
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
        ticket =  "================================\n"
        ticket += " CLINICA VETERINARIA BEETHOVEN  \n"
        ticket += "================================\n"
        ticket += f"Folio: {folio_venta}\n"
        ticket += f"Fecha: {fecha_hora}\n"
        ticket += "--------------------------------\n"
        ticket += "Cant | Producto        | Importe\n"
        ticket += "--------------------------------\n"
        for item in venta_items:
            cant = item.get("cantidad", 1)
            desc = str(item.get("nombre", "VAR"))[:13] 
            importe = f"${item.get('subtotal', 0):.2f}"
            ticket += f"{cant:4} | {desc:13} | {importe}\n"
        ticket += "--------------------------------\n"
        ticket += f"TOTAL A PAGAR:        ${total:,.2f}\n"
        
        if recibido is not None:
            ticket += f"RECIBIDO:             ${float(recibido):,.2f}\n"
            cambio = float(recibido) - float(total)
            if saldo_pendiente is not None: ticket += f"SALDO PENDIENTE:      ${saldo_pendiente:,.2f}\n"
            elif cambio > 0: ticket += f"CAMBIO:               ${cambio:,.2f}\n"
        ticket += "================================\n"
        ticket += "    ¡Gracias por su compra!     \n"
        ticket += "================================\n\n\n\n"
        
        try:
            with open("ticket_temp.txt", "w", encoding="utf-8") as f: f.write(ticket)
            os.startfile("ticket_temp.txt", "print")
        except Exception as e:
            messagebox.showerror("Error de Impresión", f"No se pudo enviar a la impresora:\n{e}", parent=self)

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
        total = sum(i["subtotal"] for i in self.venta_items)
        now = datetime.now()
        folio_venta = now.strftime("%Y%m%d%H%M%S")
        
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("INSERT INTO ventas (fecha, folio, total, tipo_precio, metodo_pago, vendedor) VALUES (?,?,?,?,?,?)", 
                       (now.isoformat(), folio_venta, total, self.tipo_precio.get(), metodo, self.combo_medico.get()))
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
        elif metodo == "ABONO" and cliente:
            saldo_pendiente = round(total - monto_recibido, 2)
            cursor.execute("INSERT INTO notas_clientes (cliente, fecha, concepto, monto, estado) VALUES (?,?,?,?,?)",
                           (cliente.upper(), now.strftime("%d/%m/%Y"), f"Saldo pendiente Ticket {folio_venta}", saldo_pendiente, "PENDIENTE"))
            cursor.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)",
                           (now.isoformat(), "INGRESO", f"ABONO de {cliente.upper()} (Ticket {folio_venta})", monto_recibido))
                           
        conn.commit(); conn.close()
        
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
        
        try:
            import serial
            conn_cfg = db.conectar(); cursor_cfg = conn_cfg.cursor()
            cursor_cfg.execute("SELECT valor FROM configuracion WHERE clave='puerto_cajon'")
            res_cfg = cursor_cfg.fetchone()
            conn_cfg.close()
            puerto = res_cfg[0] if res_cfg else 'COM3'
            cajon = serial.Serial(puerto, 9600, timeout=1)
            cajon.write(b'\x1B\x70\x00\x19\xFA') 
            cajon.close()
        except: pass
        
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
        # NOTA: el .pack() de este Treeview se hace MÁS ABAJO, después de
        # empaquetar el footer (f_der_bottom). Así el footer con los botones
        # de cancelación siempre reserva su espacio primero y nunca queda
        # oculto fuera de la ventana, sin importar el tamaño de la lista.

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

        # Ahora que el footer (totales + botones) ya reservó su espacio,
        # empaquetamos la tabla de detalles para que ocupe lo que sobra.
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
            """
            Requerimiento 1: Cancelación operativa para empleados.
            Usa un PIN operativo (no el PIN de administrador) y siempre exige
            un motivo antes de revertir la venta e insertar el retiro en caja.
            """
            if not ticket_seleccionado:
                return messagebox.showwarning("Aviso", "Seleccione un ticket para cancelar.", parent=top)

            folio = ticket_seleccionado["folio"]

            pin_empleado = simpledialog.askstring(
                "Cancelación de Empleado",
                "Ingrese el PIN de devolución/cancelación:",
                show='*', parent=top
            )
            if pin_empleado is None:
                return
            if pin_empleado.strip() != "0000":
                return messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.", parent=top)

            motivo = simpledialog.askstring(
                "Justificar",
                "Motivo de la cancelación de este ticket:",
                parent=top
            )
            if not motivo or not motivo.strip():
                return messagebox.showwarning("Aviso", "Debe escribir un motivo para cancelar.", parent=top)

            if not messagebox.askyesno(
                "Confirmar",
                f"¿Seguro que desea cancelar la venta #{folio}?\nLos productos volverán al inventario.",
                parent=top
            ):
                return

            conn5 = db.conectar(); cursor5 = conn5.cursor()

            # Regresar artículos al stock (tabla lotes)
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

            cursor5.execute("DELETE FROM detalle_venta WHERE venta_id=?", (folio,))
            cursor5.execute("DELETE FROM ventas WHERE id=?", (folio,))

            # Registrar el movimiento en caja para que se refleje en Finanzas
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