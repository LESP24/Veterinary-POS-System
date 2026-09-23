import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from datetime import datetime
import calendar
from database import db
import config

class PestanaFinanzas(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)
        self.datos_corte = {} 
        self._migrar_bd()
        # Requerimiento 3: el panel no se construye de inmediato; primero se
        # muestra la pantalla de bloqueo y sólo se arma la UI real tras
        # validar el PIN de administrador.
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
    # REQUERIMIENTO 3: BLOQUEO DE SEGURIDAD (ÁREA RESTRINGIDA)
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
        
        tk.Button(f_top, text="📒 CUENTAS POR COBRAR E HISTORIAL DE ABONOS", bg="#e67e22", fg="white", font=("Segoe UI", 9, "bold"), command=self.abrir_cuentas_cobrar).pack(side="right", padx=20)
        
        self.f_fin_body = tk.Frame(self, bg="#F4F6F7"); self.f_fin_body.pack(fill="both", expand=True, padx=20)
        
        self.cargar_fechas_historial()
        self.cargar_finanzas()

    def cargar_fechas_historial(self):
        # Si el panel todavía está bloqueado (PIN no ingresado), el combo
        # de fechas ni siquiera existe todavía. main.py llama a este método
        # cada vez que se cambia de pestaña, así que hay que salir sin
        # hacer nada en vez de tronar.
        if not hasattr(self, "combo_fechas"):
            return

        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT date(fecha) FROM ventas UNION SELECT DISTINCT date(fecha) FROM movimientos_caja ORDER BY 1 DESC")
        self.combo_fechas['values'] = [r[0] for r in cursor.fetchall()]
        conn.close()
        if self.combo_fechas['values']: self.combo_fechas.current(0)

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
        Requerimiento 2: Ranking de rendimiento por Médico/Empleado del día.
        Muestra Médico, Cantidad de VENTAS (tickets, no de productos —
        un ticket con 15 productos cuenta como 1 venta) y el Total de
        dinero acumulado. Se va sumando venta por venta.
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

        # Cada renglón de "ventas" es UN ticket/venta completo, sin importar
        # cuántos productos o servicios contenga, así que agrupar y contar
        # filas de esta tabla ya da el número correcto de ventas por médico.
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
        # Misma protección: si el panel sigue bloqueado, self.f_fin_body
        # todavía no existe (se crea en setup_ui, tras el PIN).
        if not hasattr(self, "f_fin_body"):
            return

        if not fecha: fecha = datetime.now().strftime("%Y-%m-%d")
        fecha_mx = self.formatear_fecha_mx(fecha)
        for w in self.f_fin_body.winfo_children(): w.destroy()
        
        conn = db.conectar(); cursor = conn.cursor()
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago='EFECTIVO'", (fecha,))
        efvo = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago IN ('TARJETA', 'SMART POINT')", (fecha,))
        tarjeta = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago='TRANSFERENCIA'", (fecha,))
        trans = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(total) FROM ventas WHERE date(fecha)=? AND metodo_pago='OTROS'", (fecha,))
        otros = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(monto) FROM movimientos_caja WHERE date(fecha)=? AND tipo='INGRESO' AND motivo LIKE 'ABONO%'", (fecha,))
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

        # Guardamos los datos para la ventana del ticket
        self.datos_corte = {
            "fecha": fecha_mx, "fondo": fondo_fijo, "ingresos_efvo": ingresos_efectivo_total,
            "retiros": gastos_retiros, "cajon": total_en_cajon, "tarjeta": tarjeta,
            "trans": trans, "otros": otros, "utilidad": utilidad_neta,
            "a_retirar": ganancia_a_retirar, "total_ingresado": cochinito_total
        }

        # --- REDISEÑO: DASHBOARD FINANCIERO GERENCIAL ---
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

        # Botones de Acción Rediseñados
        f_botones_resumen = tk.Frame(f_dia, bg="#F4F6F7")
        f_botones_resumen.pack(pady=10, fill="x")
        tk.Button(f_botones_resumen, text="🖨️ IMPRIMIR CORTE Z (CIERRE DE DÍA)", bg="#E67E22", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=5, command=self.ver_corte_z).pack(side="left", padx=20, expand=True, anchor="e")
        tk.Button(f_botones_resumen, text="📋 VER PRODUCTOS VENDIDOS HOY", bg="#34495E", fg="white", font=("Segoe UI", 11, "bold"), padx=15, pady=5, command=self.ver_productos_vendidos_hoy).pack(side="left", padx=20, expand=True, anchor="w")

        f_split = tk.Frame(self.f_fin_body, bg="#F4F6F7")
        f_split.pack(fill="both", expand=True, pady=(5, 10))
        
        # El ranking por médico queda con ancho fijo y más angosto; el
        # espacio que libera se lo lleva el panel de detalles de movimientos.
        f_rank = tk.Frame(f_split, bg="white", bd=0, highlightbackground="#D5D8DC", highlightthickness=1, width=420)
        f_rank.pack(side="left", fill="y", padx=(0, 5))
        f_rank.pack_propagate(False)
        f_hist = tk.Frame(f_split, bg="white", bd=0, highlightbackground="#D5D8DC", highlightthickness=1)
        f_hist.pack(side="right", fill="both", expand=True, padx=(5, 0))

        self.construir_ranking(f_rank, cursor, fecha)

        lbl_hist_head = tk.Label(f_hist, text=f"📜 DETALLES DE MOVIMIENTOS ({fecha_mx})", font=("Segoe UI", 11, "bold"), bg="#34495E", fg="white", pady=8)
        lbl_hist_head.pack(fill="x")
        
        # --- AQUÍ PONES EL BOTÓN ANTES DE CREAR LA TABLA ---
        tk.Button(f_hist, text="❌ CANCELAR VENTA SELECCIONADA", bg="#c0392b", fg="white", font=("Segoe UI", 9, "bold"), command=self.cancelar_venta).pack(side="bottom", fill="x", padx=10, pady=5)
        
        # --- Requerimiento 2: la columna "Atiende" identifica claramente al empleado que realizó cada movimiento ---
        cols = ("ID", "Hora", "Atiende", "Tipo", "Detalle", "Monto")
        self.tree_h = ttk.Treeview(f_hist, columns=cols, show="headings", style="Premium.Treeview")
        self.tree_h.heading("ID", text="ID"); self.tree_h.column("ID", width=0, stretch=False) 
        self.tree_h.heading("Hora", text="Hora"); self.tree_h.column("Hora", width=60, anchor="center", stretch=False)
        self.tree_h.heading("Atiende", text="Atiende (Empleado)"); self.tree_h.column("Atiende", width=110, anchor="center", stretch=False)
        self.tree_h.heading("Tipo", text="Tipo"); self.tree_h.column("Tipo", width=110, anchor="center", stretch=False)
        self.tree_h.heading("Detalle", text="Detalle"); self.tree_h.column("Detalle", width=160, anchor="w", stretch=True) 
        self.tree_h.heading("Monto", text="Monto"); self.tree_h.column("Monto", width=90, anchor="center", stretch=False)
        
        self.tree_h.pack(fill="both", expand=True, padx=5, pady=5)
        self.tree_h.tag_configure("in", background="#EAFAF1", foreground="#145A32", font=("Segoe UI", 10)) 
        self.tree_h.tag_configure("out", background="#FDEDEC", foreground="#78281F", font=("Segoe UI", 10))
        self.tree_h.tag_configure("abono", background="#E8F8F5", foreground="#0E6655", font=("Segoe UI", 10, "bold"))
        self.tree_h.bind("<Double-1>", self.ver_detalles_venta)

        cursor.execute("SELECT id, time(fecha), folio, total, vendedor, metodo_pago FROM ventas WHERE date(fecha)=?", (fecha,))
        for vid, h, f, t, vend, pago in cursor.fetchall():
            cursor.execute("SELECT codigo_producto, cantidad, descripcion FROM detalle_venta WHERE venta_id=?", (vid,))
            lista_articulos = []
            for cod, cant, desc in cursor.fetchall():
                nombre = self.resolver_nombre_item(cursor, cod, desc)
                lista_articulos.append(f"{cant:g}x {nombre}")
            
            if pago == "SMART POINT": pago = "TARJETA"
            self.tree_h.insert("", "end", values=(vid, h, vend or "Gral", pago, ", ".join(lista_articulos), f"+${t:,.2f}"), tags=("in",))
        
        cursor.execute("SELECT time(fecha), motivo, monto, tipo FROM movimientos_caja WHERE date(fecha)=?", (fecha,))
        for h, m, mt, tipo_mov in cursor.fetchall(): 
            quien = "Caja"
            if "PAGO NÓMINA:" in m: quien = m.split("PAGO NÓMINA:")[1].split("(")[0].strip()
            elif "ABONO PROVEEDOR:" in m: quien = "Dueño"
            elif "ABONO de" in m: quien = "Cliente"

            if tipo_mov == 'RETIRO': self.tree_h.insert("", "end", values=("CAJA", h, quien, "RETIRO", m, f"-${mt:,.2f}"), tags=("out",))
            else: self.tree_h.insert("", "end", values=("CAJA", h, quien, "ABONO", m, f"+${mt:,.2f}"), tags=("abono",))
        
        conn.close()

    def ver_corte_z(self):
        try: fecha_corte = self.combo_fechas.get()
        except: fecha_corte = datetime.now().strftime("%Y-%m-%d")
        if not fecha_corte: fecha_corte = datetime.now().strftime("%Y-%m-%d")

        conn = db.conectar(); cursor = conn.cursor()

        # 1. Agrupar Ventas por Método de Pago
        cursor.execute("SELECT metodo_pago, SUM(total) FROM ventas WHERE date(fecha)=? GROUP BY metodo_pago", (fecha_corte,))
        ventas = cursor.fetchall()
        v_efectivo = 0; v_tarjeta = 0; v_transf = 0; v_otros = 0
        for metodo, monto in ventas:
            met = str(metodo).upper()
            if "EFECTIVO" in met: v_efectivo += monto
            elif "TARJ" in met: v_tarjeta += monto
            elif "TRANS" in met: v_transf += monto
            else: v_otros += monto

        # 2. Desglosar Movimientos Extra (Ingresos y Retiros)
        cursor.execute("SELECT tipo, motivo, monto FROM movimientos_caja WHERE date(fecha)=?", (fecha_corte,))
        movimientos = cursor.fetchall()
        
        abonos = 0.0; otros_ingresos = 0.0
        gastos_proveedores = 0.0; devoluciones = 0.0

        for tipo, motivo, monto in movimientos:
            mot = str(motivo).upper()
            if tipo == 'INGRESO':
                if "ABONO" in mot or "LIQUIDACI" in mot: abonos += monto
                else: otros_ingresos += monto
            elif tipo == 'RETIRO':
                if "DEVOLUCI" in mot or "CANCELAD" in mot: devoluciones += monto
                else: gastos_proveedores += monto # Comida, proveedores, retiros del cajero, etc.

        # 3. Cálculos Finales
        efectivo_caja_esperado = v_efectivo + abonos + otros_ingresos - gastos_proveedores - devoluciones
        total_digital = v_tarjeta + v_transf
        total_ingreso_real_dia = v_efectivo + v_tarjeta + v_transf + abonos + otros_ingresos

        # 4. Construir el Texto del Ticket Térmico
        t =  "🏥 CLINICA VETERINARIA BEETHOVEN\n"
        t += "==================================\n"
        t += "        CORTE DE CAJA Z\n"
        t += f"Fecha: {fecha_corte}\n"
        t += f"Hora:  {datetime.now().strftime('%H:%M:%S')}\n"
        t += "==================================\n"
        t += "    RESUMEN DE CAJA (EFECTIVO)\n"
        t += "----------------------------------\n"
        t += f"(+) Ventas Efvo:   ${v_efectivo:13,.2f}\n"
        t += f"(+) Abonos Deudas: ${abonos:13,.2f}\n"
        if otros_ingresos > 0:
            t += f"(+) Otros Ingresos:${otros_ingresos:13,.2f}\n"
        t += f"(-) Gastos/Pagos:  ${gastos_proveedores:13,.2f}\n"
        t += f"(-) Devoluciones:  ${devoluciones:13,.2f}\n"
        t += "----------------------------------\n"
        t += f"EFECTIVO EN CAJÓN: ${efectivo_caja_esperado:13,.2f}\n"
        t += "==================================\n"
        t += "    INGRESOS DIGITALES (BANCO)\n"
        t += "----------------------------------\n"
        t += f"Tarjetas:          ${v_tarjeta:13,.2f}\n"
        t += f"Transferencias:    ${v_transf:13,.2f}\n"
        t += "----------------------------------\n"
        t += f"TOTAL DIGITAL:     ${total_digital:13,.2f}\n"
        if v_otros > 0:
            t += f"\n* Fiar/Crédito Hoy: ${v_otros:,.2f}\n"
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
            movimientos_dia.append({'fecha': f, 'desc': f"Venta #{vid} ({met_corto})", 'monto': tot, 'signo': '+'})
            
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
            try:
                import os
                with open("corte_z_temp.txt", "w", encoding="utf-8") as f: f.write(t)
                os.startfile("corte_z_temp.txt", "print")
                messagebox.showinfo("OK", "Corte Z enviado a la impresora térmica.", parent=top)
            except Exception as e:
                messagebox.showerror("Error", f"No se pudo enviar a la impresora:\n{e}", parent=top)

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

    def cancelar_venta(self):
        sel = self.tree_h.selection()
        if not sel: return messagebox.showwarning("Aviso", "Seleccione una VENTA para cancelarla.")
        valores = self.tree_h.item(sel[0])["values"]
        
        if valores[3] not in ["EFECTIVO", "TARJETA", "TRANSFERENCIA", "CRÉDITO", "OTROS", "SMART POINT"]: 
            return messagebox.showwarning("Aviso", "Solo puede seleccionar ingresos/ventas para cancelar.")
        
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
            
            # 2. Obtener el monto original para que tu papá sepa de cuánto era la venta borrada
            monto_cancelado = str(valores[5]).replace('+$', '')
            
            # 3. Borrar la venta para limpiar las sumas
            cursor.execute("DELETE FROM detalle_venta WHERE venta_id=?", (valores[0],))
            cursor.execute("DELETE FROM ventas WHERE id=?", (valores[0],))
            
            # 4. CREAR EL RASTRO FANTASMA (Monto $0.00 para no afectar la caja, pero con el aviso en rojo)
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

        if "in" not in tags:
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

    # --- NUEVO: RESUMEN DE PRODUCTOS CON EL NOMBRE DEL VENDEDOR ---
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

    def abrir_cuentas_cobrar(self):
        # 1. Asegurar tabla de historial de abonos
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS abonos_clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nota_id INTEGER,
                fecha TEXT,
                monto REAL,
                cajero TEXT
            )
        """)
        conn.commit(); conn.close()

        top = tk.Toplevel(self)
        top.title("Estado de Cuenta y Créditos")
        top.geometry("1000x600")
        top.configure(bg="#F4F6F7")
        top.grab_set()

        tk.Label(top, text="💰 CONTROL DE CRÉDITOS Y ABONOS", font=("Segoe UI", 16, "bold"), bg="#27ae60", fg="white", anchor="w", padx=15, pady=8).pack(fill="x")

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

        # Encabezado del Estado de Cuenta
        f_info = tk.Frame(f_der, bg="#ecf0f1", padx=15, pady=15)
        f_info.pack(fill="x")
        
        lbl_cliente_nombre = tk.Label(f_info, text="Seleccione un cliente...", font=("Segoe UI", 14, "bold"), bg="#ecf0f1", fg="#2c3e50")
        lbl_cliente_nombre.pack(anchor="w")
        
        f_saldos = tk.Frame(f_info, bg="#ecf0f1")
        f_saldos.pack(fill="x", pady=(10, 0))
        tk.Label(f_saldos, text="Saldo Actual:", font=("Segoe UI", 12, "bold"), bg="#ecf0f1", fg="#7f8c8d").pack(side="left")
        lbl_saldo_actual = tk.Label(f_saldos, text="$0.00", font=("Segoe UI", 16, "bold"), bg="#ecf0f1", fg="#c0392b")
        lbl_saldo_actual.pack(side="left", padx=10)

        # Tabla de Deudas Específicas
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

        # ================= FOOTER DE ACCIONES =================
        f_footer_der = tk.Frame(f_der, bg="#e0e0e0", bd=1, relief="solid")
        f_footer_der.pack(fill="x", side="bottom", pady=10, padx=10)

        cliente_seleccionado = {"nombre": "", "saldo": 0}

        def registrar_abono():
            sel = tree_detalles.selection()
            if not sel: return messagebox.showwarning("Aviso", "Seleccione una deuda de la tabla para abonar.", parent=top)
            
            val = tree_detalles.item(sel[0])["values"]
            id_nota = val[0]; concepto = val[2]
            resta_actual = float(str(val[3]).replace("$", "").replace(",", ""))
            
            monto_abono = simpledialog.askfloat("Registrar Abono", f"Deuda: {concepto}\nResta: ${resta_actual:,.2f}\n\n¿Cuánto dinero está entregando el cliente HOY?", minvalue=0.1, maxvalue=resta_actual, parent=top)
            if not monto_abono: return
            
            conn2 = db.conectar(); cursor2 = conn2.cursor()
            
            # 1. Registrar el movimiento en caja para evitar robos
            motivo_caja = f"ABONO de {cliente_seleccionado['nombre']} (Folio {id_nota})"
            cursor2.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (datetime.now().isoformat(), "INGRESO", motivo_caja, monto_abono))
            
            # 2. Registrar en historial de abonos
            cursor2.execute("INSERT INTO abonos_clientes (nota_id, fecha, monto, cajero) VALUES (?,?,?,?)", (id_nota, datetime.now().isoformat(), monto_abono, "Caja General"))
            
            # 3. Actualizar la deuda
            nuevo_saldo = resta_actual - monto_abono
            if nuevo_saldo <= 0.01:
                cursor2.execute("UPDATE notas_clientes SET monto=0, estado='LIQUIDADO' WHERE id=?", (id_nota,))
                msg = f"¡Deuda liquidada por completo!\nSe ingresaron ${monto_abono:,.2f} a la caja."
            else:
                cursor2.execute("UPDATE notas_clientes SET monto=? WHERE id=?", (nuevo_saldo, id_nota))
                msg = f"Abono registrado exitosamente.\nSe ingresaron ${monto_abono:,.2f} a la caja.\nRestante: ${nuevo_saldo:,.2f}"
                
            conn2.commit(); conn2.close()
            messagebox.showinfo("Éxito", msg, parent=top)
            cargar_clientes(); mostrar_detalle(None)

        def liquidar_todo():
            if not cliente_seleccionado["nombre"]: return
            saldo_total = cliente_seleccionado["saldo"]
            if saldo_total <= 0: return
            
            if messagebox.askyesno("Liquidar Adeudo", f"¿El cliente {cliente_seleccionado['nombre']} va a pagar la totalidad de su deuda (${saldo_total:,.2f}) en este momento?", parent=top):
                conn3 = db.conectar(); cursor3 = conn3.cursor()
                
                # Ingreso de caja global
                cursor3.execute("INSERT INTO movimientos_caja (fecha, tipo, motivo, monto) VALUES (?,?,?,?)", (datetime.now().isoformat(), "INGRESO", f"LIQUIDACIÓN TOTAL de {cliente_seleccionado['nombre']}", saldo_total))
                
                # Marcar todas las notas como liquidadas
                cursor3.execute("UPDATE notas_clientes SET monto=0, estado='LIQUIDADO' WHERE cliente=? AND estado='PENDIENTE'", (cliente_seleccionado["nombre"],))
                
                conn3.commit(); conn3.close()
                messagebox.showinfo("Éxito", f"Se liquidó la deuda total.\nSe ingresaron ${saldo_total:,.2f} a la caja chica.", parent=top)
                cargar_clientes(); mostrar_detalle(None)

        tk.Button(f_footer_der, text="💵 Registrar Abono (Parcial)", bg="#f39c12", fg="white", font=("Segoe UI", 10, "bold"), command=registrar_abono, height=2).pack(side="left", expand=True, fill="x", padx=5, pady=5)
        tk.Button(f_footer_der, text="✅ Liquidar Adeudo Total", bg="#27ae60", fg="white", font=("Segoe UI", 10, "bold"), command=liquidar_todo, height=2).pack(side="left", expand=True, fill="x", padx=5, pady=5)

        # ================= LÓGICA =================
        def cargar_clientes(event=None):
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
            for r in cursor1.fetchall(): tree_clientes.insert("", "end", values=(r[0], f"${r[1]:,.2f}"))
            conn1.close()

        def mostrar_detalle(event):
            sel = tree_clientes.selection()
            if not sel:
                lbl_cliente_nombre.config(text="Seleccione un cliente..."); lbl_saldo_actual.config(text="$0.00")
                tree_detalles.delete(*tree_detalles.get_children())
                cliente_seleccionado.update({"nombre": "", "saldo": 0})
                return
                
            cliente = tree_clientes.item(sel[0])["values"][0]
            saldo_str = tree_clientes.item(sel[0])["values"][1]
            
            cliente_seleccionado.update({"nombre": cliente, "saldo": float(saldo_str.replace("$", "").replace(",", ""))})
            lbl_cliente_nombre.config(text=f"ESTADO DE CUENTA: {cliente}")
            lbl_saldo_actual.config(text=saldo_str)
            
            tree_detalles.delete(*tree_detalles.get_children())
            conn_det = db.conectar(); cursor_det = conn_det.cursor()
            cursor_det.execute("SELECT id, fecha, concepto, monto FROM notas_clientes WHERE cliente=? AND estado='PENDIENTE' ORDER BY fecha DESC", (cliente,))
            for r in cursor_det.fetchall():
                tree_detalles.insert("", "end", values=(r[0], r[1], r[2], f"${r[3]:,.2f}"))
            conn_det.close()

        e_buscar_cliente.bind("<KeyRelease>", cargar_clientes)
        tree_clientes.bind("<<TreeviewSelect>>", mostrar_detalle)
        
        cargar_clientes()