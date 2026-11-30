"""
cortes.py - Corte de caja automático por turno.

Turnos (se pueden cambiar en la tabla configuracion):
    turno 1: de 'turno1_inicio' (08:00) a 'turno2_inicio' (15:00)
    turno 2: de 'turno2_inicio' (15:00) a 'turno_cierre'  (21:00)

Cómo funciona:
  * Cada 20 s el sistema revisa la hora. Al llegar a las 15:00 y a las 21:00 genera
    el corte del turno, lo guarda en la tabla cortes_turno, lo imprime y muestra
    una ventana con el resultado.
  * Si el sistema estaba cerrado a esa hora, al abrirlo genera el corte pendiente
    (el de hoy y el de ayer) usando la hora exacta del turno, no la hora actual,
    así que no se mezclan ventas de otro turno. En ese caso NO imprime solo.
  * Al cerrar el programa a media jornada ofrece hacer el corte antes de salir.
  * Es un corte por reloj: el turno 1 va de las 00:00 a las 15:00 y el turno 2
    de las 15:00 a las 21:00. Lo vendido después de las 21:00 no entra al corte
    del turno 2; sí aparece en el Corte Z del día (Finanzas).

El efectivo esperado en cajón es ACUMULADO del día (fondo + todo el efectivo desde
las 00:00), porque el cajón es el mismo para los dos turnos.
"""
import json
import tkinter as tk
from datetime import datetime, time, timedelta
from tkinter import ttk, messagebox

from database import db
from modulos import impresion

FMT = "%Y-%m-%d %H:%M:%S"


# ---------------------------------------------------------------- configuración
def _cfg(clave, defecto=""):
    return impresion._leer_config(clave, defecto)


def _set_cfg(clave, valor):
    conn = db.conectar()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM configuracion WHERE clave=?", (clave,))
    if cur.fetchone():
        cur.execute("UPDATE configuracion SET valor=? WHERE clave=?", (valor, clave))
    else:
        cur.execute("INSERT INTO configuracion (clave, valor) VALUES (?, ?)", (clave, valor))
    conn.commit()
    conn.close()


def _hora(texto, defecto):
    try:
        h, m = str(texto).strip().split(":")
        return time(int(h), int(m))
    except Exception:
        h, m = defecto.split(":")
        return time(int(h), int(m))


def horarios():
    return (_hora(_cfg("turno1_inicio", "08:00"), "08:00"),
            _hora(_cfg("turno2_inicio", "15:00"), "15:00"),
            _hora(_cfg("turno_cierre", "21:00"), "21:00"))


def ventana(fecha, turno):
    """(desde, hasta) del turno en esa fecha (date)."""
    _t1, t2, cierre = horarios()
    if turno == 1:
        return datetime.combine(fecha, time(0, 0)), datetime.combine(fecha, t2)
    return datetime.combine(fecha, t2), datetime.combine(fecha, cierre)


def crear_tabla():
    conn = db.conectar()
    conn.execute("""CREATE TABLE IF NOT EXISTS cortes_turno (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT NOT NULL, turno INTEGER NOT NULL,
        desde TEXT, hasta TEXT, generado TEXT,
        automatico INTEGER DEFAULT 1,
        datos TEXT, texto TEXT,
        efectivo_contado REAL, diferencia REAL,
        UNIQUE(fecha, turno))""")
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------- cálculo
def _clasificar(metodo):
    """Misma lógica que el Corte Z de Finanzas."""
    met = str(metodo or "").upper()
    if met.startswith("EMPLEADO"):
        return "credito"
    if "EFECTIVO" in met:
        return "efectivo"
    if "TARJ" in met or "SMART" in met:
        return "tarjeta"
    if "TRANS" in met:
        return "transf"
    if met.startswith("CR"):
        return "credito"
    if met.startswith("ABONO"):
        return "abono_venta"
    return "otros"


def _sumas(cur, desde, hasta):
    d = {k: 0.0 for k in ("efectivo", "tarjeta", "transf", "otros", "credito", "abono_venta",
                          "abonos", "abonos_en_venta", "otros_ingresos", "retiros", "devoluciones")}
    cur.execute("""SELECT metodo_pago, SUM(total), COUNT(*) FROM ventas
                   WHERE datetime(fecha)>=? AND datetime(fecha)<? GROUP BY metodo_pago""", (desde, hasta))
    tickets = 0
    for metodo, monto, cant in cur.fetchall():
        d[_clasificar(metodo)] += monto or 0
        tickets += cant or 0
    cur.execute("""SELECT tipo, motivo, monto FROM movimientos_caja
                   WHERE datetime(fecha)>=? AND datetime(fecha)<?""", (desde, hasta))
    for tipo, motivo, monto in cur.fetchall():
        mot = str(motivo or "").upper()
        monto = monto or 0
        if tipo == "INGRESO":
            if "ABONO" in mot or "LIQUIDACI" in mot:
                d["abonos"] += monto
                if "TICKET" in mot:
                    d["abonos_en_venta"] += monto
            else:
                d["otros_ingresos"] += monto
        elif tipo == "RETIRO":
            if "DEVOLUCI" in mot or "CANCELAD" in mot:
                d["devoluciones"] += monto
            else:
                d["retiros"] += monto
    d["tickets"] = tickets
    return d


def _neto_efectivo(d):
    return d["efectivo"] + d["abonos"] + d["otros_ingresos"] - d["retiros"] - d["devoluciones"]


def calcular(fecha, turno, hasta=None):
    desde, hasta_prog = ventana(fecha, turno)
    hasta = hasta or hasta_prog
    ini_dia = datetime.combine(fecha, time(0, 0))
    conn = db.conectar()
    cur = conn.cursor()
    t = _sumas(cur, desde.strftime(FMT), hasta.strftime(FMT))
    dia = _sumas(cur, ini_dia.strftime(FMT), hasta.strftime(FMT))
    cur.execute("SELECT valor FROM configuracion WHERE clave=?", (f"fondo_{fecha.strftime('%Y-%m-%d')}",))
    fila = cur.fetchone()
    conn.close()
    try:
        fondo = float(fila[0]) if fila else 500.00     # mismo valor por defecto que Finanzas
    except (TypeError, ValueError):
        fondo = 500.00

    digital = t["tarjeta"] + t["transf"] + t["otros"]
    t.update({
        "fecha": fecha.strftime("%Y-%m-%d"), "turno": turno,
        "desde": desde.strftime(FMT), "hasta": hasta.strftime(FMT),
        "digital": digital,
        "efectivo_turno": _neto_efectivo(t),
        "cobrado": t["efectivo"] + t["abonos"] + t["otros_ingresos"] + digital,
        "fiado": max(t["credito"] + t["abono_venta"] - t["abonos_en_venta"], 0),
        "fondo": fondo,
        "esperado": fondo + _neto_efectivo(dia),
        "corte_anticipado": hasta < hasta_prog,
    })
    return t


def texto(d, contado=None, automatico=True):
    """Ticket de 32 columnas."""
    L = impresion._lr
    m = lambda v: f"${v:,.2f}"
    t1, t2, cierre = horarios()
    ini, fin = (t1, t2) if d["turno"] == 1 else (t2, cierre)
    f = datetime.strptime(d["fecha"], "%Y-%m-%d").strftime("%d/%m/%Y")
    hasta = datetime.strptime(d["hasta"], FMT)
    s = ["=" * 32, "CLINICA VETERINARIA BEETHOVEN".center(32).rstrip(), "=" * 32,
         f"CORTE DE TURNO {d['turno']}".center(32).rstrip(),
         f"Fecha: {f}",
         f"Turno: {ini.strftime('%H:%M')} a {fin.strftime('%H:%M')}"]
    if d["corte_anticipado"]:
        s.append(f"Corte hecho a las {hasta.strftime('%H:%M')}")
    s += [f"Tipo: {'AUTOMATICO' if automatico else 'MANUAL'}", "-" * 32,
          f"VENTAS DEL TURNO ({d['tickets']} tickets)",
          L("Efectivo", m(d["efectivo"])),
          L("Tarjeta", m(d["tarjeta"])),
          L("Transferencia", m(d["transf"]))]
    if d["otros"]:
        s.append(L("Otros (vales/link)", m(d["otros"])))
    if d["fiado"]:
        s.append(L("Fiado (no cobrado)", m(d["fiado"])))
    s += ["-" * 32, "MOVIMIENTOS DE EFECTIVO",
          L("Abonos de deudas", m(d["abonos"]))]
    if d["otros_ingresos"]:
        s.append(L("Otros ingresos", m(d["otros_ingresos"])))
    s += [L("Gastos/retiros", m(d["retiros"])),
          L("Devoluciones", m(d["devoluciones"])),
          "-" * 32,
          L("EFECTIVO DEL TURNO", m(d["efectivo_turno"])),
          L("Fondo del dia", m(d["fondo"])),
          L("ESPERADO EN CAJON", m(d["esperado"])),
          "(acumulado del dia)"]
    if contado is not None:
        s += [L("CONTADO", m(contado)), L("DIFERENCIA", m(contado - d["esperado"]))]
    s += ["=" * 32,
          L("COBRADO EN EL TURNO", m(d["cobrado"])),
          "=" * 32,
          "Generado: " + datetime.now().strftime("%d/%m/%Y %H:%M"),
          "Firma:", "", "______________________________"]
    return "\n".join(s) + "\n"


# ------------------------------------------------------------------ persistencia
def existe(fecha, turno):
    conn = db.conectar()
    r = conn.execute("SELECT 1 FROM cortes_turno WHERE fecha=? AND turno=?",
                     (fecha.strftime("%Y-%m-%d"), turno)).fetchone()
    conn.close()
    return bool(r)


def hay_actividad(desde, hasta):
    a, b = desde.strftime(FMT), hasta.strftime(FMT)
    conn = db.conectar()
    v = conn.execute("SELECT COUNT(*) FROM ventas WHERE datetime(fecha)>=? AND datetime(fecha)<?", (a, b)).fetchone()[0]
    m = conn.execute("SELECT COUNT(*) FROM movimientos_caja WHERE datetime(fecha)>=? AND datetime(fecha)<?", (a, b)).fetchone()[0]
    conn.close()
    return (v + m) > 0


def generar(fecha, turno, hasta=None, automatico=True):
    """Calcula y guarda el corte. Devuelve (id, creado). Si ya existía, creado=False."""
    d = calcular(fecha, turno, hasta)
    txt = texto(d, None, automatico)
    conn = db.conectar()
    cur = conn.cursor()
    cur.execute("""INSERT OR IGNORE INTO cortes_turno
                   (fecha, turno, desde, hasta, generado, automatico, datos, texto)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (d["fecha"], turno, d["desde"], d["hasta"], datetime.now().strftime(FMT),
                 1 if automatico else 0, json.dumps(d), txt))
    creado = cur.rowcount > 0
    conn.commit()
    cid = conn.execute("SELECT id FROM cortes_turno WHERE fecha=? AND turno=?", (d["fecha"], turno)).fetchone()[0]
    conn.close()
    return cid, creado


def _fila(cid):
    conn = db.conectar()
    r = conn.execute("""SELECT id, fecha, turno, hasta, automatico, datos, texto, efectivo_contado
                        FROM cortes_turno WHERE id=?""", (cid,)).fetchone()
    conn.close()
    return r


def registrar_contado(cid, contado):
    """Guarda el efectivo contado, calcula la diferencia y devuelve el ticket actualizado."""
    r = _fila(cid)
    d = json.loads(r[5])
    txt = texto(d, contado, bool(r[4]))
    conn = db.conectar()
    conn.execute("UPDATE cortes_turno SET efectivo_contado=?, diferencia=?, texto=? WHERE id=?",
                 (contado, contado - d["esperado"], txt, cid))
    conn.commit()
    conn.close()
    return txt


def imprimir_corte(cid):
    return impresion.imprimir_texto(_fila(cid)[6])


# ---------------------------------------------------------------------- ventanas
def mostrar_corte(parent, cid, impreso=False, error=""):
    fila = _fila(cid)
    top = tk.Toplevel(parent)
    top.title("Corte de turno")
    top.configure(bg="#F4F6F7")
    top.geometry("700x780")
    estado = {"texto": fila[6]}

    tk.Label(top, text=f"✂  Corte del turno {fila[2]}", font=("Segoe UI", 20, "bold"),
             bg="#F4F6F7", fg="#2C3E50").pack(pady=(15, 2))
    if error:
        msg, color = f"No se pudo imprimir: {error}", "#c0392b"
    elif impreso:
        msg, color = "Se imprimió automáticamente.", "#27ae60"
    else:
        msg, color = "Corte generado. Usa Imprimir si lo necesitas.", "#7f8c8d"
    lbl_estado = tk.Label(top, text=msg, font=("Segoe UI", 12), bg="#F4F6F7", fg=color, wraplength=640)
    lbl_estado.pack()

    f_txt = tk.Frame(top, bg="#F4F6F7")
    f_txt.pack(fill="both", expand=True, padx=20, pady=10)
    caja = tk.Text(f_txt, font=("Consolas", 13), width=36, wrap="none", bg="white", relief="solid", bd=1)
    sb = ttk.Scrollbar(f_txt, orient="vertical", command=caja.yview)
    caja.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    caja.pack(side="left", fill="both", expand=True)

    def pintar(txt):
        caja.config(state="normal")
        caja.delete("1.0", "end")
        caja.insert("1.0", txt)
        caja.config(state="disabled")
    pintar(estado["texto"])

    f_cont = tk.Frame(top, bg="#F4F6F7")
    f_cont.pack(pady=5)
    tk.Label(f_cont, text="Efectivo contado en cajón:", font=("Segoe UI", 12, "bold"), bg="#F4F6F7").pack(side="left", padx=8)
    e_cont = tk.Entry(f_cont, font=("Segoe UI", 16), width=10, justify="right", bd=2, relief="groove")
    e_cont.pack(side="left", ipady=4)
    if fila[7] is not None:
        e_cont.insert(0, f"{fila[7]:.2f}")

    def guardar_contado():
        try:
            v = float(e_cont.get().strip().replace("$", "").replace(",", "."))
        except ValueError:
            messagebox.showwarning("Efectivo contado", "Escribe la cantidad contada (solo números).", parent=top)
            return
        estado["texto"] = registrar_contado(cid, v)
        pintar(estado["texto"])
        lbl_estado.config(text="Diferencia calculada y guardada. Imprime de nuevo si lo necesitas.", fg="#2980b9")

    tk.Button(f_cont, text="Guardar y calcular diferencia", font=("Segoe UI", 11, "bold"), bg="#2980b9", fg="white",
              pady=4, command=guardar_contado).pack(side="left", padx=10)

    def imprimir():
        ok, err = impresion.imprimir_texto(estado["texto"])
        if ok:
            lbl_estado.config(text="Enviado a la impresora.", fg="#27ae60")
        else:
            lbl_estado.config(text=f"No se pudo imprimir: {err}", fg="#c0392b")

    f_btn = tk.Frame(top, bg="#F4F6F7")
    f_btn.pack(pady=(10, 20))
    tk.Button(f_btn, text="🖨️ Imprimir", font=("Segoe UI", 13, "bold"), bg="#E67E22", fg="white", width=14, pady=8,
              command=imprimir).pack(side="left", padx=10)
    tk.Button(f_btn, text="Cerrar", font=("Segoe UI", 13, "bold"), bg="#7f8c8d", fg="white", width=14, pady=8,
              command=top.destroy).pack(side="left", padx=10)
    return top


def abrir_historial(parent):
    """Lista de cortes de turno guardados; doble clic para abrir uno."""
    crear_tabla()
    top = tk.Toplevel(parent)
    top.title("Historial de cortes de turno")
    top.geometry("1000x560")
    top.configure(bg="#F4F6F7")
    tk.Label(top, text="🕒 Cortes de turno guardados  (doble clic para abrir)", font=("Segoe UI", 15, "bold"),
             bg="#F4F6F7", fg="#2C3E50").pack(pady=12)
    cols = ("Fecha", "Turno", "Corte a las", "Cobrado", "Esperado", "Contado", "Diferencia", "Tipo")
    tree = ttk.Treeview(top, columns=cols, show="headings", style="Caja.Treeview")
    for c, w in zip(cols, (110, 70, 100, 120, 120, 120, 120, 100)):
        tree.heading(c, text=c)
        tree.column(c, width=w, anchor="center")
    tree.pack(fill="both", expand=True, padx=15, pady=(0, 15))

    conn = db.conectar()
    filas = conn.execute("SELECT id, fecha, turno, hasta, automatico, datos, efectivo_contado FROM cortes_turno "
                         "ORDER BY fecha DESC, turno DESC").fetchall()
    conn.close()
    for cid, fecha, turno, hasta, auto, datos, contado in filas:
        d = json.loads(datos)
        fx = datetime.strptime(fecha, "%Y-%m-%d").strftime("%d/%m/%Y")
        dif = "" if contado is None else f"${contado - d['esperado']:,.2f}"
        tree.insert("", "end", iid=str(cid), values=(
            fx, turno, hasta[11:16], f"${d['cobrado']:,.2f}", f"${d['esperado']:,.2f}",
            "" if contado is None else f"${contado:,.2f}", dif, "Auto" if auto else "Manual"))
    tree.bind("<Double-1>", lambda e: tree.selection() and mostrar_corte(top, int(tree.selection()[0])))
    return top


# ------------------------------------------------------------------- programador
class ProgramadorCortes:
    def __init__(self, root, intervalo_ms=20000):
        self.root = root
        self.intervalo = intervalo_ms

    def iniciar(self):
        try:
            crear_tabla()
            if not _cfg("cortes_desde"):
                _set_cfg("cortes_desde", datetime.now().strftime("%Y-%m-%d"))
        except Exception:
            return
        self.root.after(4000, self._ciclo)

    def _ciclo(self):
        try:
            self.revisar()
        except Exception as e:
            try:
                with open("errores_hardware.log", "a", encoding="utf-8") as lg:
                    lg.write(f"{datetime.now().isoformat()} cortes: {e}\n")
            except Exception:
                pass
        finally:
            self.root.after(self.intervalo, self._ciclo)

    def revisar(self):
        ahora = datetime.now()
        try:
            desde_cfg = datetime.strptime(_cfg("cortes_desde", ahora.strftime("%Y-%m-%d")), "%Y-%m-%d").date()
        except ValueError:
            desde_cfg = ahora.date()
        for dias_atras in (1, 0):
            fecha = (ahora - timedelta(days=dias_atras)).date()
            if fecha < desde_cfg:
                continue
            for turno in (1, 2):
                desde, hasta = ventana(fecha, turno)
                if ahora < hasta or existe(fecha, turno):
                    continue
                en_vivo = (ahora - hasta) <= timedelta(minutes=10)
                if not en_vivo and not hay_actividad(desde, hasta):
                    continue
                cid, creado = generar(fecha, turno, automatico=True)
                if creado:
                    self._avisar(cid, imprimir=en_vivo)

    def _avisar(self, cid, imprimir):
        error, impreso = "", False
        if imprimir and _cfg("corte_auto_imprimir", "1") == "1":
            ok, error = imprimir_corte(cid)
            impreso = ok
        mostrar_corte(self.root, cid, impreso=impreso, error=error)

    def pendiente_al_cerrar(self, parent):
        """Si el turno en curso no tiene corte, ofrece hacerlo antes de cerrar el programa."""
        ahora = datetime.now()
        fecha = ahora.date()
        for turno in (1, 2):
            desde, hasta = ventana(fecha, turno)
            if desde <= ahora < hasta:
                if existe(fecha, turno) or not hay_actividad(desde, ahora):
                    return
                if messagebox.askyesno(
                        "Corte de turno",
                        f"El turno {turno} todavía no tiene corte (se hará automáticamente a las "
                        f"{hasta.strftime('%H:%M')}).\n\n¿Hacer el corte ahora, antes de cerrar el programa?",
                        parent=parent):
                    cid, _ = generar(fecha, turno, hasta=ahora, automatico=False)
                    ok, err = imprimir_corte(cid)
                    top = mostrar_corte(parent, cid, impreso=ok, error=err)
                    parent.wait_window(top)
                return