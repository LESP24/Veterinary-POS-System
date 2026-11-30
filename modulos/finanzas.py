import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from datetime import datetime
import calendar
from database import db
import config
from modulos import cortes, impresion

class PestanaFinanzas(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)
        self.datos_corte = {} 
        self._migrar_bd()
        # El panel no se construye de inmediato; primero se muestra la
        # pantalla de bloqueo y sólo se arma la UI real tras validar el PIN.
        self.mostrar_bloqueo()

    def _migrar_bd(self):
        """Agrega la columna 'descripcion' a detalle_venta si no existe."""
        conn = db.conectar(); cursor = conn.cursor()
        try:
            cursor.execute("ALTER TABLE detalle_venta ADD COLUMN descripcion TEXT")
            conn.commit()
        except Exception:
            pass
        conn.close()

    def resolver_nombre_item(self, cursor, codigo, descripcion=None):
        if descripcion:
            return descripcion
        if str(codigo).startswith("SERV_"):
            partes = str(codigo).split('_')
            return partes[1] if len(partes) > 1 else "SERVICIO"
        cursor.execute("SELECT nombre FROM productos WHERE codigo=?", (codigo,))
        p = cursor.fetchone()
        return p[0] if p else "Eliminado"

    def formatear_fecha_mx(self, fecha_iso):
        try:
            if not fecha_iso or fecha_iso == "N/A": return ""
            obj = datetime.strptime(fecha_iso, "%Y-%m-%d")
            return obj.strftime("%d/%m/%Y")
        except: return fecha_iso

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

    # =========================================================
    # BLOQUEO DE SEGURIDAD (ÁREA RESTRINGIDA)
    # =========================================================
    def mostrar_bloqueo(self):
        self.frame_bloqueo = tk.Frame(self, bg="#2C3E50")
        self.frame_bloqueo.pack(fill="both", expand=True)

        f_centro = tk.Frame(self.frame_bloqueo, bg="#2C3E50")
        f_centro.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(f_centro, text="🔒", font=("Segoe UI", 48), bg="#2C3E50", fg="#e67e22").pack(pady=(0, 10))
        tk.Label(f_centro, text="ÁREA RESTRINGIDA", font=("Segoe UI", 20, "bold"), bg="#2C3E50", fg="white").pack()
        tk.Label(f_centro, text="Este módulo contiene información financiera confidencial.\nSolo personal autorizado puede continuar.",
                 font=("Segoe UI", 10), bg="#2C3E50", fg="#BDC3C7", justify="center").pack(pady=(5, 20))

        tk.Button(f_centro, text="🔑 Ingresar PIN para desbloquear", bg="#27AE60", fg="white",
                  font=("Segoe UI", 12, "bold"), padx=20, pady=10, cursor="hand2",
                  command=self.desbloquear).pack()

    def desbloquear(self):
        pin = simpledialog.askstring("Acceso Restringido", "Ingrese el PIN de Administrador:", show='*', parent=self)
        if pin is None:
            return

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave='pin_admin'")
        res = cursor.fetchone()
        conn.close()
        pin_real = res[0] if res else "740909"

        if pin == pin_real:
            self.frame_bloqueo.destroy()
            self.setup_ui()
        else:
            messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.")

    def setup_ui(self):
        f_top = tk.Frame(self, bg="#F4F6F7", pady=10); f_top.pack(fill="x")
        tk.Label(f_top, text="Fecha:", bg="#F4F6F7", font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)
        self.combo_fechas = ttk.Combobox(f_top, state="readonly", font=("Segoe UI", 10)); self.combo_fechas.pack(side="left")
        self.combo_fechas.bind("<<ComboboxSelected>>", lambda e: self.cargar_finanzas(self.combo_fechas.get()))
        
        # NOTA: "Cuentas por Cobrar y Abonos" ahora vive en la pestaña CAJA,
        # para que los empleados no tengan que entrar a Finanzas.
        
        self.f_fin_body = tk.Frame(self, bg="#F4F6F7"); self.f_fin_body.pack(fill="both", expand=True, padx=20)
        
        self.cargar_fechas_historial()

    def cargar_fechas_historial(self):
        # Si el panel todavía está bloqueado (PIN no ingresado), el combo
        # de fechas ni siquiera existe todavía. main.py llama a este método
        # cada vez que se cambia de pestaña, así que hay que salir sin
        # hacer nada en vez de tronar.
        if not hasattr(self, "combo_fechas"):
            return

        hoy = datetime.now().strftime("%Y-%m-%d")
        previa = self.combo_fechas.get()   # respeta la fecha que se estaba viendo

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT date(fecha) FROM ventas UNION SELECT DISTINCT date(fecha) FROM movimientos_caja ORDER BY 1 DESC")
        fechas = [r[0] for r in cursor.fetchall() if r[0]]
        conn.close()

        # Hoy SIEMPRE aparece en la lista (aunque todavía no haya ventas)
        if hoy not in fechas: fechas.insert(0, hoy)
        self.combo_fechas['values'] = fechas

        # Si ya había una fecha elegida se conserva; si no, se abre en HOY
        self.combo_fechas.set(previa if previa in fechas else hoy)

        # El dashboard siempre coincide con la fecha del combo
        self.cargar_finanzas(self.combo_fechas.get())

    def editar_fondo(self, fecha_iso, actual_fondo):
        nuevo_fondo = simpledialog.askfloat("Fondo Inicial", f"Ingresa el fondo de caja con el que iniciaste el {self.formatear_fecha_mx(fecha_iso)}:", initialvalue=actual_fondo)
        if nuevo_fondo is not None:
            fecha_corta = fecha_iso[:10]
            clave_fondo = f"fondo_{fecha_corta}"
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT clave FROM configuracion WHERE clave=?", (clave_fondo,))
            if cursor.fetchone(): cursor.execute("UPDATE configuracion SET valor=? WHERE clave=?", (nuevo_fondo, clave_fondo))
            else: cursor.execute("INSERT INTO configuracion (clave, valor) VALUES (?, ?)", (clave_fondo, nuevo_fondo))
            conn.commit(); conn.close()
            self.cargar_finanzas(fecha_iso)

    def construir_ranking(self, parent, cursor, fecha):
        """
        Ranking de rendimiento por Médico/Empleado del día.
        Cuenta VENTAS (tickets), no productos, y suma el total vendido.
        """
        lbl_rank_head = tk.Label(parent, text="🏆 RANKING DE VENTAS DEL DÍA (POR MÉDICO)", font=("Segoe UI", 11, "bold"), bg="#2C3E50", fg="white", pady=8)
        lbl_rank_head.pack(fill="x")

        cols = ("Medico", "Cantidad", "Total")
        tree_rank = ttk.Treeview(parent, columns=cols, show="headings", style="Premium.Treeview")
        tree_rank.heading("Medico", text="Médico")
        tree_rank.heading("Cantidad", text="Cant. Ventas")
        tree_rank.heading("Total", text="Total Vendido")
        tree_rank.column("Medico", width=140, anchor="w")
        tree_rank.column("Cantidad", width=80, anchor="center")
        tree_rank.column("Total", width=90, anchor="center")
        tree_rank.pack(fill="both", expand=True, padx=5, pady=5)

        tree_rank.tag_configure("fila", background="white", foreground="#2C3E50", font=("Segoe UI", 10, "bold"))

        cursor.execute("""
            SELECT IFNULL(vendedor, 'General'), COUNT(*), SUM(total)
            FROM ventas
            WHERE date(fecha)=?
            GROUP BY IFNULL(vendedor, 'General')
            ORDER BY SUM(total) DESC
        """, (fecha,))
        filas_ranking = cursor.fetchall()

        if not filas_ranking:
            tk.Label(parent, text="Sin ventas registradas en esta fecha.", bg="white", fg="gray", font=("Segoe UI", 9, "italic")).pack(pady=15)
            return

        for vendedor, num_ventas, total_vend in filas_ranking:
            tree_rank.insert("", "end", values=(vendedor, num_ventas, f"${total_vend:,.2f}"), tags=("fila",))

    def cargar_finanzas(self, fecha=None):
        # Si el panel sigue bloqueado, self.f_fin_body todavía no existe.
        if not hasattr(self, "f_fin_body"):
            return

        if not fecha: fecha = datetime.now().strftime("%Y-%m-%d")
        fecha_mx = self.formatear_fecha_mx(fecha)
        for w in self.f_fin_body.winfo_children(): w.destroy()
        
        conn = db.conectar(); cursor = conn.cursor()
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago='EFECTIVO'", (fecha,))
        efvo = cursor.fetchone()[0] or 0
        
        # Tarjeta/Transferencia/Otros se guardan con referencia (ej. "TARJ. 1234"), por eso LIKE
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND (metodo_pago LIKE 'TARJ%' OR metodo_pago='SMART POINT')", (fecha,))
        tarjeta = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago LIKE 'TRANSF%'", (fecha,))
        trans = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago LIKE 'OTRO%'", (fecha,))
        otros = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto) FROM movimientos_caja WHERE date(fecha)=? AND tipo='INGRESO' AND (motivo LIKE 'ABONO%' OR motivo LIKE 'LIQUIDACI%')", (fecha,))
        ingresos_abonos = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto) FROM movimientos_caja WHERE date(fecha)=? AND tipo='RETIRO'", (fecha,))
        retiros = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT valor FROM configuracion WHERE clave=?", (f"fondo_{fecha[:10]}",))
        res_fondo = cursor.fetchone()
        fondo_fijo = float(res_fondo[0]) if res_fondo else 500.00
        
        ingresos_efectivo_total = efvo + ingresos_abonos
        gastos_retiros = retiros
        total_en_cajon = ingresos_efectivo_total - gastos_retiros + fondo_fijo
        ganancia_a_retirar = ingresos_efectivo_total - gastos_retiros 
        cochinito_total = ganancia_a_retirar + tarjeta + trans + otros

        cursor.execute("""
            SELECT dv.codigo_producto, dv.cantidad, dv.subtotal, p.costo_referencia
            FROM detalle_venta dv
            JOIN ventas v ON dv.venta_id = v.id
            LEFT JOIN productos p ON dv.codigo_producto = p.codigo
            WHERE date(v.fecha)=?
        """, (fecha,))
        
        utilidad_neta = 0.0
        for cod, cant, sub, costo in cursor.fetchall():
            if str(cod).startswith("SERV_"): utilidad_neta += float(sub) 
            else:
                c_unit = float(costo) if costo else 0.0
                utilidad_neta += (float(sub) - (c_unit * float(cant)))

        self.datos_corte = {
            "fecha": fecha_mx, "fondo": fondo_fijo, "ingresos_efvo": ingresos_efectivo_total,
            "retiros": gastos_retiros, "cajon": total_en_cajon, "tarjeta": tarjeta,
            "trans": trans, "otros": otros, "utilidad": utilidad_neta,
            "a_retirar": ganancia_a_retirar, "total_ingresado": cochinito_total
        }

        # --- DASHBOARD FINANCIERO GERENCIAL ---
        f_dia = tk.Frame(self.f_fin_body, bg="#F4F6F7")
        f_dia.pack(fill="x", pady=5)
        
        tk.Label(f_dia, text=f"📊 RESUMEN FINANCIERO DEL {fecha_mx}", font=("Segoe UI", 16, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(pady=(0, 10))

        f_tarjetas = tk.Frame(f_dia, bg="#F4F6F7")
        f_tarjetas.pack(fill="x", pady=5, padx=20)
        
        def crear_tarjeta_dash(parent, titulo, monto_str, color_borde, color_texto):
            card = tk.Frame(parent, bg="white", highlightbackground=color_borde, highlightthickness=2, bd=0)
            card.pack(side="left", fill="x", expand=True, padx=10)
            tk.Label(card, text=titulo, bg="white", fg="#7F8C8D", font=("Segoe UI", 10, "bold")).pack(pady=(15, 5))
            tk.Label(card, text=monto_str, bg="white", fg=color_texto, font=("Segoe UI", 22, "bold")).pack(pady=(0, 15))
            return card

        crear_tarjeta_dash(f_tarjetas, "💵 EFECTIVO (EN CAJÓN)", f"${total_en_cajon:,.2f}", "#BDC3C7", "#2C3E50")
        
        digitales = tarjeta + trans + otros
        crear_tarjeta_dash(f_tarjetas, "💳 DIGITALES (BANCO)", f"${digitales:,.2f}", "#BDC3C7", "#8E44AD")
        
        crear_tarjeta_dash(f_tarjetas, "💰 TOTAL INGRESADO HOY", f"${cochinito_total:,.2f}", "#3498DB", "#2980B9")
        
        crear_tarjeta_dash(f_tarjetas, "📈 UTILIDAD NETA", f"${utilidad_neta:,.2f}", "#2ECC71", "#27AE60")

        # Configuración de Fondo y Retiros
        f_alertas = tk.Frame(f_dia, bg="#F4F6F7")
        f_alertas.pack(pady=5)
        tk.Button(f_alertas, text=f"Fondo Inicial Configurado: ${fondo_fijo:,.2f} ✏️ EDITAR", command=lambda: self.editar_fondo(fecha, fondo_fijo), bg="#F4F6F7", fg="#7f8c8d", font=("Segoe UI", 9, "underline"), relief="flat", cursor="hand2").pack()
        
        if ganancia_a_retirar > 0: tk.Label(f_alertas, text=f"💰 DINERO A RETIRAR DE CAJA (EFECTIVO): ${ganancia_a_retirar:,.2f}", fg="#c0392b", font=("Segoe UI", 12, "bold"), bg="#F4F6F7").pack(pady=(5,0))
        elif ganancia_a_retirar < 0: tk.Label(f_alertas, text=f"⚠️ FALTANTE EN FONDO: ${abs(ganancia_a_retirar):,.2f}", fg="red", font=("Segoe UI", 12, "bold"), bg="#F4F6F7").pack(pady=(5,0))
        else: tk.Label(f_alertas, text="✅ CAJA EN CEROS (NO RETIRAR NADA)", fg="gray", font=("Segoe UI", 12, "bold"), bg="#F4F6F7").pack(pady=(5,0))

        # Botones de Acción
        f_botones_resumen = tk.Frame(f_dia, bg="#F4F6F7")
        f_botones_resumen.pack(pady=10, fill="x")
        tk.Button(f_botones_resumen, text="🖨️ IMPRIMIR CORTE Z (CIERRE DE DÍA)", bg="#E67E22", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=5, command=self.ver_corte_z).pack(side="left", padx=20, expand=True, anchor="e")
        tk.Button(f_botones_resumen, text="📋 VER PRODUCTOS VENDIDOS HOY", bg="#34495E", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=5, command=self.ver_productos_vendidos_hoy).pack(side="left", padx=20, expand=True, anchor="w")
        tk.Button(f_botones_resumen, text="🕒 CORTES DE TURNO", bg="#16A085", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=5, command=lambda: cortes.abrir_historial(self.winfo_toplevel())).pack(side="left", padx=20, expand=True, anchor="w")

        f_split = tk.Frame(self.f_fin_body, bg="#F4F6F7")
        f_split.pack(fill="both", expand=True, pady=(5, 10))
        
        f_rank = tk.Frame(f_split, bg="white", bd=0, highlightbackground="#D5D8DC", highlightthickness=1, width=420)
        f_rank.pack(side="left", fill="y", padx=(0, 5))
        f_rank.pack_propagate(False)
        f_hist = tk.Frame(f_split, bg="white", bd=0, highlightbackground="#D5D8DC", highlightthickness=1)
        f_hist.pack(side="right", fill="both", expand=True, padx=(5, 0))

        self.construir_ranking(f_rank, cursor, fecha)

        lbl_hist_head = tk.Label(f_hist, text=f"📜 DETALLES DE MOVIMIENTOS ({fecha_mx})", font=("Segoe UI", 11, "bold"), bg="#34495E", fg="white", pady=8)
        lbl_hist_head.pack(fill="x")
        
        tk.Button(f_hist, text="❌ CANCELAR VENTA SELECCIONADA", bg="#c0392b", fg="white", font=("Segoe UI", 9, "bold"), command=self.cancelar_venta).pack(side="bottom", fill="x", padx=10, pady=5)
        
        cols = ("ID", "Hora", "Atiende", "Tipo", "Detalle", "Monto")
        self.tree_h = ttk.Treeview(f_hist, columns=cols, show="headings", style="Premium.Treeview")
        self.tree_h.heading("ID", text="ID"); self.tree_h.column("ID", width=0, stretch=False) 
        self.tree_h.heading("Hora", text="Hora"); self.tree_h.column("Hora", width=70, anchor="center", stretch=False)
        self.tree_h.heading("Atiende", text="Atiende"); self.tree_h.column("Atiende", width=90, anchor="center", stretch=False)
        self.tree_h.heading("Tipo", text="Tipo"); self.tree_h.column("Tipo", width=110, anchor="center", stretch=False)
        self.tree_h.heading("Detalle", text="Detalle"); self.tree_h.column("Detalle", width=160, anchor="w", stretch=True) 
        self.tree_h.heading("Monto", text="Monto"); self.tree_h.column("Monto", width=90, anchor="center", stretch=False)
        
        self.tree_h.pack(fill="both", expand=True, padx=5, pady=5)
        self.tree_h.tag_configure("in", background="#EAFAF1", foreground="#145A32", font=("Segoe UI", 10)) 
        self.tree_h.tag_configure("out", background="#FDEDEC", foreground="#78281F", font=("Segoe UI", 10))
        self.tree_h.tag_configure("abono", background="#E8F8F5", foreground="#0E6655", font=("Segoe UI", 10, "bold"))
        # Ventas a crédito / con abono: NO son dinero cobrado, por eso color ámbar
        self.tree_h.tag_configure("credito", background="#FEF9E7", foreground="#9A7D0A", font=("Segoe UI", 10))
        self.tree_h.bind("<Double-1>", self.ver_detalles_venta)

        cursor.execute("SELECT id, time(fecha), folio, total, vendedor, metodo_pago FROM ventas WHERE date(fecha)=?", (fecha,))
        ventas_dia = cursor.fetchall()
        for vid, h, f, t, vend, pago in ventas_dia:
            cursor.execute("SELECT codigo_producto, cantidad, descripcion FROM detalle_venta WHERE venta_id=?", (vid,))
            lista_articulos = []
            for cod, cant, desc in cursor.fetchall():
                nombre = self.resolver_nombre_item(cursor, cod, desc)
                lista_articulos.append(f"{cant:g}x {nombre}")
            detalle = ", ".join(lista_articulos)

            if pago == "SMART POINT": pago = "TARJETA"
            pago_u = str(pago).upper()

            if pago_u.startswith("EMPLEADO"):
                quien_debe = str(pago).replace("EMPLEADO", "", 1).strip()
                self.tree_h.insert("", "end", values=(vid, h, vend or "Gral", "EMPLEADO", f"{detalle}  ➜ DEBE {quien_debe}: ${t:,.2f}", f"${t:,.2f}"), tags=("credito",))
            elif pago_u.startswith("CR"):
                # Fiado: aún no entra dinero
                self.tree_h.insert("", "end", values=(vid, h, vend or "Gral", "CRÉDITO", f"{detalle}  ➜ DEBE ${t:,.2f}", f"${t:,.2f}"), tags=("credito",))
            elif pago_u.startswith("ABONO"):
                # Venta con pago parcial: el dinero recibido aparece en su propia fila "ABONO"
                cursor.execute("SELECT SUM(monto) FROM movimientos_caja WHERE tipo='INGRESO' AND motivo LIKE ?", (f"ABONO de%Ticket {f}%",))
                abonado = cursor.fetchone()[0] or 0
                debe = max(t - abonado, 0)
                self.tree_h.insert("", "end", values=(vid, h, vend or "Gral", "VENTA ABONO", f"{detalle}  ➜ abonó ${abonado:,.2f}, DEBE ${debe:,.2f}", f"${t:,.2f}"), tags=("credito",))
            else:
                self.tree_h.insert("", "end", values=(vid, h, vend or "Gral", pago, detalle, f"+${t:,.2f}"), tags=("in",))
        
        cursor.execute("SELECT time(fecha), motivo, monto, tipo FROM movimientos_caja WHERE date(fecha)=?", (fecha,))
        for h, m, mt, tipo_mov in cursor.fetchall(): 
            quien = "Caja"
            if "PAGO NÓMINA:" in m: quien = m.split("PAGO NÓMINA:")[1].split("(")[0].strip()
            elif "ABONO PROVEEDOR:" in m: quien = "Dueño"
            elif "ABONO DE EMPLEADO" in m.upper(): quien = "Empleado"
            elif "ABONO de" in m or "LIQUIDACI" in m: quien = "Cliente"

            if tipo_mov == 'RETIRO': self.tree_h.insert("", "end", values=("CAJA", h, quien, "RETIRO", m, f"-${mt:,.2f}"), tags=("out",))
            else: self.tree_h.insert("", "end", values=("CAJA", h, quien, "ABONO", m, f"+${mt:,.2f}"), tags=("abono",))
        
        conn.close()

    def ver_corte_z(self):
        try: fecha_corte = self.combo_fechas.get()
        except: fecha_corte = datetime.now().strftime("%Y-%m-%d")
        if not fecha_corte: fecha_corte = datetime.now().strftime("%Y-%m-%d")

        conn = db.conectar(); cursor = conn.cursor()

        # 0. Fondo inicial del día (el mismo que usa el dashboard)
        cursor.execute("SELECT valor FROM configuracion WHERE clave=?", (f"fondo_{fecha_corte[:10]}",))
        res_fondo = cursor.fetchone()
        fondo = float(res_fondo[0]) if res_fondo else 500.00

        # 1. Agrupar Ventas por Método de Pago
        cursor.execute("SELECT metodo_pago, SUM(total) FROM ventas WHERE date(fecha)=? GROUP BY metodo_pago", (fecha_corte,))
        ventas = cursor.fetchall()
        v_efectivo = 0.0; v_tarjeta = 0.0; v_transf = 0.0; v_otros = 0.0
        v_credito = 0.0; v_abono_ventas = 0.0
        for metodo, monto in ventas:
            met = str(metodo).upper()
            if met.startswith("EMPLEADO"): v_credito += monto   # compra de empleado = adeudo, no dinero cobrado
            elif "EFECTIVO" in met: v_efectivo += monto
            elif "TARJ" in met or "SMART" in met: v_tarjeta += monto
            elif "TRANS" in met: v_transf += monto
            elif met.startswith("CR"): v_credito += monto
            elif met.startswith("ABONO"): v_abono_ventas += monto
            else: v_otros += monto   # OTRO: link, vales, cheque...

        # 2. Desglosar Movimientos Extra (Ingresos y Retiros)
        cursor.execute("SELECT tipo, motivo, monto FROM movimientos_caja WHERE date(fecha)=?", (fecha_corte,))
        movimientos = cursor.fetchall()
        
        abonos = 0.0; otros_ingresos = 0.0
        abonos_en_venta = 0.0   # lo que se abonó al momento de la venta a abono
        gastos_proveedores = 0.0; devoluciones = 0.0

        for tipo, motivo, monto in movimientos:
            mot = str(motivo).upper()
            if tipo == 'INGRESO':
                if "ABONO" in mot or "LIQUIDACI" in mot:
                    abonos += monto
                    if "TICKET" in mot: abonos_en_venta += monto
                else: otros_ingresos += monto
            elif tipo == 'RETIRO':
                if "DEVOLUCI" in mot or "CANCELAD" in mot: devoluciones += monto
                else: gastos_proveedores += monto # Comida, proveedores, retiros del cajero, etc.

        # 3. Cálculos Finales (AHORA incluyen el fondo inicial)
        efectivo_sin_fondo = v_efectivo + abonos + otros_ingresos - gastos_proveedores - devoluciones
        efectivo_caja_esperado = fondo + efectivo_sin_fondo
        total_digital = v_tarjeta + v_transf + v_otros
        total_ingreso_real_dia = v_efectivo + abonos + otros_ingresos + total_digital
        pendiente_hoy = max(v_credito + v_abono_ventas - abonos_en_venta, 0)
        hay_credito = (v_credito + v_abono_ventas) > 0

        # 4. Construir el Texto del Ticket Térmico
        t =  "🏥 CLINICA VETERINARIA BEETHOVEN\n"
        t += "==================================\n"
        t += "        CORTE DE CAJA Z\n"
        t += f"Fecha: {fecha_corte}\n"
        t += f"Hora:  {datetime.now().strftime('%H:%M:%S')}\n"
        t += "==================================\n"
        t += "    RESUMEN DE CAJA (EFECTIVO)\n"
        t += "----------------------------------\n"
        t += f"(+) Fondo Inicial: ${fondo:13,.2f}\n"
        t += f"(+) Ventas Efvo:   ${v_efectivo:13,.2f}\n"
        t += f"(+) Abonos Deudas: ${abonos:13,.2f}\n"
        if otros_ingresos > 0:
            t += f"(+) Otros Ingresos:${otros_ingresos:13,.2f}\n"
        t += f"(-) Gastos/Pagos:  ${gastos_proveedores:13,.2f}\n"
        t += f"(-) Devoluciones:  ${devoluciones:13,.2f}\n"
        t += "----------------------------------\n"
        t += f"EFECTIVO EN CAJÓN: ${efectivo_caja_esperado:13,.2f}\n"
        t += f"A RETIRAR (s/fondo)${efectivo_sin_fondo:13,.2f}\n"
        t += "==================================\n"
        t += "    INGRESOS DIGITALES (BANCO)\n"
        t += "----------------------------------\n"
        t += f"Tarjetas:          ${v_tarjeta:13,.2f}\n"
        t += f"Transferencias:    ${v_transf:13,.2f}\n"
        if v_otros > 0:
            t += f"Otros (vales/link):${v_otros:13,.2f}\n"
        t += "----------------------------------\n"
        t += f"TOTAL DIGITAL:     ${total_digital:13,.2f}\n"
        if hay_credito:
            t += f"\n* Fiado/Pendiente Hoy: ${pendiente_hoy:,.2f}\n"
            t += "  (no es dinero cobrado)\n"
        t += "==================================\n"
        t += f"INGRESO TOTAL DÍA: ${total_ingreso_real_dia:13,.2f}\n"
        t += "==================================\n\n"
        
        t += "      DETALLE DE MOVIMIENTOS\n"
        t += "----------------------------------\n"
        
        # Recopilar la Línea de Tiempo
        movimientos_dia = []
        cursor.execute("SELECT fecha, id, total, metodo_pago FROM ventas WHERE date(fecha)=?", (fecha_corte,))
        for f, vid, tot, met in cursor.fetchall():
            met_corto = str(met).split()[0][:6] 
            es_credito = str(met).upper().startswith(("CR", "ABONO", "EMPLEADO"))
            movimientos_dia.append({'fecha': f, 'desc': f"Venta #{vid} ({met_corto})", 'monto': tot, 'signo': '~' if es_credito else '+'})
            
        cursor.execute("SELECT fecha, tipo, motivo, monto FROM movimientos_caja WHERE date(fecha)=?", (fecha_corte,))
        for f, tipo, motivo, monto in cursor.fetchall():
            signo = '+' if tipo == 'INGRESO' else '-'
            movimientos_dia.append({'fecha': f, 'desc': str(motivo), 'monto': monto, 'signo': signo})
            
        conn.close()

        # Imprimir Cronológicamente
        movimientos_dia.sort(key=lambda x: x['fecha'])
        for m in movimientos_dia:
            hora = m['fecha'][11:16] if len(m['fecha']) >= 16 else "00:00"
            desc = m['desc'].ljust(17)[:17] 
            monto_str = f"{m['signo']}${m['monto']:,.2f}".rjust(9) 
            t += f"[{hora}] {desc} {monto_str}\n"

        if any(m['signo'] == '~' for m in movimientos_dia):
            t += "----------------------------------\n"
            t += "~ = venta a crédito (aún no cobrada)\n"
        t += "==================================\n"
        t += "       REVISION COMPLETADA\n\n\n"

        # 5. Interfaz Gráfica (El recibo amarillo)
        top = tk.Toplevel(self)
        top.title(f"Corte Z - {fecha_corte}")
        top.geometry("450x700")
        top.configure(bg="#F4F6F7")
        top.grab_set()

        f_papel = tk.Frame(top, bg="#FFF9C4", bd=1, relief="solid")
        f_papel.pack(fill="both", expand=True, padx=20, pady=15)

        scroll = tk.Scrollbar(f_papel)
        scroll.pack(side="right", fill="y")
        
        txt_widget = tk.Text(f_papel, font=("Courier New", 10, "bold"), bg="#FFF9C4", fg="#333333", bd=0, yscrollcommand=scroll.set, padx=10, pady=10)
        txt_widget.insert("1.0", t)
        txt_widget.config(state="disabled")
        txt_widget.pack(side="left", fill="both", expand=True)
        scroll.config(command=txt_widget.yview)

        # 6. Exportación
        def imprimir_corte():
            ok, err = impresion.imprimir_texto(t)
            if ok: messagebox.showinfo("OK", "Corte Z enviado a la impresora térmica.", parent=top)
            else: messagebox.showerror("Error", f"No se pudo enviar a la impresora:\n{err}", parent=top)

        def whatsapp_corte():
            telefono = simpledialog.askstring("WhatsApp", "Número del Administrador a 10 dígitos:", parent=top)
            if not telefono: return
            telefono = telefono.replace(" ", "").replace("-", "")
            if len(telefono) == 10: telefono = "52" + telefono

            from urllib.parse import quote
            import webbrowser
            try:
                texto_wa = f"```{t}```"
                webbrowser.open(f"https://web.whatsapp.com/send?phone={telefono}&text={quote(texto_wa)}")
            except:
                messagebox.showerror("Error", "No se pudo abrir WhatsApp Web.", parent=top)

        f_btns = tk.Frame(top, bg="#F4F6F7")
        f_btns.pack(fill="x", padx=20, pady=(0, 20))

        tk.Button(f_btns, text="📲 Enviar a WhatsApp", bg="#25D366", fg="white", font=("Segoe UI", 11, "bold"), command=whatsapp_corte, height=2, cursor="hand2").pack(side="left", expand=True, fill="x", padx=(0, 5))
        tk.Button(f_btns, text="🖨️ Imprimir Ticket", bg="#2980b9", fg="white", font=("Segoe UI", 11, "bold"), command=imprimir_corte, height=2, cursor="hand2").pack(side="left", expand=True, fill="x", padx=(5, 0))

    def _anular_deudas_de_venta(self, cursor, venta_id):
        """Al cancelar una venta, quita las deudas PENDIENTES que esa venta generó (clientes y empleados)."""
        cursor.execute("SELECT folio FROM ventas WHERE id=?", (venta_id,))
        r = cursor.fetchone()
        if not r or not r[0]: return
        folio = r[0]
        cursor.execute("DELETE FROM notas_clientes WHERE estado='PENDIENTE' AND concepto LIKE ?", (f"%Ticket {folio}",))
        try: cursor.execute("DELETE FROM deudas_empleados WHERE estado='PENDIENTE' AND concepto LIKE ?", (f"TICKET {folio}:%",))
        except Exception: pass

    def cancelar_venta(self):
        sel = self.tree_h.selection()
        if not sel: return messagebox.showwarning("Aviso", "Seleccione una VENTA para cancelarla.")
        valores = self.tree_h.item(sel[0])["values"]
        
        # Las filas de movimientos de caja llevan "CAJA" en la columna ID; solo se cancelan ventas
        if str(valores[0]) == "CAJA": 
            return messagebox.showwarning("Aviso", "Solo puede seleccionar ventas para cancelar.")
        
        # --- EL CANDADO: MOTIVO OBLIGATORIO ---
        motivo = simpledialog.askstring("Justificar Cancelación", 
                                        "Escribe el motivo por el cual cancelas esta venta:\n(Este mensaje aparecerá en el reporte del administrador)", 
                                        parent=self)
        
        if not motivo or len(motivo.strip()) < 3:
            return messagebox.showwarning("Aviso", "Operación abortada. Debes escribir un motivo real para poder cancelar.")

        if messagebox.askyesno("Confirmar Cancelación", f"Se anulará el ingreso y los productos regresarán al inventario.\n¿Seguro que deseas cancelar por: '{motivo}'?"):
            conn = db.conectar(); cursor = conn.cursor()
            
            # 1. Regresar productos al inventario
            cursor.execute("SELECT codigo_producto, cantidad FROM detalle_venta WHERE venta_id=?", (valores[0],))
            for cod, cant in cursor.fetchall():
                if not str(cod).startswith("SERV_"):
                    cursor.execute("SELECT id FROM lotes WHERE codigo_producto=? LIMIT 1", (cod,))
                    lote = cursor.fetchone()
                    if lote: cursor.execute("UPDATE lotes SET cantidad = cantidad + ? WHERE id=?", (cant, lote[0]))
                    else: cursor.execute("INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)", (cod, cant, "2030-01-01"))
            
            # 2. Monto original para que quede registrado de cuánto era la venta borrada
            monto_cancelado = str(valores[5]).replace('+', '').replace('$', '')
            
            # 3. Borrar la venta para limpiar las sumas
            self._anular_deudas_de_venta(cursor, valores[0])
            cursor.execute("DELETE FROM detalle_venta WHERE venta_id=?", (valores[0],))
            cursor.execute("DELETE FROM ventas WHERE id=?", (valores[0],))
            
            # 4. Rastro (Monto $0.00 para no afectar la caja, pero con el aviso en rojo)
            texto_alerta = f"🚨 VENTA CANCELADA (${monto_cancelado}): {motivo.strip()}"
            cursor.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", 
                           (datetime.now().isoformat(), "RETIRO", texto_alerta, 0.00))
            
            conn.commit(); conn.close()
            messagebox.showinfo("Éxito", "Venta cancelada. Se ha notificado en la bitácora."); self.cargar_finanzas(self.combo_fechas.get())

    def ver_detalles_venta(self, event):
        seleccion = self.tree_h.selection()
        if not seleccion: return
        item = self.tree_h.item(seleccion[0])
        valores = item['values']
        tags = item['tags']

        if not ("in" in tags or "credito" in tags):
            return messagebox.showwarning("Aviso", "Solo puede ver el detalle de una VENTA.\nLos abonos/retiros no tienen productos asociados.")

        folio_venta = valores[0]  
        fecha_mx = self.formatear_fecha_mx(self.combo_fechas.get())

        top = tk.Toplevel(self)
        top.title(f"Detalles de la Venta #{folio_venta}")
        top.geometry("650x500")
        top.configure(bg="#F4F6F7")
        top.grab_set()

        tk.Label(top, text=f"🧾 PRODUCTOS Y SERVICIOS - VENTA #{folio_venta}", font=("Segoe UI", 13, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(pady=10)
        tk.Label(top, text=f"Fecha: {fecha_mx}", font=("Segoe UI", 9), bg="#F4F6F7", fg="#7f8c8d").pack()

        columnas = ("ID", "Producto/Servicio", "Cant", "Precio Unit.", "Subtotal")
        tabla_detalles = ttk.Treeview(top, columns=columnas, show="headings")
        tabla_detalles.heading("ID", text="ID"); tabla_detalles.column("ID", width=0, stretch=False)
        tabla_detalles.heading("Producto/Servicio", text="Producto/Servicio"); tabla_detalles.column("Producto/Servicio", width=250, anchor="w")
        tabla_detalles.heading("Cant", text="Cant"); tabla_detalles.column("Cant", width=60, anchor="center")
        tabla_detalles.heading("Precio Unit.", text="Precio Unit."); tabla_detalles.column("Precio Unit.", width=100, anchor="center")
        tabla_detalles.heading("Subtotal", text="Subtotal"); tabla_detalles.column("Subtotal", width=100, anchor="center")

        def cargar_detalles():
            tabla_detalles.delete(*tabla_detalles.get_children())
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT dv.id, dv.codigo_producto, dv.cantidad, dv.subtotal, dv.precio_unitario, dv.descripcion FROM detalle_venta dv WHERE dv.venta_id=?", (folio_venta,))
            filas = cursor.fetchall()
            for did, cod, cant, sub, precio_u, desc in filas:
                nombre = self.resolver_nombre_item(cursor, cod, desc)
                precio_unit = precio_u if precio_u is not None else ((sub / cant) if cant else 0)
                tabla_detalles.insert("", "end", values=(did, nombre, f"{cant:g}", f"${precio_unit:,.2f}", f"${sub:,.2f}"))
            conn.close()
            
            if not filas: top.after(100, top.destroy)

        def procesar_devolucion():
            sel = tabla_detalles.selection()
            if not sel: return messagebox.showwarning("Aviso", "Seleccione un producto para devolver.", parent=top)
            item_sel = tabla_detalles.item(sel[0])['values']
            id_detalle, prod_nombre, cant_actual = item_sel[0], item_sel[1], float(item_sel[2])
            subtotal_actual = float(str(item_sel[4]).replace('$', '').replace(',', ''))
            precio_unitario = subtotal_actual / cant_actual 

            cant_a_devolver = cant_actual
            if cant_actual > 1:
                respuesta = simpledialog.askfloat("Devolución Parcial", f"Se detectaron {cant_actual:g} unidades de '{prod_nombre}'.\n¿Cuántas unidades deseas devolver?", initialvalue=cant_actual, minvalue=0.1, maxvalue=cant_actual, parent=top)
                if not respuesta: return 
                cant_a_devolver = respuesta

            monto_reembolso = cant_a_devolver * precio_unitario
            if not messagebox.askyesno("Confirmar Devolución", f"¿Devolver {cant_a_devolver:g}x {prod_nombre} y reembolsar ${monto_reembolso:,.2f}?", parent=top): return
            if not self.verificar_pin(): return

            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT codigo_producto FROM detalle_venta WHERE id=?", (id_detalle,))
            res_cod = cursor.fetchone()
            cod_real = res_cod[0] if res_cod else None

            if cod_real and not str(cod_real).startswith("SERV_"):
                cursor.execute("SELECT id FROM lotes WHERE codigo_producto=? LIMIT 1", (cod_real,))
                lote = cursor.fetchone()
                if lote: cursor.execute("UPDATE lotes SET cantidad = cantidad + ? WHERE id=?", (cant_a_devolver, lote[0]))
                else: cursor.execute("INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)", (cod_real, cant_a_devolver, "2030-01-01"))

            cursor.execute("UPDATE ventas SET total = total - ? WHERE id=?", (monto_reembolso, folio_venta))
            cursor.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (datetime.now().isoformat(), "RETIRO", f"DEVOLUCIÓN: {cant_a_devolver:g}x {prod_nombre} (Venta #{folio_venta})", monto_reembolso))

            if cant_a_devolver == cant_actual: cursor.execute("DELETE FROM detalle_venta WHERE id=?", (id_detalle,))
            else: cursor.execute("UPDATE detalle_venta SET cantidad = cantidad - ?, subtotal = subtotal - ? WHERE id=?", (cant_a_devolver, monto_reembolso, id_detalle))
            
            cursor.execute("SELECT COUNT(*) FROM detalle_venta WHERE venta_id=?", (folio_venta,))
            if cursor.fetchone()[0] == 0: cursor.execute("DELETE FROM ventas WHERE id=?", (folio_venta,))
            conn.commit(); conn.close()
            
            messagebox.showinfo("Éxito", f"Devolución de {cant_a_devolver:g}x {prod_nombre} procesada.\nSe generó un retiro de ${monto_reembolso:,.2f} en caja.", parent=top)
            self.cargar_finanzas(self.combo_fechas.get()); cargar_detalles()

        tk.Button(top, text="🔄 DEVOLVER PRODUCTO SELECCIONADO", bg="#e74c3c", fg="white", font=("Segoe UI", 11, "bold"), height=2, command=procesar_devolucion).pack(side="bottom", pady=15, fill="x", padx=20)
        tabla_detalles.pack(fill="both", expand=True, padx=15, pady=10)
        cargar_detalles()

    # --- RESUMEN DE PRODUCTOS CON EL NOMBRE DEL VENDEDOR ---
    def ver_productos_vendidos_hoy(self):
        fecha = self.combo_fechas.get() or datetime.now().strftime("%Y-%m-%d")
        fecha_mx = self.formatear_fecha_mx(fecha)

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("""
            SELECT dv.codigo_producto, dv.cantidad, dv.subtotal, p.costo_referencia, dv.descripcion, v.vendedor
            FROM detalle_venta dv
            JOIN ventas v ON dv.venta_id = v.id
            LEFT JOIN productos p ON dv.codigo_producto = p.codigo
            WHERE date(v.fecha)=?
        """, (fecha,))
        filas = cursor.fetchall()

        resumen = {}
        for cod, cant, sub, costo, desc, vendedor in filas:
            nombre = self.resolver_nombre_item(cursor, cod, desc)
            vend = vendedor if vendedor else "Gral"
            
            if str(cod).startswith("SERV_"):
                tipo = "Servicio"
                ganancia = float(sub) 
            else:
                tipo = "Producto"
                c_unit = float(costo) if costo else 0.0
                ganancia = float(sub) - (c_unit * float(cant))

            clave = (vend, nombre, tipo)
            if clave not in resumen: resumen[clave] = [0.0, 0.0, 0.0]
            resumen[clave][0] += float(cant)
            resumen[clave][1] += float(sub)
            resumen[clave][2] += ganancia
        conn.close()

        top = tk.Toplevel(self)
        top.title(f"Productos y Servicios Vendidos - {fecha_mx}")
        top.geometry("800x520")
        top.configure(bg="#F4F6F7")
        top.grab_set()

        tk.Label(top, text=f"📦 PRODUCTOS Y SERVICIOS VENDIDOS EL {fecha_mx}", font=("Segoe UI", 13, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(pady=10)

        cols = ("Atiende", "Nombre", "Tipo", "Cantidad", "Total Generado", "Ganancia")
        tree = ttk.Treeview(top, columns=cols, show="headings")
        tree.heading("Atiende", text="Atiende"); tree.column("Atiende", width=100, anchor="center")
        tree.heading("Nombre", text="Nombre"); tree.column("Nombre", width=220, anchor="w")
        tree.heading("Tipo", text="Tipo"); tree.column("Tipo", width=90, anchor="center")
        tree.heading("Cantidad", text="Cantidad"); tree.column("Cantidad", width=80, anchor="center")
        tree.heading("Total Generado", text="Total Generado"); tree.column("Total Generado", width=120, anchor="center")
        tree.heading("Ganancia", text="Ganancia"); tree.column("Ganancia", width=110, anchor="center")
        tree.pack(fill="both", expand=True, padx=15, pady=10)

        tree.tag_configure("prod", background="white", foreground="#2C3E50", font=("Segoe UI", 10))
        tree.tag_configure("serv", background="#EAF2F8", foreground="#1B4F72", font=("Segoe UI", 10, "bold"))

        total_vendido = 0.0
        total_ganancia = 0.0

        for (vend, nombre, tipo), (cant_total, sub_total, gan_total) in sorted(resumen.items(), key=lambda x: -x[1][1]):
            tree.insert("", "end", values=(vend, nombre, tipo, f"{cant_total:g}", f"${sub_total:,.2f}", f"${gan_total:,.2f}"), tags=("serv" if tipo == "Servicio" else "prod",))
            total_vendido += sub_total
            total_ganancia += gan_total

        if not resumen: tk.Label(top, text="No hay productos ni servicios vendidos en esta fecha.", bg="#F4F6F7", fg="gray", font=("Segoe UI", 10, "italic")).pack(pady=20)
        else:
            f_totales = tk.Frame(top, bg="#F4F6F7"); f_totales.pack(pady=5)
            tk.Label(f_totales, text=f"TOTAL VENDIDO: ${total_vendido:,.2f}", font=("Segoe UI", 11, "bold"), fg="#d35400", bg="#F4F6F7").pack(side="left", padx=15)
            tk.Label(f_totales, text=f"GANANCIA TOTAL: ${total_ganancia:,.2f}", font=("Segoe UI", 11, "bold"), fg="#27ae60", bg="#F4F6F7").pack(side="left", padx=15)

        tk.Button(top, text="CERRAR", bg="#7f8c8d", fg="white", font=("Segoe UI", 10, "bold"), command=top.destroy).pack(pady=10)