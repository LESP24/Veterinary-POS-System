import os
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from datetime import datetime
from database import db
import config

class PestanaConfiguracion(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=config.COLOR_FONDO)
        # En lugar de pedir el PIN al arrancar, mostramos una pantalla bloqueada silenciosa
        self.pantalla_bloqueo()

    def pantalla_bloqueo(self):
        # Limpiamos todo lo que haya en la pestaña
        for w in self.winfo_children(): w.destroy()
        
        f_lock = tk.Frame(self, bg=config.COLOR_FONDO)
        f_lock.pack(expand=True)
        
        tk.Label(f_lock, text="🔒 ÁREA RESTRINGIDA", font=("Segoe UI", 24, "bold"), bg=config.COLOR_FONDO, fg="#c0392b").pack(pady=10)
        tk.Label(f_lock, text="Solo el Administrador puede modificar estos ajustes y realizar respaldos.", font=("Segoe UI", 12), bg=config.COLOR_FONDO, fg="#7f8c8d").pack(pady=10)
        
        tk.Button(f_lock, text="🔑 INGRESAR PIN PARA DESBLOQUEAR", bg="#2980b9", fg="white", font=("Segoe UI", 12, "bold"), command=self.verificar_pin_y_cargar, padx=20, pady=10).pack(pady=20)

    def verificar_pin_y_cargar(self):
        pin = simpledialog.askstring("Seguridad", "Ingrese PIN de Administrador para acceder a Configuración:", show='*', parent=self)
        if not pin: return # Si le da a cancelar, no hace nada
        
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave='pin_admin'")
        res = cursor.fetchone()
        conn.close()
        
        pin_real = res[0] if res else "1234"
        if pin == pin_real:
            # Si el PIN es correcto, quitamos el candado y dibujamos las opciones
            for w in self.winfo_children(): w.destroy() 
            self.setup_ui()
            self.cargar_datos()
        else:
            messagebox.showerror("Acceso Denegado", "El PIN ingresado es incorrecto.")

    # --- FUNCIONES DE BASE DE DATOS PARA CONFIGURACIÓN ---
    def get_config(self, clave, default=""):
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave=?", (clave,))
        res = cursor.fetchone()
        conn.close()
        return res[0] if res else default

    def set_config(self, clave, valor):
        conn = db.conectar(); cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave=?", (clave,))
        if cursor.fetchone():
            cursor.execute("UPDATE configuracion SET valor=? WHERE clave=?", (valor, clave))
        else:
            cursor.execute("INSERT INTO configuracion (clave, valor) VALUES (?, ?)", (clave, valor))
        conn.commit(); conn.close()

    # A partir de aquí todo está protegido. Los empleados jamás verán esto sin el PIN.
    def setup_ui(self):
        # Encabezado Principal (con el botón para volver a bloquear la pantalla)
        f_header = tk.Frame(self, bg="#34495e", height=60)
        f_header.pack(fill="x")
        tk.Label(f_header, text="⚙️ CONFIGURACIÓN GENERAL DEL SISTEMA", font=("Segoe UI", 16, "bold"), bg="#34495e", fg="white").pack(side="left", padx=20, pady=15)
        tk.Button(f_header, text="🔒 BLOQUEAR PANTALLA", bg="#c0392b", fg="white", font=("Segoe UI", 10, "bold"), cursor="hand2", command=self.pantalla_bloqueo).pack(side="right", padx=20)

        # Contenedor de Pestañas (Estilo Eleventa)
        estilo = ttk.Style()
        estilo.configure("TNotebook.Tab", font=("Segoe UI", 11, "bold"), padding=[15, 5])
        
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=20, pady=20)

        # ================= PESTAÑA 1: DATOS DEL NEGOCIO =================
        tab_negocio = tk.Frame(self.notebook, bg="white")
        self.notebook.add(tab_negocio, text="🏢 Datos del Negocio (Ticket)")
        
        f_form_negocio = tk.Frame(tab_negocio, bg="white", pady=20, padx=30)
        f_form_negocio.pack(anchor="w")

        tk.Label(f_form_negocio, text="Personalización del Ticket de Venta", font=("Segoe UI", 14, "bold"), bg="white", fg="#2980b9").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 20))

        self.entradas = {}
        campos_negocio = [
            ("Nombre de la Clínica:", "nombre_clinica"),
            ("Dirección:", "direccion_clinica"),
            ("Teléfono:", "telefono_clinica"),
            ("Mensaje al final del Ticket:", "mensaje_ticket"),
        ]
        for i, (texto, clave) in enumerate(campos_negocio, start=1):
            tk.Label(f_form_negocio, text=texto, font=("Segoe UI", 11), bg="white").grid(row=i, column=0, sticky="w", pady=10)
            ent = ttk.Entry(f_form_negocio, width=50, font=("Segoe UI", 11))
            ent.grid(row=i, column=1, padx=10)
            self.entradas[clave] = ent

        tk.Button(f_form_negocio, text="💾 GUARDAR DATOS DEL NEGOCIO", bg="#2980b9", fg="white", font=("Segoe UI", 11, "bold"), cursor="hand2", command=self.guardar_datos_negocio, padx=20).grid(row=len(campos_negocio)+1, column=1, sticky="e", pady=30)

        # ================= PESTAÑA 2: SEGURIDAD Y CAJEROS =================
        tab_seguridad = tk.Frame(self.notebook, bg="white")
        self.notebook.add(tab_seguridad, text="🔐 Seguridad y Accesos")
        
        f_sec = tk.Frame(tab_seguridad, bg="white", pady=20, padx=30)
        f_sec.pack(anchor="w")

        tk.Label(f_sec, text="Control de Permisos y PIN", font=("Segoe UI", 14, "bold"), bg="white", fg="#2980b9").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 20))

        # PIN Admin
        tk.Label(f_sec, text="PIN de Administrador (Cortes y Cancelaciones):", font=("Segoe UI", 11), bg="white").grid(row=1, column=0, sticky="w", pady=15)
        self.e_pin_admin = ttk.Entry(f_sec, width=20, font=("Segoe UI", 12), show="*"); self.e_pin_admin.grid(row=1, column=1, padx=10)
        tk.Button(f_sec, text="🔄 Actualizar PIN Admin", bg="#e74c3c", fg="white", font=("Segoe UI", 10, "bold"), command=lambda: self.actualizar_pin('pin_admin', self.e_pin_admin.get())).grid(row=1, column=2, padx=10)

        # PIN Empleados (Devoluciones)
        tk.Label(f_sec, text="PIN de Empleados (Solo Devoluciones Parciales):", font=("Segoe UI", 11), bg="white").grid(row=2, column=0, sticky="w", pady=15)
        self.e_pin_emp = ttk.Entry(f_sec, width=20, font=("Segoe UI", 12), show="*"); self.e_pin_emp.grid(row=2, column=1, padx=10)
        tk.Button(f_sec, text="🔄 Actualizar PIN Empleados", bg="#f39c12", fg="white", font=("Segoe UI", 10, "bold"), command=lambda: self.actualizar_pin('pin_devolucion', self.e_pin_emp.get())).grid(row=2, column=2, padx=10)

        # ================= PESTAÑA 3: DISPOSITIVOS =================
        tab_disp = tk.Frame(self.notebook, bg="white")
        self.notebook.add(tab_disp, text="🖨️ Dispositivos (Hardware)")

        f_hd = tk.Frame(tab_disp, bg="white", pady=20, padx=30)
        f_hd.pack(anchor="w")

        tk.Label(f_hd, text="Configuración de Periféricos", font=("Segoe UI", 14, "bold"), bg="white", fg="#2980b9").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 20))

        tk.Label(f_hd, text="Puerto serial del cajón (OPCIONAL, solo si NO va conectado a la impresora):", font=("Segoe UI", 11), bg="white").grid(row=1, column=0, sticky="w", pady=10)
        self.e_puerto_cajon = ttk.Entry(f_hd, width=20, font=("Segoe UI", 11)); self.e_puerto_cajon.grid(row=1, column=1, padx=10)
        tk.Button(f_hd, text="💾 Guardar Puerto", bg="#34495e", fg="white", font=("Segoe UI", 10, "bold"), command=self.guardar_puerto_cajon).grid(row=1, column=2, padx=10)

        # --- Pruebas de impresora y cajón ---
        tk.Label(f_hd, text="Pruebas", font=("Segoe UI", 12, "bold"), bg="white", fg="#2980b9").grid(row=2, column=0, sticky="w", pady=(25, 5))
        self.lbl_impresora = tk.Label(f_hd, text="", font=("Segoe UI", 10), bg="white", fg="#555")
        self.lbl_impresora.grid(row=3, column=0, columnspan=3, sticky="w")
        f_pruebas = tk.Frame(f_hd, bg="white"); f_pruebas.grid(row=4, column=0, columnspan=3, sticky="w", pady=10)
        tk.Button(f_pruebas, text="🖨️ Imprimir ticket de prueba", bg="#2980b9", fg="white", font=("Segoe UI", 10, "bold"), command=self.probar_ticket).pack(side="left", padx=(0, 10))
        tk.Button(f_pruebas, text="💰 Probar cajón", bg="#27ae60", fg="white", font=("Segoe UI", 10, "bold"), command=self.probar_cajon).pack(side="left", padx=(0, 10))
        tk.Button(f_pruebas, text="💰 Probar cajón (variante 2)", bg="#16a085", fg="white", font=("Segoe UI", 10, "bold"), command=self.probar_cajon_variante).pack(side="left")

        # ================= PESTAÑA 4: RESPALDOS Y MANTENIMIENTO =================
        tab_manto = tk.Frame(self.notebook, bg="white")
        self.notebook.add(tab_manto, text="💾 Respaldos (Backup)")

        f_bkp = tk.Frame(tab_manto, bg="white", pady=20, padx=30)
        f_bkp.pack(anchor="w", fill="x")

        tk.Label(f_bkp, text="Seguridad de la Base de Datos", font=("Segoe UI", 14, "bold"), bg="white", fg="#2980b9").pack(anchor="w", pady=(0, 20))

        tk.Label(f_bkp, text="Carpeta / Memoria USB para Respaldos:", font=("Segoe UI", 11), bg="white").pack(anchor="w", pady=(10, 5))
        
        f_ruta = tk.Frame(f_bkp, bg="white")
        f_ruta.pack(fill="x", pady=5)
        self.e_ruta_usb = ttk.Entry(f_ruta, font=("Segoe UI", 11))
        self.e_ruta_usb.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Button(f_ruta, text="📁 SELECCIONAR USB", bg="#f39c12", fg="white", font=("Segoe UI", 10, "bold"), command=self.seleccionar_ruta).pack(side="left")

        tk.Label(f_bkp, text="* El sistema hará una copia automática a esta USB al cerrarse.", font=("Segoe UI", 9, "italic"), bg="white", fg="#7f8c8d").pack(anchor="w", pady=5)

        tk.Button(f_bkp, text="🔄 HACER RESPALDO MANUAL AHORA", bg="#27ae60", fg="white", font=("Segoe UI", 12, "bold"), cursor="hand2", pady=5, command=self.respaldo_manual).pack(fill="x", pady=30)

    # --- MÉTODOS DE FUNCIONAMIENTO ---
    def cargar_datos(self):
        # Datos del negocio
        for clave, ent in self.entradas.items():
            ent.delete(0, tk.END)
            ent.insert(0, self.get_config(clave, ''))

        # Seguridad
        self.e_pin_admin.delete(0, tk.END); self.e_pin_admin.insert(0, self.get_config('pin_admin', '1234'))
        self.e_pin_emp.delete(0, tk.END); self.e_pin_emp.insert(0, self.get_config('pin_devolucion', '0000'))

        # Hardware
        self.e_puerto_cajon.delete(0, tk.END); self.e_puerto_cajon.insert(0, self.get_config('puerto_cajon', 'COM3'))

        # Respaldos
        self.e_ruta_usb.delete(0, tk.END); self.e_ruta_usb.insert(0, self.get_config('ruta_respaldo_usb', ''))

    def guardar_datos_negocio(self):
        for clave, ent in self.entradas.items():
            self.set_config(clave, ent.get().strip())
        messagebox.showinfo("Guardado", "Los datos del negocio se han actualizado para los próximos tickets.")

    def actualizar_pin(self, clave, nuevo_pin):
        if not nuevo_pin.strip():
            return messagebox.showwarning("Aviso", "El PIN no puede estar vacío.")
        self.set_config(clave, nuevo_pin.strip())
        messagebox.showinfo("Actualizado", "El PIN de seguridad se ha actualizado correctamente.")

    def _actualizar_lbl_impresora(self):
        try:
            from modulos import impresion
            self.lbl_impresora.config(text=f"Impresora que usará el sistema: {impresion.nombre_impresora()}   (para cambiarla: clave 'impresora_ticket')")
        except Exception as e:
            self.lbl_impresora.config(text=f"No se pudo detectar la impresora: {e}")

    def probar_ticket(self):
        from modulos import impresion
        self._actualizar_lbl_impresora()
        items = [
            {"nombre": "Vacuna Vanguard Plus CPV Zoetis", "cantidad": 1, "precio": 200.0, "subtotal": 200.0},
            {"nombre": "Bano medicado", "cantidad": 2, "precio": 100.0, "subtotal": 200.0},
        ]
        ok, err = impresion.imprimir_ticket("PRUEBA", datetime.now().strftime("%d/%m/%Y %H:%M"), items, 400.0, 500.0)
        if ok: messagebox.showinfo("Prueba", "Ticket enviado. Revisa el papel.", parent=self)
        else: messagebox.showerror("Error de impresión", err, parent=self)

    def probar_cajon(self):
        from modulos import impresion
        ok, err = impresion.abrir_cajon()
        if not ok: return messagebox.showerror("Error con el cajón", err, parent=self)
        if not messagebox.askyesno("Cajón", "Se envió la orden de apertura.\n¿Abrió el cajón?", parent=self):
            messagebox.showinfo("Cajón", "Prueba el botón 'variante 2'. Si tampoco abre, revisa el cable entre cajón e impresora (puerto DK/DRAWER) y la llave del cajón.", parent=self)

    def probar_cajon_variante(self):
        from modulos import impresion
        ok, err = impresion.enviar_raw(impresion.ESC_INIT + impresion.PULSO_CAJON_PIN5)
        if not ok: return messagebox.showerror("Error con el cajón", err, parent=self)
        if messagebox.askyesno("Cajón", "¿Abrió el cajón con esta variante?\n\nSi dices que sí, el sistema usará esta variante en adelante.", parent=self):
            self.set_config("cajon_pin", "5")
            messagebox.showinfo("Guardado", "Listo, el sistema usará la variante 2.", parent=self)

    def guardar_puerto_cajon(self):
        puerto = self.e_puerto_cajon.get().strip().upper()
        self.set_config('puerto_cajon', puerto)
        messagebox.showinfo("Actualizado", f"Puerto del cajón configurado en: {puerto}")

    def seleccionar_ruta(self):
        ruta = filedialog.askdirectory(title="Selecciona la memoria USB o carpeta de respaldo")
        if ruta:
            self.e_ruta_usb.delete(0, tk.END)
            self.e_ruta_usb.insert(0, ruta)
            self.set_config('ruta_respaldo_usb', ruta)
            messagebox.showinfo("Ruta Guardada", "Las copias de seguridad automáticas se guardarán en esta ruta.")

    def respaldo_manual(self):
        ruta_usb = self.e_ruta_usb.get().strip()
        if not ruta_usb or not os.path.exists(ruta_usb):
            return messagebox.showerror("Error", "La ruta de la memoria USB no existe o no está conectada.")
        
        try:
            fecha_str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            nombre_respaldo = f"Respaldo_Vet_{fecha_str}.db"
            ruta_destino = os.path.join(ruta_usb, nombre_respaldo)
            
            shutil.copy2("veterinaria.db", ruta_destino)
            messagebox.showinfo("Respaldo Exitoso", f"Se ha guardado una copia exacta de la base de datos en:\n\n{ruta_destino}")
        except Exception as e:
            messagebox.showerror("Error de Respaldo", f"Hubo un problema al copiar el archivo: {e}")