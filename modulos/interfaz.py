"""
interfaz.py - Ajustes globales de interfaz.

1) Cuadros de diálogo grandes: reemplaza simpledialog.askstring/askfloat/askinteger
   (esos cuadros minúsculos de Tk) por versiones con letra grande. Como todo el
   sistema los llama como simpledialog.askfloat(...), no hay que tocar cada llamada.

2) Minimizar: al minimizar la ventana principal, las ventanas abiertas encima
   (cobro, cuentas por cobrar, alertas...) se esconden con ella y reaparecen al
   restaurar. Antes se quedaban sueltas en pantalla.

Uso (una sola vez, en main.py):   interfaz.instalar(root)
"""
import tkinter as tk
from tkinter import simpledialog, ttk

FONDO = "#F4F6F7"
FUENTE = ("Segoe UI", 13)
FUENTE_ENTRY = ("Segoe UI", 18)
FUENTE_BTN = ("Segoe UI", 12, "bold")


def _centrar(win, parent):
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    try:
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
    except Exception:
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 3
    win.geometry(f"+{max(x, 0)}+{max(y, 0)}")


def _pedir(titulo, mensaje, parent, inicial, show, convertir, validar):
    """Cuadro grande con una caja de texto. Devuelve el valor o None si cancelan."""
    parent = parent or tk._default_root
    top = tk.Toplevel(parent)
    top.title(titulo or "")
    top.configure(bg=FONDO)
    top.resizable(False, False)
    try:
        top.transient(parent.winfo_toplevel())
    except Exception:
        pass
    resultado = {"v": None}

    tk.Label(top, text=mensaje or "", font=FUENTE, bg=FONDO, fg="#2C3E50",
             justify="left", wraplength=520).pack(padx=30, pady=(25, 10), anchor="w")
    var = tk.StringVar(value="" if inicial is None else str(inicial))
    ent = tk.Entry(top, textvariable=var, font=FUENTE_ENTRY, show=show or "", width=24, bd=2, relief="groove")
    ent.pack(padx=30, pady=5, ipady=6)
    lbl_err = tk.Label(top, text="", font=("Segoe UI", 11), bg=FONDO, fg="#c0392b")
    lbl_err.pack()

    def aceptar(_e=None):
        try:
            valor = convertir(var.get())
        except ValueError:
            lbl_err.config(text="Escribe un valor válido.")
            return
        msg = validar(valor)
        if msg:
            lbl_err.config(text=msg)
            return
        resultado["v"] = valor
        top.destroy()

    def cancelar(_e=None):
        top.destroy()

    fila = tk.Frame(top, bg=FONDO)
    fila.pack(pady=(5, 25))
    tk.Button(fila, text="Aceptar", font=FUENTE_BTN, bg="#27ae60", fg="white", width=12, pady=6,
              command=aceptar).pack(side="left", padx=10)
    tk.Button(fila, text="Cancelar", font=FUENTE_BTN, bg="#7f8c8d", fg="white", width=12, pady=6,
              command=cancelar).pack(side="left", padx=10)
    top.bind("<Return>", aceptar)
    top.bind("<Escape>", cancelar)
    top.protocol("WM_DELETE_WINDOW", cancelar)

    _centrar(top, parent)
    try:
        top.wait_visibility()
        top.grab_set()
    except tk.TclError:
        pass
    ent.focus_force()
    ent.select_range(0, "end")
    top.wait_window()
    return resultado["v"]


def _askstring(title=None, prompt=None, **kw):
    return _pedir(title, prompt, kw.get("parent"), kw.get("initialvalue"), kw.get("show"),
                  str, lambda v: None)


def _limites(mn, mx):
    def validar(v):
        if mn is not None and v < mn:
            return f"El valor debe ser mayor o igual a {mn:g}."
        if mx is not None and v > mx:
            return f"El valor debe ser menor o igual a {mx:g}."
        return None
    return validar


def _askfloat(title=None, prompt=None, **kw):
    conv = lambda s: float(s.strip().replace("$", "").replace(",", "."))
    return _pedir(title, prompt, kw.get("parent"), kw.get("initialvalue"), None,
                  conv, _limites(kw.get("minvalue"), kw.get("maxvalue")))


def _askinteger(title=None, prompt=None, **kw):
    return _pedir(title, prompt, kw.get("parent"), kw.get("initialvalue"), None,
                  lambda s: int(s.strip()), _limites(kw.get("minvalue"), kw.get("maxvalue")))


def _toplevels(widget):
    for w in widget.winfo_children():
        if isinstance(w, tk.Toplevel):
            yield w
        yield from _toplevels(w)


def instalar(root):
    simpledialog.askstring = _askstring
    simpledialog.askfloat = _askfloat
    simpledialog.askinteger = _askinteger

    # Tablas grandes (Caja, historial de cortes)
    estilo = ttk.Style(root)
    estilo.configure("Caja.Treeview", font=("Segoe UI", 13), rowheight=36)
    estilo.configure("Caja.Treeview.Heading", font=("Segoe UI", 12, "bold"),
                     background="#2C3E50", foreground="white", relief="flat")
    estilo.map("Caja.Treeview.Heading", background=[("active", "#34495E")])
    estilo.map("Caja.Treeview", background=[("selected", "#455A64")], foreground=[("selected", "white")])

    escondidas = []

    def al_minimizar(e):
        if e.widget is not root:
            return
        try:
            if root.state() != "iconic":
                return
            for w in _toplevels(root):
                if w.state() == "normal":
                    w.withdraw()
                    escondidas.append(w)
        except tk.TclError:
            pass

    def al_restaurar(e):
        if e.widget is not root or not escondidas:
            return
        while escondidas:
            w = escondidas.pop()
            try:
                w.deiconify()
            except tk.TclError:
                pass

    root.bind("<Unmap>", al_minimizar, add="+")
    root.bind("<Map>", al_restaurar, add="+")