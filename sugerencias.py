"""
sugerencias.py
Cruza INVENTARIO + VENTAS + CATALOGO DE PROVEEDORES para responder:
  - ¿qué se acabó y se vende?        (comprar ya)
  - ¿qué se está acabando?           (comprar pronto)
  - ¿qué no se mueve?                (no comprar / dinero detenido)
  - ¿hay un proveedor más barato?    (oportunidad de precio)

No usa Tkinter. Solo LEE ventas e inventario; lo unico que escribe es la tabla
'vinculo_inventario' (que producto del inventario es cual producto del catalogo).
"""
import math
import re
import difflib
from datetime import datetime, timedelta

from lector_pdf import normalizar
from catalogo import clave_nombre

_FORMATOS_FECHA = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
                   "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y")

_STOP = {"de", "a", "base", "y", "ml", "mg", "g", "gr", "kg", "l", "lt", "tab", "tabs", "tabletas", "solucion",
         "suspension", "pets", "pet", "con", "para", "el", "la", "por", "al", "en", "polvo", "pasta", "sol"}


# ------------------------------------------------------------------ utilidades
def crear_tablas(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS vinculo_inventario (
            codigo_producto TEXT NOT NULL,
            precio_id INTEGER NOT NULL,
            UNIQUE(codigo_producto, precio_id)
        )
    """)
    conn.commit()


def _fecha(txt):
    if not txt:
        return None
    txt = str(txt).strip()
    for fmt in _FORMATOS_FECHA:
        try:
            return datetime.strptime(txt[:26] if "%f" in fmt else txt, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(txt)
    except ValueError:
        return None


def _cols(conn, tabla):
    try:
        return [r[1] for r in conn.execute(f"PRAGMA table_info({tabla})").fetchall()]
    except Exception:
        return []


def _tokens(txt):
    return {t for t in normalizar(txt).split() if t not in _STOP and not t.replace(".", "").isdigit() and len(t) > 2}


def _toks_todos(txt):
    """palabras y numeros, separando '60ml' en '60' 'ml' (para que '60ml' y '60 ml' coincidan)."""
    t = re.sub(r"(\d)([a-z])", r"\1 \2", normalizar(txt))
    t = re.sub(r"([a-z])(\d)", r"\1 \2", t)
    return {x for x in t.split() if x not in ("de", "a", "y", "con", "para", "el", "la")}


def _parecido(a, b):
    """a = nombre en el inventario (corto), b = texto del catalogo (puede traer descripcion larga)."""
    ta, tb = _tokens(a), _tokens(b)
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0
    rat = difflib.SequenceMatcher(None, normalizar(a), normalizar(b)).ratio()
    score = 0.6 * jac + 0.4 * rat
    ia, ib = _toks_todos(a), _toks_todos(b)
    if len(ia) >= 2:
        cont = len(ia & ib) / len(ia)              # que parte de MI nombre aparece completa en el catalogo
        if cont >= 0.8:
            score = max(score, 0.55 + 0.4 * cont)  # contener todo mi nombre = 0.95
    return score


def _mismo_lab(lab, prov):
    a, b = normalizar(lab), normalizar(prov)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


# ------------------------------------------------------------------ ventas
def origen_ventas(conn):
    """
    Encuentra de donde sacar la FECHA de cada venta. Devuelve {'join':..., 'fecha':...} o None
    (si no se puede, el analisis usa totales historicos sin fechas).
    """
    det = _cols(conn, "detalle_venta")
    if "codigo_producto" not in det or "cantidad" not in det:
        return None
    for c in ("fecha", "fecha_venta", "fecha_hora"):
        if c in det:
            return {"join": "", "fecha": f"d.{c}"}
    fk = next((c for c in ("venta_id", "id_venta", "folio", "ticket_id", "id_ticket", "ticket", "venta") if c in det), None)
    if not fk:
        return None
    for t in ("ventas", "venta", "tickets"):
        vc = _cols(conn, t)
        fcol = next((c for c in vc if "fecha" in c.lower()), None)
        pk = next((c for c in ("id", "folio", "id_venta", "venta_id", fk) if c in vc), None)
        if fcol and pk:
            return {"join": f"JOIN {t} v ON v.{pk} = d.{fk}", "fecha": f"v.{fcol}"}
    return None


def ventas_por_producto(conn, dias):
    """
    {codigo: {'ventana': pzs vendidas en los ultimos 'dias' (o None si no hay fechas),
              'total': pzs vendidas en toda la historia, 'ultima': datetime o None}}
    + 'fechas_ok' (bool) y 'primera' (primera venta registrada, o None)
    """
    org = origen_ventas(conn)
    res, primera = {}, None
    limite = datetime.now() - timedelta(days=dias)
    if org:
        sql = (f"SELECT d.codigo_producto, d.cantidad, {org['fecha']} FROM detalle_venta d {org['join']} "
               "WHERE d.codigo_producto NOT LIKE 'SERV_%'")
        for cod, cant, f in conn.execute(sql).fetchall():
            fecha = _fecha(f)
            try:
                cant = float(cant or 0)
            except (TypeError, ValueError):
                cant = 0
            r = res.setdefault(str(cod), {"ventana": 0.0, "total": 0.0, "ultima": None})
            r["total"] += cant
            if fecha:
                primera = fecha if primera is None or fecha < primera else primera
                if fecha >= limite:
                    r["ventana"] += cant
                if r["ultima"] is None or fecha > r["ultima"]:
                    r["ultima"] = fecha
        return res, bool(primera), primera
    if "codigo_producto" in _cols(conn, "detalle_venta"):
        for cod, tot in conn.execute("SELECT codigo_producto, SUM(cantidad) FROM detalle_venta "
                                     "WHERE codigo_producto NOT LIKE 'SERV_%' GROUP BY codigo_producto").fetchall():
            res[str(cod)] = {"ventana": None, "total": float(tot or 0), "ultima": None}
    return res, False, None


# ------------------------------------------------------------------ analisis principal
def analizar(conn, dias_ventas=90, cobertura=30, aviso_dias=15):
    """
    Una fila por producto del inventario (excepto servicios) con su estado y sugerencia.
    dias_ventas: ventana para medir cuanto se vende | cobertura: para cuantos dias quieres tener stock
    aviso_dias:  avisar 'por agotarse' si el stock alcanza para menos de estos dias
    """
    hoy = datetime.now()
    ventas, fechas_ok, primera = ventas_por_producto(conn, dias_ventas)
    dias_base = dias_ventas
    if primera:
        dias_base = max(7, min(dias_ventas, (hoy - primera).days + 1))   # sistema nuevo: no diluir las ventas

    stock = {str(c): float(s or 0) for c, s in conn.execute(
        "SELECT codigo_producto, SUM(cantidad) FROM lotes GROUP BY codigo_producto").fetchall()}

    # ofertas de proveedores ligadas al inventario (directas + las del mismo grupo "mismo producto")
    precios = {}
    for r in conn.execute("SELECT p.id, p.nombre, p.costo, p.publico, p.iva, p.vigencia, p.grupo_id, pr.nombre, "
                          "p.presentacion, COALESCE(p.sin_auto, 0), p.proveedor_id "
                          "FROM precios_proveedor p JOIN proveedores pr ON pr.id = p.proveedor_id WHERE p.activo=1"):
        precios[r[0]] = r
    grupos = {}
    for pid, r in precios.items():
        if r[6] is not None:
            grupos.setdefault(r[6], set()).add(pid)
    # el MISMO nombre en proveedores distintos cuenta como el mismo producto (salvo los que se separaron a mano)
    por_clave = {}
    for pid, r in precios.items():
        if not r[9]:
            k = clave_nombre(r[1], r[8])
            if k:
                por_clave.setdefault(k, set()).add(pid)
    auto = {}
    for ids_k in por_clave.values():
        if len({precios[i][10] for i in ids_k}) >= 2:
            for i in ids_k:
                auto[i] = ids_k
    vinc = {}
    for cod, pid in conn.execute("SELECT codigo_producto, precio_id FROM vinculo_inventario"):
        vinc.setdefault(str(cod), set()).add(pid)

    hay_ventas = any(v["total"] > 0 for v in ventas.values())

    filas = []
    for cod, nom, lab, costo, pub, smin in conn.execute(
            "SELECT codigo, nombre, laboratorio, costo_referencia, precio_publico, stock_minimo FROM productos "
            "WHERE codigo NOT LIKE 'SERV_%'").fetchall():
        cod = str(cod)
        try: costo = float(costo or 0)
        except (TypeError, ValueError): costo = 0.0
        try: pub = float(pub or 0)
        except (TypeError, ValueError): pub = 0.0
        try: smin = int(float(smin))
        except (TypeError, ValueError): smin = 1
        st = stock.get(cod, 0.0)
        v = ventas.get(cod, {"ventana": 0.0 if fechas_ok else None, "total": 0.0, "ultima": None})
        vent = v["ventana"]
        vd = (vent / dias_base) if vent else 0.0
        alcance = (st / vd) if (vd > 0 and st > 0) else None

        if not hay_ventas:                                   # aun no hay ventas registradas: solo se puede usar el stock minimo
            if st <= 0:
                # sin ventas que lo respalden, un producto en 0 solo se sugiere si tiene un minimo mayor a 0
                # (minimo 0 = "no necesito tenerlo"); asi no aparecen cientos de productos que nunca se han surtido
                estado = "AGOTADO" if smin > 0 else "AGOTADO SIN VENTAS"
            else:
                estado = "POR AGOTARSE" if st <= smin else "OK"
        elif st <= 0:
            vendio = (vent or 0) > 0 if vent is not None else v["total"] > 0
            estado = "AGOTADO" if vendio else "AGOTADO SIN VENTAS"
        elif vent is None:                                   # no hay fechas de venta: solo stock minimo
            estado = "SIN VENTAS" if v["total"] == 0 else ("POR AGOTARSE" if st <= smin else "OK")
        elif vent == 0:
            estado = "SIN VENTAS"
        elif st <= smin or (alcance is not None and alcance <= aviso_dias):
            estado = "POR AGOTARSE"
        elif alcance is not None and alcance > 120:
            estado = "SOBRESTOCK"
        else:
            estado = "OK"

        sugerido = 0
        if estado in ("AGOTADO", "POR AGOTARSE"):
            sugerido = math.ceil(vd * cobertura - max(st, 0)) if vd > 0 else 0
            sugerido = max(sugerido, smin - max(int(st), 0), 1)

        # --- oportunidad de precio
        ids = set(vinc.get(cod, ()))
        for g in {precios[i][6] for i in ids if i in precios and precios[i][6] is not None}:
            ids |= grupos.get(g, set())
        for i in list(ids):
            ids |= auto.get(i, set())                       # mismo nombre en otros proveedores
        ofertas = sorted((precios[i] for i in ids if i in precios and precios[i][2] is not None), key=lambda r: r[2])
        mejor = ofertas[0] if ofertas else None
        dif = None
        if mejor and costo > 0:
            dif = (mejor[2] - costo) / costo * 100          # negativo = el proveedor ofrece mas barato que mi costo

        filas.append({
            "codigo": cod, "nombre": nom, "lab": lab or "", "stock": st, "minimo": smin, "costo": costo, "publico": pub,
            "vendido": vent, "vendido_total": v["total"], "ultima_venta": v["ultima"],
            "venta_diaria": vd, "alcance": alcance, "estado": estado, "sugerido": sugerido,
            "n_ofertas": len(ofertas), "mejor_costo": mejor[2] if mejor else None,
            "mejor_prov": mejor[7] if mejor else "", "mejor_precio_id": mejor[0] if mejor else None,
            "mejor_iva": mejor[4] if mejor else "", "mejor_vigencia": mejor[5] if mejor else "",
            "dif_pct": dif,
            "detenido": st * costo if estado == "SIN VENTAS" else 0.0,
        })
    return {"filas": filas, "fechas_ok": fechas_ok, "dias_base": dias_base, "hay_ventas": hay_ventas}


# ------------------------------------------------------------------ vincular inventario <-> catalogo
def candidatos_catalogo(conn, codigo, limite=10):
    """Productos del catalogo que parecen ser este producto del inventario (mejor primero)."""
    p = conn.execute("SELECT nombre, laboratorio FROM productos WHERE codigo=?", (codigo,)).fetchone()
    if not p:
        return []
    nombre, lab = p
    out = []
    for pid, cod, nom, pres, costo, pub, prov in conn.execute(
            "SELECT p.id, p.codigo, p.nombre, p.presentacion, p.costo, p.publico, pr.nombre "
            "FROM precios_proveedor p JOIN proveedores pr ON pr.id = p.proveedor_id WHERE p.activo=1"):
        score = _parecido(nombre, nom + " " + (pres or ""))
        if _mismo_lab(lab, prov):
            score += 0.15
        if cod and str(cod).strip() == str(codigo).strip() and score >= 0.4:
            score += 0.25                              # mismo codigo AYUDA, pero solo si el nombre tambien se parece
        score = min(1.0, score)
        if score >= 0.30:
            out.append((score, pid, nom, pres or "", costo, pub, prov))
    out.sort(reverse=True)
    return out[:limite]


def vincular(conn, codigo, precio_ids):
    for pid in precio_ids:
        conn.execute("INSERT OR IGNORE INTO vinculo_inventario (codigo_producto, precio_id) VALUES (?,?)", (str(codigo), pid))
    conn.commit()


def desvincular(conn, codigo):
    conn.execute("DELETE FROM vinculo_inventario WHERE codigo_producto=?", (str(codigo),))
    conn.commit()


def auto_vincular(conn, umbral=0.88):
    """
    Liga solo lo SEGURO: nombre casi identico (el codigo igual suma pero no basta) dentro del proveedor cuyo nombre
    coincide con el 'laboratorio' del producto. Devuelve cuantos productos quedaron ligados.
    """
    ya = {r[0] for r in conn.execute("SELECT DISTINCT codigo_producto FROM vinculo_inventario")}
    catalogo = {}
    for pid, cod, nom, pres, prov in conn.execute(
            "SELECT p.id, p.codigo, p.nombre, p.presentacion, pr.nombre FROM precios_proveedor p "
            "JOIN proveedores pr ON pr.id = p.proveedor_id WHERE p.activo=1"):
        catalogo.setdefault(prov, []).append((pid, cod, nom + " " + (pres or "")))
    nuevos = 0
    for cod, nom, lab in conn.execute("SELECT codigo, nombre, laboratorio FROM productos WHERE codigo NOT LIKE 'SERV_%'").fetchall():
        if str(cod) in ya:
            continue
        puntajes = []
        for prov, items in catalogo.items():
            if not _mismo_lab(lab, prov):
                continue
            for pid, ccod, cnom in items:
                s_ = _parecido(nom, cnom)
                if ccod and str(ccod).strip() == str(cod).strip() and s_ >= 0.4:
                    s_ = min(1.0, s_ + 0.25)           # un codigo igual por casualidad NO basta: el nombre debe parecerse
                puntajes.append((s_, pid))
        puntajes.sort(reverse=True)
        if not puntajes or puntajes[0][0] < umbral:
            continue
        if len(puntajes) > 1 and puntajes[1][0] >= puntajes[0][0] - 0.03 and puntajes[0][0] < 1.0:
            continue                                  # dudoso (dos candidatos igual de buenos): que lo decida una persona
        vincular(conn, cod, [puntajes[0][1]])
        nuevos += 1
    return nuevos


# ------------------------------------------------------------------ texto del pedido
def texto_pedido(filas):
    """
    Texto listo para mandar por WhatsApp, agrupado por proveedor (el mas barato si hay oferta;
    si no, el laboratorio del producto).
    """
    grupos = {}
    for f in filas:
        if f["sugerido"] <= 0:
            continue
        prov = f["mejor_prov"] or f["lab"] or "SIN PROVEEDOR"
        grupos.setdefault(prov, []).append(f)
    if not grupos:
        return ""
    hoy = datetime.now().strftime("%d/%m/%Y")
    bloques = []
    for prov in sorted(grupos):
        lineas = [f"PEDIDO {prov} — {hoy}"]
        total = 0.0
        for f in sorted(grupos[prov], key=lambda x: x["nombre"].lower()):
            costo = f["mejor_costo"] if f["mejor_costo"] is not None else f["costo"]
            lineas.append(f"• {f['sugerido']} x {f['nombre']}")
            total += (costo or 0) * f["sugerido"]
        if total > 0:
            lineas.append(f"(estimado ${total:,.2f})")
        bloques.append("\n".join(lineas))
    return "\n\n".join(bloques)