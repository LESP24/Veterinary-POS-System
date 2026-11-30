"""
impresion.py - Tickets y cajón de dinero para impresoras térmicas (ESC/POS).

Por qué existe:
  Antes el ticket se mandaba con os.startfile(..., "print"), que imprime un .txt
  a través del driver de Windows (Bloc de notas). El driver usa su propia fuente y
  su propio ancho de página, y por eso en la térmica de 58 mm salían 3 o 4
  letras por renglón.
  Aquí se manda el texto directo a la impresora en modo RAW (bytes ESC/POS), sin
  pasar por fuentes ni márgenes del driver. El mismo canal sirve para abrir el
  cajón: casi todos los cajones (Qian incluido) se conectan por cable RJ11 a la
  impresora, y es la impresora la que da el pulso que lo abre.

Requiere en Windows:  pip install pywin32
"""
import re
import textwrap
import unicodedata

try:
    import win32print
except ImportError:          # no es Windows o falta pywin32
    win32print = None

from database import db

ANCHO = 32                    # caracteres por renglón (58 mm). Para 80 mm usar 48.

ESC_INIT = b"\x1b\x40"                # reiniciar impresora
PULSO_CAJON_PIN2 = b"\x1b\x70\x00\x19\xfa"   # abre cajón (conector pin 2, el más común)
PULSO_CAJON_PIN5 = b"\x1b\x70\x01\x19\xfa"   # variante para cajones en pin 5
CORTE_PARCIAL = b"\x1d\x56\x42\x00"           # avanza y corta


# ---------------------------------------------------------------- utilidades
def _leer_config(clave, defecto=""):
    try:
        conn = db.conectar()
        fila = conn.execute("SELECT valor FROM configuracion WHERE clave=?", (clave,)).fetchone()
        conn.close()
        if fila and fila[0] is not None and str(fila[0]).strip():
            return str(fila[0]).strip()
    except Exception:
        pass
    return defecto


def limpiar(txt):
    """Quita acentos y signos raros: las térmicas suelen venir con otra tabla
    de caracteres y mostrarían símbolos basura en lugar de á, é, ñ, ¡."""
    txt = str(txt).replace("¡", "").replace("¿", "")
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    return txt.encode("ascii", "ignore").decode("ascii")   # emojis y símbolos se omiten


def listar_impresoras():
    if win32print is None:
        return []
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [p[2] for p in win32print.EnumPrinters(flags)]


def nombre_impresora():
    """Impresora configurada ('impresora_ticket' en la tabla configuracion);
    si no hay, la predeterminada de Windows."""
    nombre = _leer_config("impresora_ticket")
    if nombre:
        return nombre
    return win32print.GetDefaultPrinter()


def enviar_raw(datos):
    """Manda bytes directo a la impresora. Devuelve (ok, mensaje_error)."""
    if win32print is None:
        return False, "Falta instalar pywin32 (pip install pywin32) o no es Windows."
    try:
        nombre = nombre_impresora()
        h = win32print.OpenPrinter(nombre)
        try:
            win32print.StartDocPrinter(h, 1, ("Ticket", None, "RAW"))
            try:
                win32print.StartPagePrinter(h)
                win32print.WritePrinter(h, datos)
                win32print.EndPagePrinter(h)
            finally:
                win32print.EndDocPrinter(h)
        finally:
            win32print.ClosePrinter(h)
        return True, ""
    except Exception as e:
        return False, f"{e}"


# -------------------------------------------------------------------- ticket
def _lr(izq, der, ancho=ANCHO):
    """Texto a la izquierda y monto a la derecha, en un solo renglón."""
    izq, der = limpiar(izq), limpiar(der)
    espacio = ancho - len(izq) - len(der)
    if espacio < 1:
        izq = izq[: max(0, ancho - len(der) - 1)]
        espacio = 1
    return izq + " " * espacio + der


def texto_ticket(folio, fecha_hora, items, total, recibido=None, saldo_pendiente=None,
                 titulo="CLINICA VETERINARIA BEETHOVEN"):
    """Arma el ticket como texto plano de ANCHO columnas."""
    L = []
    L.append("=" * ANCHO)
    L.append(limpiar(titulo).center(ANCHO).rstrip())
    L.append("=" * ANCHO)
    L.append(f"Folio: {folio}")
    L.append(f"Fecha: {fecha_hora}")
    L.append("-" * ANCHO)
    for it in items:
        nombre = limpiar(it.get("nombre", "VARIOS")).upper()
        L.extend(textwrap.wrap(nombre, ANCHO) or [""])
        cant = it.get("cantidad", 1)
        precio = float(it.get("precio", 0))
        L.append(_lr(f"  {cant:g} x ${precio:,.2f}", f"${float(it.get('subtotal', 0)):,.2f}"))
    L.append("-" * ANCHO)
    L.append(_lr("TOTAL A PAGAR:", f"${float(total):,.2f}"))
    if recibido is not None:
        L.append(_lr("RECIBIDO:", f"${float(recibido):,.2f}"))
        cambio = float(recibido) - float(total)
        if saldo_pendiente is not None:
            L.append(_lr("SALDO PENDIENTE:", f"${float(saldo_pendiente):,.2f}"))
        elif cambio > 0:
            L.append(_lr("CAMBIO:", f"${cambio:,.2f}"))
    L.append("=" * ANCHO)
    L.append("Gracias por su compra!".center(ANCHO).rstrip())
    L.append("=" * ANCHO)
    return "\n".join(L) + "\n"


def texto_a_bytes(texto, cortar=True):
    datos = ESC_INIT + limpiar(texto).replace("\r", "").replace("\n", "\r\n").encode("ascii", "replace")
    datos += b"\r\n\r\n\r\n"
    if cortar:
        datos += CORTE_PARCIAL
    return datos


def imprimir_ticket(folio, fecha_hora, items, total, recibido=None, saldo_pendiente=None):
    """Imprime el ticket en la térmica. Devuelve (ok, mensaje_error)."""
    texto = texto_ticket(folio, fecha_hora, items, total, recibido, saldo_pendiente)
    return enviar_raw(texto_a_bytes(texto))


def _ajustar_linea(linea):
    """Devuelve la línea en 1 o más renglones de ANCHO columnas."""
    linea = linea.rstrip()
    if len(linea) <= ANCHO:
        return [linea]
    if len(set(linea.strip())) == 1:                # ======  o  ------
        return [linea.strip()[0] * ANCHO]
    # Reducir espacios repetidos (alineación con relleno) antes de partir el renglón
    while len(linea) > ANCHO and "  " in linea:
        i = linea.rindex("  ")
        linea = linea[:i] + linea[i + 1:]
    if len(linea) <= ANCHO:
        return [linea]
    return textwrap.wrap(linea, ANCHO) or [""]


def imprimir_texto(texto, cortar=True):
    """Imprime texto libre (p. ej. corte Z). Se ajusta al ancho del papel."""
    renglones = []
    for linea in limpiar(texto).splitlines():
        renglones.extend(_ajustar_linea(linea))
    return enviar_raw(texto_a_bytes("\n".join(renglones), cortar))


# -------------------------------------------------------------------- cajón
def abrir_cajon():
    """Abre el cajón. Primero por la impresora (RJ11). Si en Configuración se
    guardó un puerto COM explícito, también se intenta por serial.
    Devuelve (ok, mensaje_error)."""
    pulso = PULSO_CAJON_PIN5 if _leer_config("cajon_pin", "2") == "5" else PULSO_CAJON_PIN2
    ok, msg = enviar_raw(ESC_INIT + pulso)

    puerto = _leer_config("puerto_cajon")
    if puerto and re.fullmatch(r"COM\d+", puerto.upper()):
        try:
            import serial
            with serial.Serial(puerto, 9600, timeout=1) as s:
                s.write(PULSO_CAJON_PIN2)
            return True, ""
        except Exception as e:
            msg = (msg + " | " if msg else "") + f"serial {puerto}: {e}"
    return ok, msg