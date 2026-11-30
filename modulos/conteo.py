"""
conteo.py - Conteo de inventario guiado.

Dos modos, en la misma pantalla:
  * LIBRE (estante por estante): buscas o escaneas lo que vas viendo y capturas
    cuántas piezas hay. Si un producto está en dos estantes, puedes SUMAR.
  * POR LISTA: eliges un laboratorio/proveedor (o todo el inventario); el sistema
    te va llevando de producto en producto y al final te dice qué NO se contó.

Cómo cuida el inventario:
  * Mientras cuentas NO se toca el stock real. Todo se guarda en las tablas
    conteos / conteo_items, así que puedes cerrar y seguir otro día.
  * Por defecto el conteo es "a ciegas": no ves la cantidad del sistema (así no se
    confirma sin contar). Hay una casilla para verla.
  * Al aplicar (con PIN de administrador) se corrige cada producto y cada cambio
    queda en el Historial de movimientos como ENTRADA o SALIDA.
  * Si se vendió algo DESPUÉS de contar un producto, el ajuste respeta esa venta:
        stock nuevo = stock de ahora + (contado - lo que decía el sistema al contar)
"""
import calendar
import csv
import os
import tkinter as tk
from datetime import datetime
from tkinter import ttk, messagebox

from database import db

FONDO = "#F4F6F7"
SIN_LAB = "(SIN LABORATORIO)"
TODO = "TODO el inventario"


# ============================================================ LÓGICA (sin pantalla)
def crear_tablas():
    conn = db.conectar()
    conn.execute("""CREATE TABLE IF NOT EXISTS conteos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT, modo TEXT, laboratorio TEXT,
        estado TEXT DEFAULT 'ABIERTO', creado TEXT, aplicado TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS conteo_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, conteo_id INTEGER, codigo TEXT, nombre TEXT,
        sistema_al_contar REAL, contado REAL, caducidad TEXT, nota TEXT, contado_en TEXT,
        UNIQUE(conteo_id, codigo))""")
    conn.commit()
    conn.close()


def _num(v):
    v = float(v)
    return int(v) if v.is_integer() else v


def _scope(lab):
    """Condición SQL del conjunto de productos de un conteo por lista."""
    if lab is None:
        return "1=1", ()
    if lab == SIN_LAB:
        return "(p.laboratorio IS NULL OR TRIM(p.laboratorio)='')", ()
    return "UPPER(TRIM(p.laboratorio))=UPPER(?)", (lab,)


def parse_caducidad(texto):
    """'12/2027', '31/12/2027', '2027-12-31' -> 'AAAA-MM-DD'. Vacío -> None."""
    t = (texto or "").strip().replace("-", "/").replace(".", "/")
    if not t:
        return None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(t, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    for fmt in ("%m/%Y", "%m/%y"):
        try:
            d = datetime.strptime(t, fmt)
            ultimo = calendar.monthrange(d.year, d.month)[1]     # vence al final del mes
            return d.replace(day=ultimo).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError("fecha no válida")


def laboratorios():
    conn = db.conectar()
    filas = conn.execute("""SELECT DISTINCT UPPER(TRIM(laboratorio)) FROM productos
                            WHERE laboratorio IS NOT NULL AND TRIM(laboratorio)<>'' ORDER BY 1""").fetchall()
    conn.close()
    return [f[0] for f in filas]


def stock_actual(cur, codigo):
    cur.execute("SELECT IFNULL(SUM(cantidad),0) FROM lotes WHERE codigo_producto=?", (codigo,))
    return cur.fetchone()[0] or 0


def crear_conteo(modo, laboratorio=None):
    ahora = datetime.now().strftime("%d/%m/%Y %H:%M")
    if modo == "LIBRE":
        nombre = f"Libre · {ahora}"
    else:
        nombre = f"Lista: {laboratorio if laboratorio else 'todo el inventario'} · {ahora}"
    conn = db.conectar()
    cur = conn.cursor()
    cur.execute("INSERT INTO conteos (nombre, modo, laboratorio, estado, creado) VALUES (?,?,?,?,?)",
                (nombre, modo, laboratorio, "ABIERTO", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    cid = cur.lastrowid
    conn.commit()
    conn.close()
    return cid


def info_conteo(cid):
    conn = db.conectar()
    r = conn.execute("SELECT id, nombre, modo, laboratorio, estado FROM conteos WHERE id=?", (cid,)).fetchone()
    conn.close()
    return None if not r else {"id": r[0], "nombre": r[1], "modo": r[2], "laboratorio": r[3], "estado": r[4]}


def conteos_abiertos():
    conn = db.conectar()
    filas = conn.execute("""SELECT c.id, c.nombre, c.modo, c.creado, COUNT(i.id) FROM conteos c
                            LEFT JOIN conteo_items i ON i.conteo_id=c.id
                            WHERE c.estado='ABIERTO' GROUP BY c.id ORDER BY c.id DESC""").fetchall()
    conn.close()
    return filas


def eliminar_conteo(cid):
    conn = db.conectar()
    conn.execute("DELETE FROM conteo_items WHERE conteo_id=?", (cid,))
    conn.execute("DELETE FROM conteos WHERE id=? AND estado='ABIERTO'", (cid,))
    conn.commit()
    conn.close()


def lista(cid, texto="", vista="buscar", limite=2000):
    """Filas de la lista izquierda: (codigo, nombre, laboratorio, contado|None)."""
    info = info_conteo(cid)
    t = f"%{texto.strip()}%"
    exacto = texto.strip()
    conn = db.conectar()
    cur = conn.cursor()
    if vista == "contados":
        cur.execute("""SELECT i.codigo, i.nombre, IFNULL(p.laboratorio,''), i.contado
                       FROM conteo_items i LEFT JOIN productos p ON p.codigo=i.codigo
                       WHERE i.conteo_id=? AND (i.nombre LIKE ? OR i.codigo LIKE ?)
                       ORDER BY i.contado_en DESC""", (cid, t, t))
    elif info["modo"] == "LISTA":
        where, wp = _scope(info["laboratorio"])
        cur.execute(f"""SELECT p.codigo, p.nombre, IFNULL(p.laboratorio,''), i.contado
                        FROM productos p LEFT JOIN conteo_items i ON i.codigo=p.codigo AND i.conteo_id=?
                        WHERE {where} AND (p.nombre LIKE ? OR p.codigo LIKE ? OR IFNULL(p.laboratorio,'') LIKE ?)
                        ORDER BY p.nombre COLLATE NOCASE LIMIT {int(limite)}""", (cid, *wp, t, t, t))
    else:
        if not exacto:
            conn.close()
            return []
        cur.execute("""SELECT p.codigo, p.nombre, IFNULL(p.laboratorio,''), i.contado
                       FROM productos p LEFT JOIN conteo_items i ON i.codigo=p.codigo AND i.conteo_id=?
                       WHERE (p.nombre LIKE ? OR p.codigo LIKE ? OR IFNULL(p.laboratorio,'') LIKE ?)
                       ORDER BY (p.codigo=?) DESC, p.nombre COLLATE NOCASE LIMIT 60""", (cid, t, t, t, exacto))
    filas = cur.fetchall()
    conn.close()
    return filas


def progreso(cid):
    """(contados, total). total es None en conteo libre."""
    info = info_conteo(cid)
    conn = db.conectar()
    cur = conn.cursor()
    contados = cur.execute("SELECT COUNT(*) FROM conteo_items WHERE conteo_id=?", (cid,)).fetchone()[0]
    total = None
    if info["modo"] == "LISTA":
        where, wp = _scope(info["laboratorio"])
        total = cur.execute(f"SELECT COUNT(*) FROM productos p WHERE {where}", wp).fetchone()[0]
    conn.close()
    return contados, total


def producto(codigo):
    """(codigo, nombre, laboratorio, stock_actual) o None."""
    conn = db.conectar()
    cur = conn.cursor()
    r = cur.execute("SELECT codigo, nombre, IFNULL(laboratorio,'') FROM productos WHERE codigo=?", (codigo,)).fetchone()
    if not r:
        conn.close()
        return None
    st = stock_actual(cur, codigo)
    conn.close()
    return (r[0], r[1], r[2], st)


def item_contado(cid, codigo):
    conn = db.conectar()
    r = conn.execute("SELECT contado FROM conteo_items WHERE conteo_id=? AND codigo=?", (cid, codigo)).fetchone()
    conn.close()
    return None if not r else r[0]


def guardar_item(cid, codigo, contado, caducidad=None, nota="", sumar=False):
    """Guarda (o actualiza) lo contado de un producto. No toca el stock real."""
    conn = db.conectar()
    cur = conn.cursor()
    p = cur.execute("SELECT nombre FROM productos WHERE codigo=?", (codigo,)).fetchone()
    if not p:
        conn.close()
        raise ValueError("El producto no existe en el inventario. Agrégalo primero en la pestaña Inventario.")
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sistema = stock_actual(cur, codigo)
    prev = cur.execute("SELECT contado, sistema_al_contar, caducidad, nota FROM conteo_items WHERE conteo_id=? AND codigo=?",
                       (cid, codigo)).fetchone()
    if prev:
        final = prev[0] + contado if sumar else contado
        ref = prev[1] if sumar else sistema          # reemplazar = nueva foto del sistema
        cad = caducidad or prev[2]
        nota_f = nota or prev[3]
        cur.execute("""UPDATE conteo_items SET contado=?, sistema_al_contar=?, caducidad=?, nota=?, contado_en=?
                       WHERE conteo_id=? AND codigo=?""", (final, ref, cad, nota_f, ahora, cid, codigo))
    else:
        final = contado
        cur.execute("""INSERT INTO conteo_items (conteo_id, codigo, nombre, sistema_al_contar, contado, caducidad, nota, contado_en)
                       VALUES (?,?,?,?,?,?,?,?)""", (cid, codigo, p[0], sistema, contado, caducidad, nota, ahora))
    conn.commit()
    conn.close()
    return {"nombre": p[0], "contado": final, "sistema": sistema}


def revision(cid):
    """Qué pasaría al aplicar: una fila por producto contado, mayor diferencia primero."""
    conn = db.conectar()
    cur = conn.cursor()
    cur.execute("""SELECT i.codigo, i.nombre, i.sistema_al_contar, i.contado, i.caducidad, IFNULL(p.costo_referencia,0)
                   FROM conteo_items i LEFT JOIN productos p ON p.codigo=i.codigo WHERE i.conteo_id=?""", (cid,))
    out = []
    for cod, nom, ref, cont, cad, costo in cur.fetchall():
        actual = stock_actual(cur, cod)
        ajuste = cont - (ref or 0)
        nuevo = max(actual + ajuste, 0)
        out.append({"codigo": cod, "nombre": nom, "contado": cont, "ref": ref or 0, "actual": actual,
                    "ajuste": ajuste, "nuevo": nuevo, "caducidad": cad, "valor": (nuevo - actual) * (costo or 0)})
    conn.close()
    out.sort(key=lambda d: -abs(d["ajuste"]))
    return out


def no_contados(cid):
    """Solo en conteo por lista: productos del alcance que no se contaron."""
    info = info_conteo(cid)
    if info["modo"] != "LISTA":
        return []
    where, wp = _scope(info["laboratorio"])
    conn = db.conectar()
    cur = conn.cursor()
    cur.execute(f"""SELECT p.codigo, p.nombre, IFNULL(p.laboratorio,'') FROM productos p
                    WHERE {where} AND p.codigo NOT IN (SELECT codigo FROM conteo_items WHERE conteo_id=?)
                    ORDER BY p.nombre COLLATE NOCASE""", (*wp, cid))
    filas = [(c, n, l, stock_actual(cur, c)) for c, n, l in cur.fetchall()]
    conn.close()
    return filas


def aplicar_conteo(cid):
    """Aplica el conteo al inventario real en UNA transacción. Devuelve (productos_cambiados, valor_a_costo)."""
    conn = db.conectar()
    cur = conn.cursor()
    try:
        est = cur.execute("SELECT estado FROM conteos WHERE id=?", (cid,)).fetchone()
        if not est or est[0] != "ABIERTO":
            raise ValueError("Este conteo ya fue aplicado.")
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cambiados, valor_total = 0, 0.0
        items = cur.execute("""SELECT i.codigo, i.nombre, i.sistema_al_contar, i.contado, i.caducidad, IFNULL(p.costo_referencia,0)
                               FROM conteo_items i LEFT JOIN productos p ON p.codigo=i.codigo
                               WHERE i.conteo_id=?""", (cid,)).fetchall()
        for cod, nom, ref, cont, cad, costo in items:
            actual = stock_actual(cur, cod)
            nuevo = max(actual + (cont - (ref or 0)), 0)
            cambio = _num(nuevo - actual)
            lotes = cur.execute("SELECT id, cantidad FROM lotes WHERE codigo_producto=? ORDER BY fecha_caducidad ASC, id ASC",
                                (cod,)).fetchall()
            if cambio > 0:
                if lotes:
                    cur.execute("UPDATE lotes SET cantidad = cantidad + ? WHERE id=?", (cambio, lotes[0][0]))
                else:
                    cur.execute("INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)",
                                (cod, cambio, cad or "2030-01-01"))
                    lotes = cur.execute("SELECT id, cantidad FROM lotes WHERE codigo_producto=?", (cod,)).fetchall()
            elif cambio < 0:
                resto = -cambio
                for lid, lc in lotes:
                    if resto <= 0:
                        break
                    toma = min(resto, max(lc or 0, 0))
                    if toma > 0:
                        cur.execute("UPDATE lotes SET cantidad = cantidad - ? WHERE id=?", (toma, lid))
                        resto -= toma
            if cad:
                lote_cad = cur.execute("""SELECT id FROM lotes WHERE codigo_producto=?
                                          ORDER BY (cantidad>0) DESC, fecha_caducidad ASC, id ASC LIMIT 1""", (cod,)).fetchone()
                if lote_cad:
                    cur.execute("UPDATE lotes SET fecha_caducidad=? WHERE id=?", (cad, lote_cad[0]))
                else:
                    cur.execute("INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)", (cod, 0, cad))
            if cambio != 0:
                cur.execute("""INSERT INTO movimientos_inventario
                               (fecha, codigo_producto, nombre_producto, tipo, cantidad, stock_previo, stock_nuevo, usuario, motivo)
                               VALUES (?,?,?,?,?,?,?,?,?)""",
                            (ahora, cod, nom, "ENTRADA" if cambio > 0 else "SALIDA", abs(cambio), actual, nuevo,
                             "Conteo", f"Ajuste por conteo #{cid}"))
                cambiados += 1
                valor_total += cambio * (costo or 0)
        cur.execute("UPDATE conteos SET estado='APLICADO', aplicado=? WHERE id=?", (ahora, cid))
        conn.commit()
        return cambiados, valor_total
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def productos_hoja(cid):
    """Filas para la hoja de conteo en papel/Excel (sin cantidades del sistema: conteo a ciegas)."""
    info = info_conteo(cid)
    where, wp = _scope(info["laboratorio"]) if info["modo"] == "LISTA" else ("1=1", ())
    conn = db.conectar()
    filas = conn.execute(f"""SELECT p.codigo, p.nombre, IFNULL(p.laboratorio,'') FROM productos p
                             WHERE {where} ORDER BY UPPER(IFNULL(p.laboratorio,'')), p.nombre COLLATE NOCASE""", wp).fetchall()
    conn.close()
    return filas


# ================================================================== PANTALLAS
def abrir(parent, verificar_pin, refrescar_inventario=None):
    crear_tablas()
    ElegirConteo(parent, verificar_pin, refrescar_inventario)


class ElegirConteo(tk.Toplevel):
    def __init__(self, parent, verificar_pin, refrescar_inventario=None):
        super().__init__(parent)
        self.pin_fn, self.refrescar = verificar_pin, refrescar_inventario
        self.title("Conteo de inventario")
        self.geometry("860x540")
        self.configure(bg=FONDO)
        tk.Label(self, text="📋 Conteo de inventario", font=("Segoe UI", 20, "bold"), bg=FONDO, fg="#2C3E50").pack(pady=(18, 2))
        tk.Label(self, text="Continúa un conteo abierto o empieza uno nuevo. Contar no cambia el stock hasta que lo apliques.",
                 font=("Segoe UI", 11), bg=FONDO, fg="#5f6b76").pack()
        cols = ("Nombre", "Modo", "Creado", "Contados")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", style="Caja.Treeview", height=5)
        for c, w in zip(cols, (360, 90, 150, 90)):
            self.tree.heading(c, text=c.upper())
            self.tree.column(c, width=w, anchor="w" if c == "Nombre" else "center")
        self.tree.pack(fill="x", padx=25, pady=14)
        self.tree.bind("<Double-1>", lambda e: self.continuar())
        f = tk.Frame(self, bg=FONDO)
        f.pack(pady=4)
        for txt, col, cmd in (("▶  Continuar conteo", "#1E8449", self.continuar),
                              ("＋ Nuevo: LIBRE (estante por estante)", "#2471A3", self.nuevo_libre),
                              ("＋ Nuevo: POR LISTA", "#2471A3", self.nuevo_lista)):
            tk.Button(f, text=txt, bg=col, fg="white", font=("Segoe UI", 11, "bold"), padx=14, pady=10,
                      command=cmd).pack(side="left", padx=6)
        tk.Button(self, text="🗑 Descartar conteo seleccionado", bg="#C0392B", fg="white", font=("Segoe UI", 10, "bold"),
                  padx=10, pady=6, command=self.descartar).pack(pady=12)
        self.cargar()

    def cargar(self):
        self.tree.delete(*self.tree.get_children())
        for cid, nombre, modo, creado, n in conteos_abiertos():
            self.tree.insert("", "end", iid=str(cid), values=(nombre, "Libre" if modo == "LIBRE" else "Lista",
                                                              creado[:16], n))

    def _seleccion(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def _abrir(self, cid):
        VentanaConteo(self.master, cid, self.pin_fn, self.refrescar)
        self.destroy()

    def continuar(self):
        cid = self._seleccion()
        if cid is None:
            return messagebox.showinfo("Conteo", "Selecciona un conteo de la lista, o empieza uno nuevo.", parent=self)
        self._abrir(cid)

    def nuevo_libre(self):
        self._abrir(crear_conteo("LIBRE"))

    def nuevo_lista(self):
        top = tk.Toplevel(self)
        top.title("Conteo por lista")
        top.geometry("500x250")
        top.configure(bg=FONDO)
        elegido = {"v": None}
        tk.Label(top, text="¿Qué laboratorio / proveedor vas a contar?", font=("Segoe UI", 13, "bold"), bg=FONDO).pack(pady=(26, 10))
        opciones = [TODO, SIN_LAB] + laboratorios()
        cb = ttk.Combobox(top, values=opciones, state="readonly", font=("Segoe UI", 13), width=34)
        cb.set(opciones[2] if len(opciones) > 2 else opciones[0])
        cb.pack(pady=8)

        def ok():
            elegido["v"] = cb.get()
            top.destroy()
        tk.Button(top, text="Empezar conteo", bg="#1E8449", fg="white", font=("Segoe UI", 12, "bold"), padx=16, pady=8,
                  command=ok).pack(pady=16)
        top.grab_set()
        self.wait_window(top)
        if elegido["v"]:
            self._abrir(crear_conteo("LISTA", None if elegido["v"] == TODO else elegido["v"]))

    def descartar(self):
        cid = self._seleccion()
        if cid is None:
            return messagebox.showinfo("Conteo", "Selecciona el conteo que quieres descartar.", parent=self)
        if messagebox.askyesno("Descartar conteo", "Se borrará todo lo contado en esta sesión.\n"
                               "El inventario NO se modifica.\n\n¿Descartar?", parent=self):
            eliminar_conteo(cid)
            self.cargar()


class VentanaConteo(tk.Toplevel):
    def __init__(self, parent, cid, verificar_pin, refrescar_inventario=None):
        super().__init__(parent)
        self.cid, self.pin_fn, self.refrescar = cid, verificar_pin, refrescar_inventario
        self.info = info_conteo(cid)
        self.codigo_actual = None
        self.vista = "buscar"
        self.title(f"Conteo: {self.info['nombre']}")
        self.geometry("1280x760")
        self.minsize(1100, 640)
        self.configure(bg=FONDO)
        self.var_sistema = tk.BooleanVar(value=False)
        self._construir()
        self.refrescar_lista()
        self.actualizar_progreso()
        self.e_buscar.focus_set()

    # ------------------------------------------------------------ construcción
    def _construir(self):
        top = tk.Frame(self, bg=FONDO)
        top.pack(fill="x", padx=20, pady=(14, 6))
        modo_txt = "LIBRE · estante por estante" if self.info["modo"] == "LIBRE" else "POR LISTA"
        tk.Label(top, text=f"📋 {modo_txt}", font=("Segoe UI", 18, "bold"), bg=FONDO, fg="#2C3E50").pack(side="left")
        self.lbl_progreso = tk.Label(top, text="", font=("Segoe UI", 14, "bold"), bg=FONDO, fg="#2471A3")
        self.lbl_progreso.pack(side="right")
        tk.Checkbutton(top, text="Mostrar cantidad del sistema", variable=self.var_sistema, bg=FONDO,
                       font=("Segoe UI", 11), command=self.pintar_producto).pack(side="right", padx=25)

        cuerpo = tk.Frame(self, bg=FONDO)
        cuerpo.pack(fill="both", expand=True, padx=20, pady=6)

        # --- Izquierda: buscar / lista
        izq = tk.Frame(cuerpo, bg=FONDO, width=600)
        izq.pack(side="left", fill="y")
        izq.pack_propagate(False)
        seg = tk.Frame(izq, bg=FONDO)
        seg.pack(fill="x")
        self.btn_buscar = tk.Button(seg, text="Buscar", font=("Segoe UI", 11, "bold"), padx=14, pady=6,
                                    command=lambda: self.cambiar_vista("buscar"))
        self.btn_buscar.pack(side="left")
        self.btn_contados = tk.Button(seg, text="Contados", font=("Segoe UI", 11, "bold"), padx=14, pady=6,
                                      command=lambda: self.cambiar_vista("contados"))
        self.btn_contados.pack(side="left", padx=4)
        self.e_buscar = tk.Entry(izq, font=("Segoe UI", 18), bd=2, relief="groove")
        self.e_buscar.pack(fill="x", pady=8, ipady=6)
        self.e_buscar.bind("<KeyRelease>", lambda e: self.refrescar_lista() if e.keysym not in ("Return", "Down") else None)
        self.e_buscar.bind("<Return>", self._enter_buscar)
        self.e_buscar.bind("<Down>", lambda e: self.tree.focus_set())
        f_tree = tk.Frame(izq, bg=FONDO)
        f_tree.pack(fill="both", expand=True)
        cols = ("Cod", "Prod", "Lab", "Est")
        self.tree = ttk.Treeview(f_tree, columns=cols, show="headings", style="Caja.Treeview")
        for c, t, w in (("Cod", "CÓDIGO", 85), ("Prod", "PRODUCTO", 230), ("Lab", "LAB.", 150), ("Est", "CONTADO", 110)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c == "Prod" else "center")
        sb = ttk.Scrollbar(f_tree, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("contado", background="#D5F5E3")
        self.tree.bind("<<TreeviewSelect>>", self._al_seleccionar)

        # --- Derecha: ficha del producto
        der = tk.Frame(cuerpo, bg="white", highlightbackground="#D5D8DC", highlightthickness=1)
        der.pack(side="left", fill="both", expand=True, padx=(16, 0))
        self.lbl_nombre = tk.Label(der, text="Elige un producto", font=("Segoe UI", 26, "bold"), bg="white", fg="#2C3E50",
                                   wraplength=600, justify="left")
        self.lbl_nombre.pack(anchor="w", padx=24, pady=(22, 2))
        self.lbl_meta = tk.Label(der, text="", font=("Segoe UI", 13), bg="white", fg="#5f6b76")
        self.lbl_meta.pack(anchor="w", padx=24)
        self.lbl_sistema = tk.Label(der, text="", font=("Segoe UI", 14), bg="white", fg="#5f6b76")
        self.lbl_sistema.pack(anchor="w", padx=24, pady=(10, 0))
        self.lbl_ya = tk.Label(der, text="", font=("Segoe UI", 13, "bold"), bg="white", fg="#B9770E")
        self.lbl_ya.pack(anchor="w", padx=24)

        tk.Label(der, text="Contado (piezas):", font=("Segoe UI", 13, "bold"), bg="white").pack(anchor="w", padx=24, pady=(18, 0))
        self.e_contado = tk.Entry(der, font=("Segoe UI", 36, "bold"), width=8, justify="center", bd=3, relief="groove")
        self.e_contado.pack(anchor="w", padx=24, pady=4, ipady=4)
        self.e_contado.bind("<Return>", self.guardar_conteo)

        f_extra = tk.Frame(der, bg="white")
        f_extra.pack(fill="x", padx=24, pady=10)
        tk.Label(f_extra, text="Caducidad (opcional, MM/AAAA):", font=("Segoe UI", 11), bg="white").grid(row=0, column=0, sticky="w")
        self.e_cad = tk.Entry(f_extra, font=("Segoe UI", 15), width=14, bd=2, relief="groove")
        self.e_cad.grid(row=1, column=0, sticky="w", pady=3, ipady=3)
        self.e_cad.bind("<Return>", self.guardar_conteo)
        tk.Label(f_extra, text="Nota (opcional):", font=("Segoe UI", 11), bg="white").grid(row=0, column=1, sticky="w", padx=(24, 0))
        self.e_nota = tk.Entry(f_extra, font=("Segoe UI", 15), width=30, bd=2, relief="groove")
        self.e_nota.grid(row=1, column=1, sticky="w", padx=(24, 0), pady=3, ipady=3)
        self.e_nota.bind("<Return>", self.guardar_conteo)

        f_btn = tk.Frame(der, bg="white")
        f_btn.pack(fill="x", padx=24, pady=18)
        tk.Button(f_btn, text="Guardar y siguiente   (Enter)", bg="#1E8449", fg="white", font=("Segoe UI", 15, "bold"),
                  padx=20, pady=12, command=self.guardar_conteo).pack(side="left")
        if self.info["modo"] == "LISTA":
            tk.Button(f_btn, text="Omitir", bg="#5f6b76", fg="white", font=("Segoe UI", 13, "bold"), padx=16, pady=12,
                      command=self.omitir).pack(side="left", padx=12)

        # --- Barra inferior
        pie = tk.Frame(self, bg="#D5D8DC")
        pie.pack(fill="x", side="bottom")
        for txt, col, cmd in (("Revisar y aplicar", "#2471A3", self.revisar),
                              ("Exportar hoja (Excel)", "#2C3E50", self.exportar_hoja),
                              ("Cerrar (el avance se guarda)", "#5f6b76", self.destroy)):
            tk.Button(pie, text=txt, bg=col, fg="white", font=("Segoe UI", 12, "bold"), padx=16, pady=10,
                      command=cmd).pack(side="left", padx=10, pady=10)
        self._pintar_segmentado()

    # ------------------------------------------------------------ lista izquierda
    def _pintar_segmentado(self):
        act, ina = ("#2C3E50", "white"), ("#BDC3C7", "#2C3E50")
        a = act if self.vista == "buscar" else ina
        b = act if self.vista == "contados" else ina
        self.btn_buscar.config(bg=a[0], fg=a[1])
        self.btn_contados.config(bg=b[0], fg=b[1])

    def cambiar_vista(self, vista):
        self.vista = vista
        self._pintar_segmentado()
        self.refrescar_lista()

    def refrescar_lista(self):
        self.tree.delete(*self.tree.get_children())
        for cod, nom, lab, cont in lista(self.cid, self.e_buscar.get(), self.vista):
            try:
                self.tree.insert("", "end", iid=str(cod), values=(cod, nom, lab, "" if cont is None else f"✔ {cont:g}"),
                                 tags=("contado",) if cont is not None else ())
            except tk.TclError:
                pass                                   # código repetido: se omite

    def _enter_buscar(self, _e=None):
        texto = self.e_buscar.get().strip()
        filas = lista(self.cid, texto, self.vista)
        if not filas:
            self.bell()
            return
        elegido = next((f for f in filas if str(f[0]).lower() == texto.lower()), filas[0])
        self.tree.selection_set(str(elegido[0]))
        self.tree.see(str(elegido[0]))
        self.cargar_producto(str(elegido[0]))
        self.e_contado.focus_set()

    def _al_seleccionar(self, _e=None):
        s = self.tree.selection()
        if s:
            self.cargar_producto(s[0])

    # ------------------------------------------------------------ ficha
    def cargar_producto(self, codigo):
        if codigo == self.codigo_actual:
            return
        self.codigo_actual = codigo
        self.e_contado.delete(0, "end")
        self.e_cad.delete(0, "end")
        self.e_nota.delete(0, "end")
        self.pintar_producto()
        self.e_contado.focus_set()

    def pintar_producto(self):
        if not self.codigo_actual:
            return
        p = producto(self.codigo_actual)
        if not p:
            return
        self.lbl_nombre.config(text=p[1])
        self.lbl_meta.config(text=f"{p[2] or 'Sin laboratorio'} · Código {p[0]}")
        self.lbl_sistema.config(text=f"En sistema: {p[3]:g}" if self.var_sistema.get() else "En sistema: oculto (conteo a ciegas)")
        ya = item_contado(self.cid, self.codigo_actual)
        self.lbl_ya.config(text="" if ya is None else f"Ya contado antes: {ya:g}")

    # ------------------------------------------------------------ acciones
    def guardar_conteo(self, _e=None):
        if not self.codigo_actual:
            messagebox.showinfo("Conteo", "Primero elige un producto.", parent=self)
            self.e_buscar.focus_set()
            return
        try:
            contado = float(self.e_contado.get().strip().replace(",", "."))
            if contado < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Contado", "Escribe cuántas piezas hay (un número; 0 si no hay).", parent=self)
            self.e_contado.focus_set()
            return
        try:
            cad = parse_caducidad(self.e_cad.get())
        except ValueError:
            messagebox.showwarning("Caducidad", "Fecha no válida. Usa MM/AAAA (por ejemplo 12/2027) o DD/MM/AAAA.", parent=self)
            self.e_cad.focus_set()
            return
        sumar = False
        ya = item_contado(self.cid, self.codigo_actual)
        if ya is not None:
            r = messagebox.askyesnocancel(
                "Ya contado",
                f"Este producto ya tiene {ya:g} contadas.\n\n"
                f"SÍ = SUMAR estas {contado:g}  (total {ya + contado:g})\n"
                f"NO = REEMPLAZAR por {contado:g}\n"
                f"CANCELAR = no guardar", parent=self)
            if r is None:
                return
            sumar = r
        try:
            guardar_item(self.cid, self.codigo_actual, contado, cad, self.e_nota.get().strip(), sumar)
        except Exception as ex:
            messagebox.showerror("Conteo", str(ex), parent=self)
            return
        self._despues_de_guardar()

    def _siguiente_pendiente(self, desde_codigo):
        hijos = list(self.tree.get_children())
        if desde_codigo in hijos:
            hijos = hijos[hijos.index(desde_codigo) + 1:] + hijos[:hijos.index(desde_codigo)]
        for h in hijos:
            if "contado" not in self.tree.item(h, "tags"):
                return h
        return None

    def _despues_de_guardar(self):
        guardado = self.codigo_actual
        self.codigo_actual = None
        self.refrescar_lista()
        self.actualizar_progreso()
        self.e_contado.delete(0, "end")
        self.e_cad.delete(0, "end")
        self.e_nota.delete(0, "end")
        if self.info["modo"] == "LISTA" and self.vista == "buscar":
            sig = self._siguiente_pendiente(guardado)
            if sig:
                self.tree.selection_set(sig)
                self.tree.see(sig)
                self.cargar_producto(sig)
                return
            messagebox.showinfo("Conteo por lista", "¡Ya no hay productos pendientes en esta lista!\n"
                                "Usa «Revisar y aplicar» para ver las diferencias.", parent=self)
        self.lbl_nombre.config(text="Elige un producto")
        self.lbl_meta.config(text="")
        self.lbl_sistema.config(text="")
        self.lbl_ya.config(text="")
        if self.info["modo"] == "LIBRE":
            self.e_buscar.delete(0, "end")
            self.refrescar_lista()
        self.e_buscar.focus_set()

    def omitir(self):
        sig = self._siguiente_pendiente(self.codigo_actual or "")
        if sig:
            self.tree.selection_set(sig)
            self.tree.see(sig)
            self.cargar_producto(sig)

    def actualizar_progreso(self):
        contados, total = progreso(self.cid)
        self.lbl_progreso.config(text=f"{contados} de {total} contados" if total is not None else f"{contados} productos contados")
        self.btn_contados.config(text=f"Contados ({contados})")

    def exportar_hoja(self):
        nombre = f"hoja_conteo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        try:
            with open(nombre, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["Código", "Producto", "Laboratorio", "Contado", "Caducidad (MM/AAAA)"])
                for cod, nom, lab in productos_hoja(self.cid):
                    w.writerow([cod, nom, lab, "", ""])
            try:
                os.startfile(nombre)
            except Exception:
                pass
            messagebox.showinfo("Hoja de conteo", f"Se guardó el archivo:\n{os.path.abspath(nombre)}\n\n"
                                "Imprímela y captura lo contado en esta pantalla.", parent=self)
        except Exception as ex:
            messagebox.showerror("Hoja de conteo", f"No se pudo crear el archivo:\n{ex}", parent=self)

    def revisar(self):
        if progreso(self.cid)[0] == 0:
            return messagebox.showinfo("Conteo", "Todavía no has contado ningún producto.", parent=self)
        RevisionConteo(self, self.cid, self.pin_fn, self._tras_aplicar)

    def _tras_aplicar(self):
        if self.refrescar:
            try:
                self.refrescar()
            except Exception:
                pass
        self.destroy()


class RevisionConteo(tk.Toplevel):
    def __init__(self, parent, cid, verificar_pin, tras_aplicar):
        super().__init__(parent)
        self.cid, self.pin_fn, self.tras_aplicar = cid, verificar_pin, tras_aplicar
        self.title("Revisar y aplicar conteo")
        self.geometry("1150x700")
        self.configure(bg=FONDO)
        self.datos = revision(cid)
        self.sin_contar = no_contados(cid)
        con_dif = [d for d in self.datos if abs(d["ajuste"]) > 1e-9]
        valor = sum(d["valor"] for d in self.datos)
        tk.Label(self, text="Revisión del conteo", font=("Segoe UI", 20, "bold"), bg=FONDO, fg="#2C3E50").pack(pady=(16, 2))
        tk.Label(self, text=f"{len(self.datos)} productos contados · {len(con_dif)} con diferencia · "
                            f"efecto aproximado en inventario (a costo): ${valor:,.2f}",
                 font=("Segoe UI", 12), bg=FONDO, fg="#5f6b76").pack()
        self.solo_dif = tk.BooleanVar(value=True)
        tk.Checkbutton(self, text="Mostrar solo los que tienen diferencia", variable=self.solo_dif, bg=FONDO,
                       font=("Segoe UI", 11), command=self._pintar).pack(pady=6)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=20, pady=6)
        f1 = tk.Frame(nb, bg=FONDO)
        nb.add(f1, text=" Contados ")
        cols = ("Cod", "Prod", "Cont", "Sis", "Aj", "Nuevo", "Cad")
        self.tree = ttk.Treeview(f1, columns=cols, show="headings", style="Caja.Treeview")
        for c, t, w, a in (("Cod", "CÓDIGO", 100, "center"), ("Prod", "PRODUCTO", 380, "w"), ("Cont", "CONTADO", 90, "center"),
                           ("Sis", "SISTEMA AHORA", 120, "center"), ("Aj", "DIFERENCIA", 100, "center"),
                           ("Nuevo", "QUEDARÁ", 90, "center"), ("Cad", "CADUCIDAD", 110, "center")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a)
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("falta", background="#FADBD8")
        self.tree.tag_configure("sobra", background="#D5F5E3")
        if self.info_lista():
            f2 = tk.Frame(nb, bg=FONDO)
            nb.add(f2, text=f" No contados ({len(self.sin_contar)}) ")
            t2 = ttk.Treeview(f2, columns=("Cod", "Prod", "Lab", "Sis"), show="headings", style="Caja.Treeview")
            for c, t, w in (("Cod", "CÓDIGO", 100), ("Prod", "PRODUCTO", 420), ("Lab", "LAB.", 120), ("Sis", "STOCK EN SISTEMA", 140)):
                t2.heading(c, text=t)
                t2.column(c, width=w, anchor="w" if c == "Prod" else "center")
            for cod, nom, lab, st in self.sin_contar:
                t2.insert("", "end", values=(cod, nom, lab, f"{st:g}"))
            t2.pack(fill="both", expand=True)
            tk.Label(f2, text="Estos productos NO se modifican al aplicar. Revísalos: pueden estar en cero o haberse pasado por alto.",
                     font=("Segoe UI", 11), bg=FONDO, fg="#B9770E").pack(pady=6)
        pie = tk.Frame(self, bg=FONDO)
        pie.pack(pady=12)
        tk.Button(pie, text="Aplicar ajustes al inventario", bg="#1E8449", fg="white", font=("Segoe UI", 13, "bold"),
                  padx=20, pady=10, command=self.aplicar).pack(side="left", padx=8)
        tk.Button(pie, text="Volver al conteo", bg="#5f6b76", fg="white", font=("Segoe UI", 13, "bold"),
                  padx=20, pady=10, command=self.destroy).pack(side="left", padx=8)
        self._pintar()

    def info_lista(self):
        return info_conteo(self.cid)["modo"] == "LISTA"

    def _pintar(self):
        self.tree.delete(*self.tree.get_children())
        for d in self.datos:
            if self.solo_dif.get() and abs(d["ajuste"]) < 1e-9:
                continue
            tag = () if abs(d["ajuste"]) < 1e-9 else (("falta",) if d["ajuste"] < 0 else ("sobra",))
            cad = d["caducidad"][8:10] + "/" + d["caducidad"][5:7] + "/" + d["caducidad"][:4] if d["caducidad"] else ""
            self.tree.insert("", "end", values=(d["codigo"], d["nombre"], f"{d['contado']:g}", f"{d['actual']:g}",
                                                f"{d['ajuste']:+g}", f"{d['nuevo']:g}", cad), tags=tag)

    def aplicar(self):
        con_dif = [d for d in self.datos if abs(d["ajuste"]) > 1e-9 or d["caducidad"]]
        if not con_dif:
            return messagebox.showinfo("Conteo", "No hay diferencias ni fechas que aplicar.", parent=self)
        if not self.pin_fn():
            return
        if not messagebox.askyesno("Aplicar conteo",
                                   f"Se corregirá el inventario de {len(con_dif)} productos.\n"
                                   "Cada cambio quedará en el Historial de movimientos.\n\n¿Aplicar ahora?", parent=self):
            return
        try:
            n, valor = aplicar_conteo(self.cid)
        except Exception as ex:
            return messagebox.showerror("Conteo", f"No se aplicó nada.\n\n{ex}", parent=self)
        messagebox.showinfo("Conteo aplicado", f"Listo. Se ajustaron {n} productos.\n"
                            f"Efecto en inventario (a costo): ${valor:,.2f}", parent=self)
        self.destroy()
        self.tras_aplicar()