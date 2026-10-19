"""
catalogo.py
Logica de base de datos para el catalogo de precios de proveedores.
No usa Tkinter, asi que se puede probar aparte.

Tablas:
  precios_proveedor  -> un renglon por producto de cada proveedor (precio ACTUAL)
  historial_precios  -> cada vez que un producto cambia de precio se guarda la version

Novedad (importar varios PDFs a la vez):
  - cada renglon recuerda de que FORMATO ("perfil") y de que ARCHIVO viene
  - la vigencia puede ser distinta por archivo
  - "descontinuar" solo toca los productos de los formatos/archivos que se estan importando
"""
import re
import difflib
from datetime import datetime

from lector_pdf import normalizar


# ------------------------------------------------------------------ tablas
def crear_tablas(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS precios_proveedor (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            proveedor_id INTEGER NOT NULL,
            clave TEXT NOT NULL,
            codigo TEXT,
            nombre TEXT NOT NULL,
            presentacion TEXT,
            categoria TEXT,
            costo REAL,
            publico REAL,
            costo_anterior REAL,
            publico_anterior REAL,
            iva TEXT DEFAULT '?',
            vigencia TEXT,
            pdf_origen TEXT,
            actualizado TEXT,
            activo INTEGER DEFAULT 1,
            grupo_id INTEGER,
            busqueda TEXT,
            perfil TEXT,
            UNIQUE(proveedor_id, clave)
        )
    """)
    # bases de datos creadas antes de esta version: agregar la columna sin perder datos
    try:
        conn.execute("ALTER TABLE precios_proveedor ADD COLUMN perfil TEXT")
    except Exception:
        pass
    try:
        conn.execute("ALTER TABLE precios_proveedor ADD COLUMN sin_auto INTEGER DEFAULT 0")
    except Exception:
        pass
    # las claves ahora llevan el formato al final ("965|biochem"); los productos que ya lo tenian guardado se ajustan solos
    conn.execute("UPDATE precios_proveedor SET clave = clave || '|' || perfil "
                 "WHERE perfil IS NOT NULL AND perfil <> '' AND clave NOT LIKE '%|%'")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS historial_precios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            precio_id INTEGER NOT NULL,
            fecha TEXT,
            vigencia TEXT,
            costo REAL,
            publico REAL,
            pdf_origen TEXT
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_precios_prov ON precios_proveedor(proveedor_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_hist_precio ON historial_precios(precio_id)")
    conn.commit()


# ------------------------------------------------------------------ importar
def _clave(f):
    """
    Identificador estable de un producto dentro de un proveedor: codigo (o nombre) + formato/marca.
    El formato evita que el codigo "965" de Biochem se confunda con un "965" de otra lista del mismo proveedor.
    """
    base = (f.get("codigo") or "").strip() or normalizar(f.get("nombre", ""))
    if f.get("linea"):
        base += "@" + f["linea"]
    if f.get("perfil"):
        base += "|" + f["perfil"]
    return base


clave_fila = _clave   # nombre publico (lo usa la ventana de importacion para detectar repetidos entre PDFs)


def _igual(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) < 0.005


def analizar_importacion(conn, proveedor_id, filas):
    """
    Compara las filas del PDF contra lo que ya hay del proveedor.
    Devuelve una lista nueva (no modifica 'filas') con estos campos extra:
      clave, estado, costo_ant, publico_ant, id_existente, aprox
    estado: NUEVO | SUBIO | BAJO | IGUAL | SIN PRECIO
    """
    cur = conn.cursor()
    cur.execute("SELECT id, clave, codigo, costo, publico FROM precios_proveedor WHERE proveedor_id=?", (proveedor_id,))
    existentes = {r[1]: r for r in cur.fetchall()}
    usadas = set()
    vistas = {}
    resultado = []

    for f in filas:
        d = dict(f)
        clave = _clave(d)
        vistas[clave] = vistas.get(clave, 0) + 1
        if vistas[clave] > 1:                       # mismo codigo dos veces en el mismo PDF
            clave = f"{clave}#{vistas[clave]}"
        ex = existentes.get(clave)
        aprox = False
        if ex is None and not (d.get("codigo") or "").strip():
            libres = [k for k, r in existentes.items() if k not in usadas and not (r[2] or "").strip()]
            cerca = difflib.get_close_matches(clave, libres, n=1, cutoff=0.92)
            if cerca:
                ex, clave, aprox = existentes[cerca[0]], cerca[0], True
        if ex is not None:
            usadas.add(clave)

        d["clave"], d["aprox"] = clave, aprox
        d["id_existente"] = ex[0] if ex else None
        d["costo_ant"] = ex[3] if ex else None
        d["publico_ant"] = ex[4] if ex else None
        if d.get("costo") is None and d.get("publico") is None:
            d["estado"] = "SIN PRECIO"
        elif ex is None:
            d["estado"] = "NUEVO"
        elif _igual(d.get("costo"), ex[3]) and _igual(d.get("publico"), ex[4]):
            d["estado"] = "IGUAL"
        else:
            nuevo, viejo = (d.get("costo"), ex[3]) if not _igual(d.get("costo"), ex[3]) else (d.get("publico"), ex[4])
            d["estado"] = "SUBIO" if (nuevo or 0) > (viejo or 0) else "BAJO"
        resultado.append(d)
    return resultado


def _sql_ambito(perfiles, archivos):
    """Condicion SQL: productos que pertenecen a esos formatos (perfiles) o vienen de esos archivos."""
    perfiles = [p for p in perfiles if p]
    archivos = [a for a in archivos if a]
    conds, params = [], []
    if perfiles:
        conds.append(f"perfil IN ({','.join('?' * len(perfiles))})")
        params += perfiles
    if archivos:
        conds.append(f"pdf_origen IN ({','.join('?' * len(archivos))})")
        params += archivos
    if not conds:
        return "0", []
    return "(" + " OR ".join(conds) + ")", params


def vigencia_actual(conn, proveedor_id, perfil=None, archivos=None):
    """
    Vigencia mas reciente ya cargada. Si se indica 'perfil' / 'archivos', solo se mira
    esa marca (asi un PDF de Arena no se compara contra la fecha de uno de Hill's).
    """
    sql = "SELECT MAX(vigencia) FROM precios_proveedor WHERE proveedor_id=? AND vigencia<>''"
    params = [proveedor_id]
    if perfil or archivos:
        amb, p = _sql_ambito([perfil] if perfil else [], list(archivos or []))
        sql += f" AND {amb}"
        params += p
    cur = conn.cursor()
    cur.execute(sql, params)
    r = cur.fetchone()
    return r[0] if r and r[0] else ""


def _ausentes(conn, proveedor_id, filas, ids_vistos):
    perfiles = sorted({f.get("perfil") for f in filas if f.get("perfil")})
    archivos = sorted({f.get("archivo") for f in filas if f.get("archivo")})
    amb, p = _sql_ambito(perfiles, archivos)
    cur = conn.cursor()
    cur.execute(f"SELECT id FROM precios_proveedor WHERE proveedor_id=? AND activo=1 AND {amb}", [proveedor_id] + p)
    vistos = set(ids_vistos)
    return [r[0] for r in cur.fetchall() if r[0] not in vistos]


def contar_ausentes(conn, proveedor_id, filas):
    """Cuantos productos ACTIVOS de esos mismos formatos/archivos ya no aparecen en 'filas'."""
    ids = {f["id_existente"] for f in filas if f.get("id_existente")}
    return len(_ausentes(conn, proveedor_id, filas, ids))


def aplicar_importacion(conn, proveedor_id, filas, pdf_origen, vigencia, descontinuar=False, iva_forzado=None):
    """
    Guarda las filas (ya analizadas con analizar_importacion y revisadas por el usuario).
    Cada fila puede traer su propio 'vigencia_fila', 'archivo' y 'perfil' (importacion de varios PDFs);
    si no los trae se usan 'vigencia' y 'pdf_origen'.
    Devuelve dict con conteos.
    """
    cur = conn.cursor()
    ahora = datetime.now().isoformat(timespec="seconds")
    cuenta = {"nuevos": 0, "cambiaron": 0, "iguales": 0, "descontinuados": 0}
    ids_vistos = []

    for f in filas:
        iva = iva_forzado or f.get("iva") or "?"
        vig = f["vigencia_fila"] if "vigencia_fila" in f else vigencia
        origen = f.get("archivo") or pdf_origen
        perfil = f.get("perfil")
        busqueda = normalizar(" ".join([f.get("codigo") or "", f["nombre"], f.get("presentacion") or "", f.get("categoria") or ""]))
        if f.get("id_existente"):
            pid = f["id_existente"]
            cambio = f["estado"] in ("SUBIO", "BAJO")
            if cambio:
                cur.execute("""UPDATE precios_proveedor SET nombre=?, presentacion=?, categoria=?, codigo=?,
                               costo_anterior=costo, publico_anterior=publico, costo=?, publico=?, iva=?,
                               vigencia=?, pdf_origen=?, actualizado=?, activo=1, busqueda=?, perfil=? WHERE id=?""",
                            (f["nombre"], f.get("presentacion"), f.get("categoria"), f.get("codigo"),
                             f.get("costo"), f.get("publico"), iva, vig, origen, ahora, busqueda, perfil, pid))
                cur.execute("INSERT INTO historial_precios (precio_id, fecha, vigencia, costo, publico, pdf_origen) VALUES (?,?,?,?,?,?)",
                            (pid, ahora, vig, f.get("costo"), f.get("publico"), origen))
                cuenta["cambiaron"] += 1
            else:
                cur.execute("""UPDATE precios_proveedor SET nombre=?, presentacion=?, categoria=?, codigo=?, iva=?,
                               vigencia=?, pdf_origen=?, actualizado=?, activo=1, busqueda=?, perfil=? WHERE id=?""",
                            (f["nombre"], f.get("presentacion"), f.get("categoria"), f.get("codigo"), iva,
                             vig, origen, ahora, busqueda, perfil, pid))
                cuenta["iguales"] += 1
        else:
            cur.execute("""INSERT INTO precios_proveedor (proveedor_id, clave, codigo, nombre, presentacion, categoria,
                           costo, publico, iva, vigencia, pdf_origen, actualizado, activo, busqueda, perfil)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                        (proveedor_id, f["clave"], f.get("codigo"), f["nombre"], f.get("presentacion"), f.get("categoria"),
                         f.get("costo"), f.get("publico"), iva, vig, origen, ahora, busqueda, perfil))
            pid = cur.lastrowid
            cur.execute("INSERT INTO historial_precios (precio_id, fecha, vigencia, costo, publico, pdf_origen) VALUES (?,?,?,?,?,?)",
                        (pid, ahora, vig, f.get("costo"), f.get("publico"), origen))
            cuenta["nuevos"] += 1
        ids_vistos.append(pid)

    if descontinuar and ids_vistos:
        # solo los de los MISMOS formatos/archivos que se importaron: cargar el PDF de Arena
        # no debe descontinuar los productos de Hill's
        fuera = _ausentes(conn, proveedor_id, filas, ids_vistos)
        for i in range(0, len(fuera), 500):
            trozo = fuera[i:i + 500]
            cur.execute(f"UPDATE precios_proveedor SET activo=0 WHERE id IN ({','.join('?' * len(trozo))})", trozo)
        cuenta["descontinuados"] = len(fuera)
    conn.commit()
    return cuenta


# ------------------------------------------------------------------ consultas
COLS = ("id, proveedor_id, codigo, nombre, presentacion, categoria, costo, publico, "
        "costo_anterior, publico_anterior, iva, vigencia, actualizado, grupo_id")


def catalogo_proveedor(conn, proveedor_id, texto="", solo_cambios=False):
    tokens = normalizar(texto).split()
    sql = f"SELECT {COLS} FROM precios_proveedor WHERE proveedor_id=? AND activo=1"
    params = [proveedor_id]
    for t in tokens:
        sql += " AND busqueda LIKE ?"
        params.append(f"%{t}%")
    if solo_cambios:
        sql += " AND costo_anterior IS NOT NULL AND costo IS NOT costo_anterior"
    sql += " ORDER BY id"
    cur = conn.cursor()
    cur.execute(sql, params)
    return cur.fetchall()


def buscar_todos(conn, texto, limite=400):
    """Busca en todos los proveedores. Devuelve filas + nombre del proveedor al final."""
    tokens = normalizar(texto).split()
    if not tokens:
        return []
    sql = ("SELECT " + ", ".join("p." + c.strip() for c in COLS.split(",")) +
           ", pr.nombre FROM precios_proveedor p JOIN proveedores pr ON pr.id = p.proveedor_id WHERE p.activo=1")
    params = []
    for t in tokens:
        sql += " AND p.busqueda LIKE ?"
        params.append(f"%{t}%")
    sql += " LIMIT ?"
    params.append(limite)
    cur = conn.cursor()
    cur.execute(sql, params)
    filas = cur.fetchall()

    # si un resultado ya esta vinculado como "mismo producto", traer tambien a sus equivalentes
    # de otros proveedores aunque no contengan el texto buscado
    grupos = sorted({f[13] for f in filas if f[13] is not None})
    if grupos:
        ya = {f[0] for f in filas}
        marcas = ",".join("?" * len(grupos))
        cur.execute("SELECT " + ", ".join("p." + c.strip() for c in COLS.split(",")) +
                    ", pr.nombre FROM precios_proveedor p JOIN proveedores pr ON pr.id = p.proveedor_id "
                    f"WHERE p.activo=1 AND p.grupo_id IN ({marcas})", grupos)
        filas += [f for f in cur.fetchall() if f[0] not in ya]
    return filas


# ------------------------------------------------------------------ comparación automática por nombre igual
_SINONIMOS = {"lts": "l", "lt": "l", "litro": "l", "litros": "l", "gr": "g", "grs": "g", "gramos": "g", "kgs": "kg",
              "tabs": "tab", "tableta": "tab", "tabletas": "tab", "caps": "cap", "capsula": "cap", "capsulas": "cap",
              "pza": "pz", "pzas": "pz", "pieza": "pz", "piezas": "pz", "sobres": "sobre"}
_RUIDO = {"de", "del", "a", "al", "y", "e", "con", "para", "el", "la", "los", "las", "en", "base", "por"}


def clave_nombre(nombre, presentacion=""):
    """
    Nombre «limpio» para saber si dos productos son el MISMO aunque cada proveedor lo escriba distinto:
    ignora mayúsculas, acentos, signos, el orden de las palabras y unidades escritas de otra forma
    («100ml» = «100 ML», «1,5 kg» = «1.5 kg», «8.0 kg» = «8 kg», «Lts» = «L»).
    Las cantidades SÍ cuentan: «20 ml» y «100 ml» dan claves distintas.
    """
    t = f"{nombre or ''} {presentacion or ''}".replace("'", "").replace("’", "")      # Hill's = Hills
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)                     # 1,5 -> 1.5
    t = normalizar(t)
    t = re.sub(r"(\d)([a-z%])", r"\1 \2", t)                  # 100ml -> 100 ml
    t = re.sub(r"([a-z%])(\d)", r"\1 \2", t)
    t = re.sub(r"(?<![\d.])(\d+)\.0+(?!\d)", r"\1", t)         # 8.0 -> 8
    toks = []
    for x in re.split(r"[ /+]+", t):
        x = _SINONIMOS.get(x.strip("."), x.strip("."))
        if x and x not in _RUIDO:
            toks.append(x)
    return " ".join(sorted(set(toks)))


def grupos_auto(conn, texto="", solo_comparables=False):
    """
    Agrupa el catálogo activo en grupos de productos IGUALES:
      - los que la persona marcó a mano como «mismo producto» (tipo "manual"), y
      - los que tienen el MISMO nombre en proveedores distintos (tipo "auto"), salvo los que la persona separó a mano.
    Los demás van solos (tipo "solo").
    Devuelve [(tipo, [filas])]; cada fila tiene el mismo formato que buscar_todos (15 campos, el último es el proveedor)
    y cada grupo viene con el más barato primero.
    Con 'texto' solo regresa los grupos donde algún producto contiene esas palabras.
    solo_comparables=True omite los grupos de un solo proveedor.
    """
    sql = ("SELECT " + ", ".join("p." + c.strip() for c in COLS.split(",")) +
           ", pr.nombre, COALESCE(p.sin_auto, 0), COALESCE(p.busqueda, '') "
           "FROM precios_proveedor p JOIN proveedores pr ON pr.id = p.proveedor_id WHERE p.activo=1")
    filas = conn.execute(sql).fetchall()
    padre = {f[0]: f[0] for f in filas}

    def raiz(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def unir_ids(a, b):
        ra, rb = raiz(a), raiz(b)
        if ra != rb:
            padre[rb] = ra

    por_grupo, por_clave = {}, {}
    for f in filas:
        if f[13] is not None:
            por_grupo.setdefault(f[13], []).append(f[0])
        if not f[15]:
            k = clave_nombre(f[3], f[4])
            if k:
                por_clave.setdefault(k, []).append(f)
    for ids in por_grupo.values():
        for i in ids[1:]:
            unir_ids(ids[0], i)
    for lst in por_clave.values():
        if len({r[1] for r in lst}) >= 2:                       # el mismo nombre en 2 o más proveedores distintos
            for r in lst[1:]:
                unir_ids(lst[0][0], r[0])

    grupos = {}
    for f in filas:
        grupos.setdefault(raiz(f[0]), []).append(f)

    tokens = normalizar(texto).split()
    salida = []
    for miembros in grupos.values():
        provs = {m[1] for m in miembros}
        manual = any(m[13] is not None for m in miembros)
        tipo = "manual" if manual and len(miembros) > 1 else ("auto" if len(provs) >= 2 else "solo")
        if solo_comparables and len(provs) < 2:
            continue
        if tokens and not any(all(t in m[16] for t in tokens) for m in miembros):
            continue
        miembros.sort(key=lambda r: (r[6] is None, r[6] or 0))
        salida.append((tipo, [m[:15] for m in miembros]))
    return salida


def historial(conn, precio_id):
    cur = conn.cursor()
    cur.execute("SELECT fecha, vigencia, costo, publico, pdf_origen FROM historial_precios WHERE precio_id=? ORDER BY id DESC",
                (precio_id,))
    return cur.fetchall()


# ------------------------------------------------------------------ mismo producto entre proveedores
def unir(conn, ids):
    """Marca varios renglones como el MISMO producto (para compararlos juntos)."""
    ids = list(ids)
    if len(ids) < 2:
        return None
    cur = conn.cursor()
    marcas = ",".join("?" * len(ids))
    cur.execute(f"SELECT DISTINCT grupo_id FROM precios_proveedor WHERE id IN ({marcas}) AND grupo_id IS NOT NULL", ids)
    grupos = [r[0] for r in cur.fetchall()]
    if grupos:
        destino = min(grupos)
    else:
        cur.execute("SELECT COALESCE(MAX(grupo_id), 0) + 1 FROM precios_proveedor")
        destino = cur.fetchone()[0]
    cur.execute(f"UPDATE precios_proveedor SET grupo_id=?, sin_auto=0 WHERE id IN ({marcas})", [destino] + ids)
    if len(grupos) > 1:                              # si se unieron dos grupos, se fusionan
        m2 = ",".join("?" * len(grupos))
        cur.execute(f"UPDATE precios_proveedor SET grupo_id=? WHERE grupo_id IN ({m2})", [destino] + grupos)
    conn.commit()
    return destino


def separar(conn, ids):
    ids = list(ids)
    if not ids:
        return
    marcas = ",".join("?" * len(ids))
    # sin_auto=1: la persona dijo que NO es el mismo producto, así que no se vuelve a agrupar solo por el nombre
    conn.execute(f"UPDATE precios_proveedor SET grupo_id=NULL, sin_auto=1 WHERE id IN ({marcas})", ids)
    conn.commit()


_STOP = {"de", "a", "base", "y", "ml", "mg", "g", "gr", "kg", "l", "lt", "tab", "tabs", "tabletas", "solucion",
         "suspension", "pets", "pet", "con", "para", "el", "la", "por", "al", "en", "polvo", "pasta", "sol"}


def _tokens(txt):
    return {t for t in normalizar(txt).split() if t not in _STOP and not t.replace(".", "").isdigit() and len(t) > 2}


def similares(conn, precio_id, limite=10):
    """Productos de OTROS proveedores que parecen ser el mismo (por nombre / principio activo)."""
    cur = conn.cursor()
    cur.execute("SELECT proveedor_id, nombre FROM precios_proveedor WHERE id=?", (precio_id,))
    base = cur.fetchone()
    if not base:
        return []
    prov, nombre = base
    n0, t0 = normalizar(nombre), _tokens(nombre)
    cur.execute("SELECT p.id, p.nombre, p.costo, p.publico, pr.nombre FROM precios_proveedor p "
                "JOIN proveedores pr ON pr.id=p.proveedor_id WHERE p.activo=1 AND p.proveedor_id<>?", (prov,))
    puntuados = []
    for pid, nom, costo, publico, pnom in cur.fetchall():
        t1 = _tokens(nom)
        jac = len(t0 & t1) / len(t0 | t1) if (t0 | t1) else 0
        rat = difflib.SequenceMatcher(None, n0, normalizar(nom)).ratio()
        score = 0.6 * jac + 0.4 * rat
        if score >= 0.30:
            puntuados.append((score, pid, nom, costo, publico, pnom))
    puntuados.sort(reverse=True)
    return puntuados[:limite]