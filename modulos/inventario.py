import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from datetime import datetime, timedelta
import os
import shutil
from database import db
import config
from modulos import conteo

class PestanaInventario(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)

        # --- INICIO: NUEVA TABLA DE AUDITORÍA ---
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS movimientos_inventario (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT,
                codigo_producto TEXT,
                nombre_producto TEXT,
                tipo TEXT,
                cantidad REAL,
                stock_previo REAL,
                stock_nuevo REAL,
                usuario TEXT,
                motivo TEXT
            )
        """)
        conn.commit(); conn.close()
        # --- FIN: NUEVA TABLA DE AUDITORÍA ---

        self.setup_ui()

    def verificar_pin(self):
        pin = simpledialog.askstring("Seguridad", "Ingrese el PIN de Administrador:", show='*', parent=self)
        if not pin: return False
        
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave='pin_admin'")
        res = cursor.fetchone()
        conn.close()
        
        pin_real = res[0] if res else "1234"
        if pin == pin_real:
            return True
        else:
            messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.")
            return False

    def normalizar_fecha_db(self, texto_fecha):
        if not texto_fecha or texto_fecha.strip() == "": return "2030-01-01"
        texto_fecha = texto_fecha.strip().replace('/', '-')
        for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y"]:
            try: return datetime.strptime(texto_fecha, fmt).strftime("%Y-%m-%d")
            except ValueError: continue
        return "2030-01-01"

    def formatear_fecha_mx(self, fecha_iso):
        try:
            if not fecha_iso or fecha_iso == "N/A": return ""
            obj = datetime.strptime(fecha_iso, "%Y-%m-%d")
            return obj.strftime("%d/%m/%Y")
        except: return fecha_iso

    def setup_ui(self):
        # --- AGREGAR ESTO AQUI, AL PRINCIPIO ---
        self.crear_barra_herramientas_auditoria()

        f_top = tk.Frame(self, bg="#F4F6F7", pady=10, padx=10)
        f_top.pack(fill="x")
        f_top.columnconfigure(1, weight=1) 

        campos = [
            ("Código", 12), ("Nombre del Producto", 0), ("Laboratorio", 18),
            ("Costo", 8), ("P. Público", 8), ("P. Colega", 8),
            ("Mín", 5), ("Actual", 5), ("Caducidad", 11)
        ]
        
        self.entries = {}
        for i, (texto, ancho) in enumerate(campos):
            tk.Label(f_top, text=texto, bg="#F4F6F7", font=("Segoe UI", 9, "bold"), fg="#2C3E50").grid(row=0, column=i, padx=5, sticky="w")
            if ancho == 0: ent = tk.Entry(f_top, font=("Segoe UI", 10), bd=1, relief="solid"); ent.grid(row=1, column=i, padx=5, pady=5, sticky="ew")
            else: ent = tk.Entry(f_top, width=ancho, font=("Segoe UI", 10), bd=1, relief="solid"); ent.grid(row=1, column=i, padx=5, pady=5, sticky="w")

            if "Código" in texto: self.e_cod = ent
            elif "Nombre" in texto: self.e_nom = ent
            elif "Laboratorio" in texto: self.e_lab = ent
            elif "Costo" in texto: self.e_cost = ent
            elif "P. Público" in texto: self.e_pub = ent
            elif "P. Colega" in texto: self.e_col = ent
            elif "Mín" in texto: self.e_min = ent
            elif "Actual" in texto: self.e_stock = ent
            elif "Caducidad" in texto: self.e_cad = ent

        f_btns = tk.Frame(f_top, bg="#F4F6F7")
        f_btns.grid(row=1, column=len(campos), padx=15, sticky="e")
        
        def mk_btn(txt, col, cmd): tk.Button(f_btns, text=txt, bg=col, fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, command=cmd).pack(side="left", padx=2)
        
        # --- BOTONES SUPERIORES ACTUALIZADOS ---
        mk_btn("GUARDAR", "#27AE60", self.guardar_producto)
        mk_btn("LIMPIAR", "#2980B9", self.limpiar_form_manual)
        mk_btn("ELIMINAR", "#C0392B", self.eliminar_producto)
        mk_btn("USB", "#8E44AD", self.respaldar_usb)
        mk_btn("📊 ROTACIÓN", "#F39C12", self.abrir_reporte_rotacion) 
        mk_btn("🏕️ USO INTERNO", "#16A085", self.abrir_uso_interno) # <-- NUEVO BOTÓN
        mk_btn("📋 CONTEO", "#2471A3", self.abrir_conteo)

        # --- BARRA DE BÚSQUEDA ---
        f_search = tk.Frame(self, bg="#F4F6F7", padx=15, pady=5)
        f_search.pack(fill="x")
        
        tk.Label(f_search, text="🔍 Buscar Producto (Código o Nombre):", bg="#F4F6F7", font=("Segoe UI", 10, "bold"), fg="#2C3E50").pack(side="left")
        self.e_buscar_inv = ttk.Entry(f_search, font=("Segoe UI", 11))
        self.e_buscar_inv.pack(side="left", fill="x", expand=True, padx=10)
        self.e_buscar_inv.bind("<KeyRelease>", lambda e: self.cargar_inventario_completo(self.e_buscar_inv.get().strip()))

        # --- TABLA DE INVENTARIO ---
        cols_inv = ("Cod", "Nom", "Lab", "Costo", "Pub", "Col", "Stock", "Cad")
        self.tree_inv = ttk.Treeview(self, columns=cols_inv, show="headings")
        headers = ["CÓDIGO", "NOMBRE DEL PRODUCTO", "LABORATORIO", "COSTO", "P. PÚBLICO", "P. COLEGA", "STOCK", "CADUCIDAD"]
        widths = [90, 400, 150, 80, 80, 80, 60, 100]
        
        for i, col in enumerate(cols_inv):
            self.tree_inv.heading(col, text=headers[i])
            self.tree_inv.column(col, width=widths[i], anchor="center")
        
        self.tree_inv.column("Nom", anchor="w")
        self.tree_inv.pack(fill="both", expand=True, padx=15, pady=5)
        
        self.tree_inv.tag_configure("agotado", background="#FFCDD2", foreground="black") 
        self.tree_inv.tag_configure("por_caducar", background="#FFE0B2", foreground="black") 
        self.tree_inv.tag_configure("bajo", background="#FFF9C4", foreground="black") 
        self.tree_inv.tag_configure("caducado", background="#D32F2F", foreground="white") 
        self.tree_inv.tag_configure("normal", background="white", foreground="#2C3E50") 
        
        self.tree_inv.bind("<Double-1>", self.llenar_form_inv)
        
        # --- LEYENDA INTERACTIVA (FILTROS POR COLOR) ---
        f_legend = tk.Frame(self, bg="#2C3E50", pady=5)
        f_legend.pack(fill="x")
        
        def mk_leg(txt, col, tag_name, fg="black"):
            lbl = tk.Label(f_legend, text=f"  {txt}  ", bg=col, fg=fg, font=("Segoe UI", 9, "bold"), cursor="hand2")
            lbl.pack(side="left", padx=10)
            lbl.bind("<Button-1>", lambda e, t=tag_name: self.cargar_inventario_completo(self.e_buscar_inv.get().strip(), filtro_estado=t))
            
        tk.Label(f_legend, text="FILTRAR POR ESTADO (CLIC):", bg="#2C3E50", fg="white", font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)
        
        mk_leg("AGOTADO (0 STOCK)", "#FFCDD2", "agotado")
        mk_leg("POR CADUCAR (60 DÍAS)", "#FFE0B2", "por_caducar")
        mk_leg("STOCK BAJO", "#FFF9C4", "bajo")
        mk_leg("¡YA CADUCÓ!", "#D32F2F", "caducado", "white")

        lbl_todos = tk.Label(f_legend, text=" 🔄 VER TODOS ", bg="#3498db", fg="white", font=("Segoe UI", 9, "bold"), cursor="hand2")
        lbl_todos.pack(side="right", padx=15)
        lbl_todos.bind("<Button-1>", lambda e: self.cargar_inventario_completo(self.e_buscar_inv.get().strip(), filtro_estado=None))

        self.cargar_inventario_completo()

    def cargar_inventario_completo(self, query="", filtro_estado=None):
        for i in self.tree_inv.get_children(): self.tree_inv.delete(i)
        hoy = datetime.now().date()
        limite = hoy + timedelta(days=60)

        conn = db.conectar(); cursor = conn.cursor()
        
        if query:
            sql = """SELECT p.codigo, p.nombre, p.laboratorio, p.costo_referencia, p.precio_publico, p.precio_mayoreo, SUM(IFNULL(l.cantidad, 0)), p.stock_minimo, MIN(l.fecha_caducidad)
                FROM productos p LEFT JOIN lotes l ON p.codigo = l.codigo_producto 
                WHERE p.codigo LIKE ? OR p.nombre LIKE ?
                GROUP BY p.codigo"""
            cursor.execute(sql, (f"%{query}%", f"%{query}%"))
        else:
            sql = """SELECT p.codigo, p.nombre, p.laboratorio, p.costo_referencia, p.precio_publico, p.precio_mayoreo, SUM(IFNULL(l.cantidad, 0)), p.stock_minimo, MIN(l.fecha_caducidad)
                FROM productos p LEFT JOIN lotes l ON p.codigo = l.codigo_producto GROUP BY p.codigo"""
            cursor.execute(sql)
            
        rows = cursor.fetchall()
        conn.close()

        for row in rows:
            stock = row[6]
            try: st_min = int(row[7])
            except: st_min = 1
            cad_str = row[8]
            
            tag = "normal"
            fecha_prod = None
            if cad_str and cad_str != "N/A":
                try: fecha_prod = datetime.strptime(cad_str, "%Y-%m-%d").date()
                except: pass

            if stock == 0: tag = "agotado"
            elif fecha_prod:
                if fecha_prod < hoy: tag = "caducado"
                elif fecha_prod <= limite: tag = "por_caducar"
                elif stock <= st_min: tag = "bajo"
            elif stock <= st_min: tag = "bajo"
            
            if filtro_estado and tag != filtro_estado:
                continue
                
            try: cost = f"${float(row[3]):.2f}"; pub = f"${float(row[4]):.2f}"; col = f"${float(row[5]):.2f}"
            except: cost=pub=col="$0.00"
            
            vals = (row[0], row[1], row[2], cost, pub, col, stock, self.formatear_fecha_mx(cad_str))
            self.tree_inv.insert("", "end", values=vals, tags=(tag,))

    def llenar_form_inv(self, event):
        sel = self.tree_inv.selection()
        if not sel: return
        vals = self.tree_inv.item(sel[0])["values"]
        cod = vals[0]
        
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT * FROM productos WHERE codigo=?", (str(cod),))
        p = cursor.fetchone()
        conn.close()

        if p:
            self.limpiar_form_manual()
            self.e_cod.insert(0, p[0]); self.e_nom.insert(0, p[1]); self.e_lab.insert(0, p[3] or "")
            self.e_cost.insert(0, p[4]); self.e_pub.insert(0, p[5]); self.e_col.insert(0, p[6])
            self.e_min.insert(0, p[7]); self.e_stock.insert(0, vals[6])
            
            fecha_mx = vals[7]
            if fecha_mx and fecha_mx != "N/A":
                try: self.e_cad.insert(0, datetime.strptime(fecha_mx, "%d/%m/%Y").strftime("%Y-%m-%d"))
                except: self.e_cad.insert(0, "")
            else: self.e_cad.insert(0, "") 
            
    def limpiar_form_manual(self):
        for e in [self.e_cod, self.e_nom, self.e_lab, self.e_cost, self.e_pub, self.e_col, self.e_min, self.e_cad, self.e_stock]: e.delete(0, tk.END)

    def guardar_producto(self):
        try:
            codigo = self.e_cod.get()
            if not codigo: return
            
            try: n_st = int(self.e_stock.get())
            except: n_st = 0
            
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT SUM(cantidad) FROM lotes WHERE codigo_producto=?", (codigo,))
            res = cursor.fetchone()
            stock_actual = res[0] if res and res[0] else 0
            conn.close()
            
            if n_st < stock_actual:
                if not self.verificar_pin():
                    return 
            
            try: cost=float(self.e_cost.get()); col=float(self.e_col.get()); pub=float(self.e_pub.get()); st_min=int(self.e_min.get())
            except: cost=0; col=0; pub=0; st_min=1
            
            if col < cost * 1.5:
                if not messagebox.askyesno("Alerta", f"Precio Colega bajo.\nCosto: {cost}\nSugerido: {cost*1.5}\n¿Guardar?"): return

            nombre = self.e_nom.get()
            vals = (codigo, nombre, 'General', self.e_lab.get(), cost, pub, col, st_min)
            fecha_final = self.normalizar_fecha_db(self.e_cad.get())
            
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("INSERT OR REPLACE INTO productos VALUES (?,?,?,?,?,?,?,?)", vals)
            cursor.execute("DELETE FROM lotes WHERE codigo_producto=?", (codigo,))
            cursor.execute("INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?, ?, ?)", (codigo, n_st, fecha_final))
            conn.commit(); conn.close()

            # --- AUDITORÍA: registrar el ajuste de stock hecho desde este formulario ---
            if n_st != stock_actual:
                tipo_mov = "ENTRADA" if n_st > stock_actual else "SALIDA"
                cantidad_mov = abs(n_st - stock_actual)
                self.registrar_movimiento(codigo, nombre, tipo_mov, cantidad_mov, stock_actual, n_st, "Almacén", "Alta/Edición manual de producto (Guardar)")

            self.cargar_inventario_completo(self.e_buscar_inv.get().strip())
            self.limpiar_form_manual()
        except Exception as e: messagebox.showerror("Error", str(e))

    def eliminar_producto(self):
        if not self.verificar_pin(): return 
        
        if messagebox.askyesno("Borrar", "¿Eliminar este producto permanentemente de la base de datos?"):
            codigo = self.e_cod.get()
            nombre = self.e_nom.get()

            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT SUM(cantidad) FROM lotes WHERE codigo_producto=?", (codigo,))
            res = cursor.fetchone()
            stock_previo = res[0] if res and res[0] else 0

            cursor.execute("DELETE FROM lotes WHERE codigo_producto=?", (codigo,))
            cursor.execute("DELETE FROM productos WHERE codigo=?", (codigo,))
            conn.commit(); conn.close()

            # --- AUDITORÍA: registrar la baja total del producto ---
            self.registrar_movimiento(codigo, nombre, "SALIDA", stock_previo, stock_previo, 0, "Admin", "Eliminación total del producto")
            
            self.cargar_inventario_completo(self.e_buscar_inv.get().strip())
            self.limpiar_form_manual()

    def respaldar_usb(self):
        path = filedialog.askdirectory()
        if path: shutil.copy("veterinaria.db", os.path.join(path, f"respaldo_{datetime.now().strftime('%Y%m%d')}.db")); messagebox.showinfo("OK", "Respaldo listo")
        
    def abrir_reporte_rotacion(self):
        top = tk.Toplevel(self)
        top.title("Análisis de Rotación de Inventario")
        top.geometry("900x450")
        top.configure(bg="#F4F6F7")
        top.transient(self)
        top.grab_set()

        top.update_idletasks()
        x = (top.winfo_screenwidth() // 2) - (900 // 2)
        y = (top.winfo_screenheight() // 2) - (450 // 2)
        top.geometry(f"+{x}+{y}")

        f_izq = tk.LabelFrame(top, text="🌟 LOS MÁS VENDIDOS (Top 15)", font=("Segoe UI", 11, "bold"), bg="#F4F6F7", fg="#27ae60", padx=10, pady=10)
        f_izq.pack(side="left", fill="both", expand=True, padx=10, pady=10)

        f_der = tk.LabelFrame(top, text="⚠️ PRODUCTOS ESTANCADOS (Sin movimiento)", font=("Segoe UI", 11, "bold"), bg="#F4F6F7", fg="#c0392b", padx=10, pady=10)
        f_der.pack(side="right", fill="both", expand=True, padx=10, pady=10)

        # TABLA IZQUIERDA
        tree_top = ttk.Treeview(f_izq, columns=("Desc", "Cant", "Total"), show="headings", height=15)
        tree_top.heading("Desc", text="PRODUCTO")
        tree_top.heading("Cant", text="CANT. VENDIDA")
        tree_top.heading("Total", text="INGRESOS")
        tree_top.column("Desc", width=180)
        tree_top.column("Cant", width=90, anchor="center")
        tree_top.column("Total", width=90, anchor="center")
        tree_top.pack(fill="both", expand=True)

        # TABLA DERECHA
        tree_bad = ttk.Treeview(f_der, columns=("Desc", "Stock", "Vendidos"), show="headings", height=15)
        tree_bad.heading("Desc", text="PRODUCTO")
        tree_bad.heading("Stock", text="STOCK ACTUAL")
        tree_bad.heading("Vendidos", text="VENDIDOS")
        tree_bad.column("Desc", width=200)
        tree_bad.column("Stock", width=90, anchor="center")
        tree_bad.column("Vendidos", width=90, anchor="center")
        tree_bad.pack(fill="both", expand=True)

        try:
            conn = db.conectar()
            cursor = conn.cursor()

            # Consulta 1: Más vendidos 
            cursor.execute("""
                SELECT IFNULL(p.nombre, d.descripcion), SUM(d.cantidad) as total_vendido, SUM(d.subtotal) as total_dinero
                FROM detalle_venta d
                LEFT JOIN productos p ON d.codigo_producto = p.codigo
                WHERE d.codigo_producto NOT LIKE 'SERV_%'
                GROUP BY d.codigo_producto
                ORDER BY total_vendido DESC
                LIMIT 15
            """)
            for r in cursor.fetchall():
                tree_top.insert("", "end", values=(r[0], int(r[1]), f"${r[2]:,.2f}"))

            # Consulta 2: Estancados 
            cursor.execute("""
                SELECT p.nombre, SUM(IFNULL(l.cantidad, 0)) as stock_actual, IFNULL((SELECT SUM(cantidad) FROM detalle_venta WHERE codigo_producto = p.codigo), 0) as total_vendido
                FROM productos p
                LEFT JOIN lotes l ON p.codigo = l.codigo_producto
                WHERE p.codigo NOT LIKE 'SERV_%'
                GROUP BY p.codigo
                HAVING stock_actual > 0
                ORDER BY total_vendido ASC, stock_actual DESC
                LIMIT 15
            """)
            for r in cursor.fetchall():
                tree_bad.insert("", "end", values=(r[0], int(r[1]), int(r[2])))

            conn.close()
        except Exception as e:
            messagebox.showerror("Error", f"Ocurrió un error al cargar las estadísticas:\n{e}", parent=top)

    # --- NUEVA FUNCION: USO INTERNO Y CAMPAÑAS ---
    def abrir_uso_interno(self):
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS salidas_internas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo_producto TEXT,
                nombre_producto TEXT,
                cantidad REAL,
                motivo TEXT,
                fecha TEXT,
                estado TEXT
            )
        """)
        conn.commit(); conn.close()

        top = tk.Toplevel(self)
        top.title("Uso Interno y Campañas (Vales de Salida)")
        top.geometry("850x580")
        top.configure(bg="#F4F6F7")
        top.grab_set()

        tk.Label(top, text="🏕️ MATERIAL PARA CAMPAÑAS Y USO INTERNO", font=("Segoe UI", 13, "bold"), bg="#F4F6F7", fg="#2C3E50").pack(pady=10)

        # --- PANEL SUPERIOR: TÚ REGISTRAS LO QUE AGARRAS ---
        f_reg = tk.LabelFrame(top, text="1. Registrar material que tomaste (Sin contraseña)", font=("Segoe UI", 10, "bold"), bg="#F4F6F7", padx=10, pady=10)
        f_reg.pack(fill="x", padx=15, pady=5)

        # 1. El Buscador Inteligente (Combobox)
        tk.Label(f_reg, text="🔍 Buscar (Código o Nombre):", bg="#F4F6F7", font=("Segoe UI", 9)).grid(row=0, column=0, padx=5, sticky="w")
        e_buscar = ttk.Combobox(f_reg, font=("Segoe UI", 10), width=35)
        e_buscar.grid(row=1, column=0, padx=5)

        def actualizar_busqueda(event):
            query = e_buscar.get().strip()
            # No buscar si escribe menos de 2 letras o si usa las flechas del teclado
            if len(query) < 2 or event.keysym in ('Up', 'Down', 'Return', 'Left', 'Right'): return 
            
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT codigo, nombre FROM productos WHERE codigo LIKE ? OR nombre LIKE ? LIMIT 15", (f"%{query}%", f"%{query}%"))
            e_buscar['values'] = [f"{r[0]} | {r[1]}" for r in cursor.fetchall()]
            conn.close()

        e_buscar.bind("<KeyRelease>", actualizar_busqueda)

        # 2. Cantidad y Motivo
        tk.Label(f_reg, text="Cantidad:", bg="#F4F6F7", font=("Segoe UI", 9)).grid(row=0, column=1, padx=5, sticky="w")
        e_cant = ttk.Entry(f_reg, font=("Segoe UI", 10), width=10)
        e_cant.grid(row=1, column=1, padx=5)

        tk.Label(f_reg, text="Motivo / Campaña:", bg="#F4F6F7", font=("Segoe UI", 9)).grid(row=0, column=2, padx=5, sticky="w")
        e_motivo = ttk.Entry(f_reg, font=("Segoe UI", 10), width=30)
        e_motivo.grid(row=1, column=2, padx=5)

        def registrar_pendiente():
            seleccion = e_buscar.get().strip()
            # Extraemos mágicamente solo el código (lo que está antes del ' | ')
            cod = seleccion.split(" | ")[0] if " | " in seleccion else seleccion
            
            motivo = e_motivo.get().strip()
            try: cant = float(e_cant.get())
            except: return messagebox.showwarning("Error", "Cantidad inválida.", parent=top)
            
            if not cod or not motivo: return messagebox.showwarning("Error", "Llena todos los campos.", parent=top)

            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT nombre FROM productos WHERE codigo=?", (cod,))
            prod = cursor.fetchone()
            if not prod:
                conn.close(); return messagebox.showwarning("Error", "El código no existe en el inventario.", parent=top)
            
            cursor.execute("INSERT INTO salidas_internas (codigo_producto, nombre_producto, cantidad, motivo, fecha, estado) VALUES (?,?,?,?,?,?)",
                           (cod, prod[0], cant, motivo, datetime.now().strftime("%Y-%m-%d %H:%M"), "PENDIENTE"))
            conn.commit(); conn.close()
            
            messagebox.showinfo("Listo", f"Registraste que tomaste {cant}x {prod[0]}.\nQueda pendiente a autorizacion.", parent=top)
            e_buscar.set(''); e_cant.delete(0, tk.END); e_motivo.delete(0, tk.END)
            cargar_pendientes()

        tk.Button(f_reg, text="AGREGAR A PENDIENTES", bg="#3498db", fg="white", font=("Segoe UI", 9, "bold"), command=registrar_pendiente).grid(row=1, column=3, padx=15)

        f_tabla = tk.LabelFrame(top, text="2. Lista de productos pendientes de descontar (seleccione uno o varios, o ninguno para autorizar todos)", font=("Segoe UI", 10, "bold"), bg="#F4F6F7", padx=10, pady=10)
        f_tabla.pack(fill="both", expand=True, padx=15, pady=10)

        cols = ("ID", "Fecha", "Código", "Producto", "Cant", "Motivo", "Estado")
        tree_sal = ttk.Treeview(f_tabla, columns=cols, show="headings", selectmode="extended")
        tree_sal.heading("ID", text="ID"); tree_sal.column("ID", width=0, stretch=False)
        tree_sal.heading("Fecha", text="Fecha"); tree_sal.column("Fecha", width=120, anchor="center")
        tree_sal.heading("Código", text="Código"); tree_sal.column("Código", width=90, anchor="center")
        tree_sal.heading("Producto", text="Producto"); tree_sal.column("Producto", width=200, anchor="w")
        tree_sal.heading("Cant", text="Cant"); tree_sal.column("Cant", width=60, anchor="center")
        tree_sal.heading("Motivo", text="Motivo"); tree_sal.column("Motivo", width=200, anchor="w")
        tree_sal.heading("Estado", text="Estado"); tree_sal.column("Estado", width=100, anchor="center")
        tree_sal.pack(fill="both", expand=True)

        tree_sal.tag_configure("PENDIENTE", background="#FCF3CF", foreground="#9C640C")

        def cargar_pendientes():
            tree_sal.delete(*tree_sal.get_children())
            conn = db.conectar(); cursor = conn.cursor()
            cursor.execute("SELECT id, fecha, codigo_producto, nombre_producto, cantidad, motivo, estado FROM salidas_internas WHERE estado='PENDIENTE'")
            for r in cursor.fetchall():
                tree_sal.insert("", "end", values=(r[0], r[1], r[2], r[3], f"{r[4]:g}", r[5], r[6]), tags=(r[6],))
            conn.close()

        def verificar_pin_admin_local():
            """
            Requerimiento 4: pide el PIN de administrador (740909) antes de
            autorizar cualquier salida de inventario.
            """
            pin = simpledialog.askstring("Autorización", "Ingrese el PIN de Administrador:", show='*', parent=top)
            if not pin:
                return False
            conn_pin = db.conectar(); cursor_pin = conn_pin.cursor()
            cursor_pin.execute("SELECT valor FROM configuracion WHERE clave='pin_admin'")
            res_pin = cursor_pin.fetchone()
            conn_pin.close()
            pin_real = res_pin[0] if res_pin else "740909"
            if pin == pin_real:
                return True
            messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.", parent=top)
            return False

        def autorizar_salida():
            """
            Requerimiento 4: autoriza los items seleccionados en la tabla
            (o todos los pendientes si no hay selección), pide PIN de admin,
            descuenta el stock real y cambia el estado a AUTORIZADO.
            """
            items = tree_sal.selection()
            if not items:
                items = tree_sal.get_children()

            if not items:
                return messagebox.showinfo("Aviso", "No hay salidas pendientes por autorizar.", parent=top)

            if not verificar_pin_admin_local():
                return

            conn = db.conectar(); cursor = conn.cursor()
            autorizados = 0
            for item in items:
                vals = tree_sal.item(item)["values"]
                if len(vals) < 7 or vals[6] != "PENDIENTE":
                    continue
                id_salida, cod, cant = vals[0], str(vals[2]), float(vals[4])

                cursor.execute("SELECT id FROM lotes WHERE codigo_producto=? LIMIT 1", (cod,))
                lote = cursor.fetchone()
                if lote:
                    cursor.execute("UPDATE lotes SET cantidad = cantidad - ? WHERE id=?", (cant, lote[0]))

                cursor.execute("UPDATE salidas_internas SET estado='AUTORIZADO' WHERE id=?", (id_salida,))
                autorizados += 1

            conn.commit(); conn.close()

            if autorizados == 0:
                messagebox.showinfo("Aviso", "No se autorizó ningún elemento (verifique que estén PENDIENTES).", parent=top)
            else:
                messagebox.showinfo("Éxito", f"Se autorizaron {autorizados} salida(s) y se descontaron del inventario.", parent=top)

            cargar_pendientes()
            self.cargar_inventario_completo()

        tk.Button(top, text="🔓 Autorizar Salida (Admin)", bg="#27ae60", fg="white", font=("Segoe UI", 11, "bold"), height=2, command=autorizar_salida).pack(fill="x", padx=15, pady=(0, 15))
        
        cargar_pendientes()

    # =========================================================
    # NUEVAS FUNCIONES DE AUDITORÍA Y REPORTES
    # =========================================================
    def abrir_conteo(self):
        """Conteo de inventario guiado (modo libre y modo por lista)."""
        conteo.abrir(self.winfo_toplevel(), self.verificar_pin, self.cargar_inventario_completo)

    def crear_barra_herramientas_auditoria(self):
        # Esta es la barra que aparecerá hasta arriba
        f_herramientas = tk.Frame(self, bg="#ecf0f1", bd=1, relief="solid")
        f_herramientas.pack(fill="x", padx=10, pady=(10, 0))
        
        tk.Label(f_herramientas, text="AUDITORÍA Y REPORTES:", font=("Segoe UI", 9, "bold"), bg="#ecf0f1", fg="#2c3e50").pack(side="left", padx=10)
        
        tk.Button(f_herramientas, text="🕵️ Historial de Movimientos", bg="#34495e", fg="white", font=("Segoe UI", 9, "bold"), cursor="hand2", command=self.abrir_historial_movimientos).pack(side="left", padx=5, pady=5)
        tk.Button(f_herramientas, text="📊 Reporte de Inventario (Costos)", bg="#2980b9", fg="white", font=("Segoe UI", 9, "bold"), cursor="hand2", command=self.abrir_reporte_costos).pack(side="left", padx=5, pady=5)

    def abrir_historial_movimientos(self):
        top = tk.Toplevel(self)
        top.title("Historial de Movimientos de Inventario")
        top.geometry("1100x600")
        top.configure(bg="#F4F6F7")
        top.grab_set()

        tk.Label(top, text="RASTREO DE INVENTARIO (KARDEX)", font=("Segoe UI", 14, "bold"), bg="#34495e", fg="white", anchor="w", padx=15, pady=8).pack(fill="x")

        # Buscador
        f_filtros = tk.Frame(top, bg="white", pady=10, padx=10)
        f_filtros.pack(fill="x", padx=10, pady=10)
        
        tk.Label(f_filtros, text="🔍 Buscar (Código, Producto o Usuario):", bg="white", font=("Segoe UI", 9, "bold")).pack(side="left")
        e_buscar = ttk.Entry(f_filtros, font=("Segoe UI", 11), width=40)
        e_buscar.pack(side="left", padx=10)

        # Tabla del Historial
        cols = ("Fecha", "Hora", "Código", "Producto", "Tipo", "Cant", "Había", "Quedan", "Usuario", "Motivo")
        tree_movs = ttk.Treeview(top, columns=cols, show="headings", height=20)
        for c in cols: tree_movs.heading(c, text=c)
        
        tree_movs.column("Fecha", width=80, anchor="center"); tree_movs.column("Hora", width=60, anchor="center")
        tree_movs.column("Código", width=90, anchor="center"); tree_movs.column("Producto", width=220)
        tree_movs.column("Tipo", width=80, anchor="center"); tree_movs.column("Cant", width=60, anchor="center")
        tree_movs.column("Había", width=60, anchor="center"); tree_movs.column("Quedan", width=60, anchor="center")
        tree_movs.column("Usuario", width=100, anchor="center"); tree_movs.column("Motivo", width=200)
        
        tree_movs.pack(fill="both", expand=True, padx=10, pady=5)

        # Colores para identificar rápido los movimientos
        tree_movs.tag_configure("ENTRADA", background="#d5f5e3") # Verde claro
        tree_movs.tag_configure("SALIDA", background="#fadbd8")  # Rojo claro
        tree_movs.tag_configure("AJUSTE", background="#fcf3cf")  # Amarillo claro

        def cargar_movimientos(event=None):
            tree_movs.delete(*tree_movs.get_children())
            busqueda = e_buscar.get().strip()
            conn = db.conectar(); cursor = conn.cursor()
            
            sql = "SELECT date(fecha), time(fecha), codigo_producto, nombre_producto, tipo, cantidad, stock_previo, stock_nuevo, usuario, motivo FROM movimientos_inventario "
            if busqueda:
                sql += f"WHERE codigo_producto LIKE '%{busqueda}%' OR nombre_producto LIKE '%{busqueda}%' OR usuario LIKE '%{busqueda}%' "
            sql += "ORDER BY fecha DESC LIMIT 100"
            
            cursor.execute(sql)
            for r in cursor.fetchall():
                tag = str(r[4]).upper()
                if "VENTA" in tag: tag = "SALIDA"
                tree_movs.insert("", "end", values=(r[0], r[1], r[2], r[3], r[4], f"{r[5]:g}", f"{r[6]:g}", f"{r[7]:g}", r[8], r[9]), tags=(tag,))
            conn.close()

        e_buscar.bind("<KeyRelease>", cargar_movimientos)
        cargar_movimientos()

    def abrir_reporte_costos(self):
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("""
            SELECT SUM(p.costo_referencia * IFNULL(stock.total, 0)), SUM(IFNULL(stock.total, 0))
            FROM productos p
            LEFT JOIN (
                SELECT codigo_producto, SUM(cantidad) as total FROM lotes GROUP BY codigo_producto
            ) stock ON p.codigo = stock.codigo_producto
            WHERE IFNULL(stock.total, 0) > 0
        """)
        res = cursor.fetchone()
        costo_total_inv = res[0] or 0.0
        cantidad_total_articulos = res[1] or 0.0
        conn.close()

        top = tk.Toplevel(self)
        top.title("Reporte de Valor de Inventario")
        top.geometry("600x250")
        top.configure(bg="#F4F6F7")
        top.grab_set()
        
        tk.Label(top, text="VALOR TOTAL DEL INVENTARIO", font=("Segoe UI", 14, "bold"), bg="#34495e", fg="white", pady=10).pack(fill="x")
        
        f_datos = tk.Frame(top, bg="#F4F6F7", pady=20)
        f_datos.pack()
        
        tk.Label(f_datos, text="Costo Total del Inventario:", font=("Segoe UI", 12), bg="#F4F6F7", fg="#7f8c8d").grid(row=0, column=0, sticky="e", padx=10, pady=10)
        tk.Label(f_datos, text=f"${costo_total_inv:,.2f}", font=("Segoe UI", 24, "bold"), bg="#F4F6F7", fg="#27ae60").grid(row=0, column=1, sticky="w")
        
        tk.Label(f_datos, text="Cantidad de Artículos Físicos:", font=("Segoe UI", 12), bg="#F4F6F7", fg="#7f8c8d").grid(row=1, column=0, sticky="e", padx=10)
        tk.Label(f_datos, text=f"{cantidad_total_articulos:,.2f} piezas", font=("Segoe UI", 14, "bold"), bg="#F4F6F7", fg="#2c3e50").grid(row=1, column=1, sticky="w")

        tk.Label(top, text="* El cálculo se basa en el Precio de Costo registrado en cada producto.", font=("Segoe UI", 9, "italic"), bg="#F4F6F7").pack(side="bottom", pady=10)

    def registrar_movimiento(self, codigo, nombre, tipo, cantidad_movida, stock_previo, stock_nuevo, usuario, motivo):
        """Función central para auditar movimientos de inventario"""
        conn = db.conectar()
        cursor = conn.cursor()
        fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        cursor.execute("""
            INSERT INTO movimientos_inventario 
            (fecha, codigo_producto, nombre_producto, tipo, cantidad, stock_previo, stock_nuevo, usuario, motivo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (fecha_hora, codigo, nombre, tipo, cantidad_movida, stock_previo, stock_nuevo, usuario, motivo))
        
        conn.commit()
        conn.close()