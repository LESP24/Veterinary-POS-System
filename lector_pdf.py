"""
lector_pdf.py
Lee listas de precios de proveedores (PDF con texto) y las convierte en filas
uniformes:  codigo | nombre | presentacion | categoria | costo | publico | iva

Requiere:  pip install pdfplumber
No usa OCR: sirve para PDFs "de texto" (los que se pueden seleccionar/copiar).

Cada proveedor tiene un PERFIL que dice en que orden vienen las columnas de
precio. Si llega un proveedor nuevo, se usa el perfil "generico" y se corrige
en la vista previa; si ese formato se repite, se agrega un perfil abajo.
"""
import re
import os
from datetime import datetime

try:
    import pdfplumber
except ImportError:  # el sistema avisa con un mensaje claro
    pdfplumber = None

# ---------------------------------------------------------------- perfiles
# orden: a que corresponde cada columna de precio, de izquierda a derecha.
#   "costo"   = lo que paga la clinica
#   "publico" = precio de venta al publico (o precio de lista si no hay otro)
#   None      = columna que se ignora
# Si el renglon trae menos precios que columnas, se usa "orden_corto".
PERFILES = {
    "biochem": {
        "nombre": "Biochem",
        "orden": ("publico", "costo"),          # PRECIO PUBLICO | PRECIO MEDICO
        "codigo": True,
        "continuaciones": True,
    },
    "hills": {
        "nombre": "Hill's",
        "orden": ("costo", "publico"),          # PRECIO CLINICA | PUBLICO SUGERIDO
        "codigo": True,
        "hills": True,
        "continuaciones": False,                # los encabezados empiezan en minuscula (a/d, c/d...)
    },
    "esteripharma": {
        "nombre": "Esteripharma",
        "orden": ("publico", None, "costo"),    # LISTA | C/IVA | MVZ
        "orden_corto": ("publico", "costo"),    # LISTA | MVZ (productos sin IVA)
        "codigo": False,
        "continuaciones": True,
        # MVZ = 80% del precio C/IVA, asi que ya es el precio final a pagar
        "iva_fijo": "Incl.",
    },
    "catalysis": {
        "nombre": "Catalysis",
        "orden": ("costo", "publico"),          # CLINICA | PUBLICO (ambos con IVA)
        "codigo": False,
        "continuaciones": True,
    },
    "ruiland": {
        "nombre": "Ruiland",
        "orden": ("costo", "publico"),
        "codigo": False,
        "continuaciones": True,
    },
    "zauna": {
        "nombre": "Zauna",
        "orden": ("costo",),                    # PRECIO DE LISTA (unico)
        "codigo": True,
        "continuaciones": True,
    },
    "animal_industry": {
        "nombre": "Animal Industry",
        "orden": ("costo",),
        "codigo": False,
        "cantidad_inicial": True,               # columna CANTIDAD ("1") antes del nombre
        "continuaciones": True,
        "sin_categoria": True,
    },
    "arena": {
        "nombre": "Arena Kern Kat / Inmodulem",
        "orden": ("costo", "publico"),          # PRECIO MEDICO | PRECIO PUBLICO
        "codigo": False,
        "continuaciones": False,
        "arena": True,
    },
    "generico": {
        "nombre": "Generico (revisar bien)",
        "orden": None,                          # se adivina: menor = costo, mayor = publico
        "codigo": True,
        "continuaciones": True,
    },
}

# palabras que identifican al proveedor dentro del texto de la 1a pagina
_DETECTORES = [
    ("BIOCHEM", "biochem"),
    ("HILL'S", "hills"),
    ("HILL’S", "hills"),
    ("ESTERI", "esteripharma"),
    ("CATALYSIS", "catalysis"),
    ("RUILAND", "ruiland"),
    ("ZAUNA", "zauna"),
    ("ANIMAL INDUSTRY", "animal_industry"),
    ("KERN KAT", "arena"),
    ("INMODULEM", "arena"),
]

# ---------------------------------------------------------------- utilidades
# "$ 1,234.50"  |  "$ 6 7.32" (Hill's mete espacios)  |  "$ -" (sin precio)
_RE_PRECIO = re.compile(r"\$\s*(\d[\d,\s]*\.\d{1,2}|-)")
_RE_PRECIO_SIN_SIGNO = re.compile(r"(?<![\w.])(\d[\d,]*\.\d{2})\s*$")

_BASURA = re.compile(
    r"^(TEL|OFICINA|VENTAS|PRODUCTO\b|CLAVE\b|SKU\b|CODIGO\b|C[OÓ]DIGO\b|PRESENTACI|LISTA\b|"
    r"PRECIOS?\b|PRECIO\b|CANTIDAD|SUJETOS?|\*|Esta lista|este documento|LB KG|VIGENCIA|"
    r"CAMBIO SIN|UNITARIO|CLINICA|Biochem Systems|Hill's Prescription Diet / Canino|"
    r"Precios vigentes|DESCRIPCI|\d{1,3}[A-Z ]*PONIENTE|TUXTLA|5A PONIENTE)",
    re.IGNORECASE,
)

_MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}


def normalizar(txt):
    """minusculas, sin acentos ni signos: para comparar nombres."""
    txt = (txt or "").lower()
    for a, b in zip("áéíóúüñ", "aeiouun"):
        txt = txt.replace(a, b)
    txt = re.sub(r"[®™*]", "", txt)
    txt = re.sub(r"[^a-z0-9%.+/ ]", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _a_numero(tok):
    tok = tok.replace(",", "").replace(" ", "")
    if tok == "-":
        return None
    try:
        return float(tok)
    except ValueError:
        return None


def _detectar_perfil(texto):
    up = (texto or "").upper()
    for palabra, perfil in _DETECTORES:
        if palabra in up:
            return perfil
    return "generico"


def _detectar_vigencia(texto):
    """Devuelve 'AAAA-MM-DD' si encuentra una fecha de vigencia, o ''."""
    for linea in (texto or "").split("\n")[:15]:
        low = linea.lower()
        if not any(k in low for k in ("vigen", "a partir", "apartir")):
            continue
        m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d\d)", linea)
        if m:
            d, mes, a = map(int, m.groups())
            try:
                return datetime(a, mes, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
        m = re.search(r"(\d{1,2})\s*(?:de|-)?\s*([A-Za-záéíóú]+)\s*(?:de|-)?\s*(20\d\d)", linea, re.I)
        if m and m.group(2).lower() in _MESES:
            try:
                return datetime(int(m.group(3)), _MESES[m.group(2).lower()], int(m.group(1))).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return ""


def _asignar_precios(precios, perfil):
    """precios: lista de floats/None en el orden del PDF -> (costo, publico)."""
    orden = perfil.get("orden")
    if orden is None:                                   # perfil generico
        vals = [p for p in precios if p is not None]
        if not vals:
            return None, None
        if len(vals) == 1:
            return vals[0], None
        return min(vals), max(vals)
    if len(precios) != len(orden) and perfil.get("orden_corto") and len(precios) == len(perfil["orden_corto"]):
        orden = perfil["orden_corto"]
    costo = publico = None
    if len(precios) == 1 and "costo" in orden:         # un solo precio: es el costo
        return precios[0], None
    for rol, valor in zip(orden, precios):
        if rol == "costo":
            costo = valor
        elif rol == "publico":
            publico = valor
    return costo, publico


def _firma(txt):
    return sorted(re.sub(r"[\s$]", "", txt))


def _mapa_flujo(pag):
    """codigo -> nombre leido en el orden interno del PDF (no se revuelve en celdas de 2 renglones)."""
    mapa, prev = {}, None
    for l in (pag.extract_text(use_text_flow=True) or "").split("\n"):
        l = l.strip()
        m = re.match(r"^([A-Za-z]{0,3}\d[\w-]*)\s+(.+)$", l)
        if m:
            mapa[m.group(1)] = re.sub(r"(\s+(\$|[\d,]+\.\d{2}|-))+\s*$", "", m.group(2)).strip()
            prev = m.group(1)
        elif prev and l and l[0].islower():
            mapa[prev] += " " + l
        else:
            prev = None
    return mapa


# ---------------------------------------------------------------- lector
def leer_pdf(ruta, perfil_id=None):
    """
    Devuelve:
      {"perfil": id, "vigencia": "AAAA-MM-DD" o "", "filas": [...], "avisos": [...]}
    fila = dict(codigo, nombre, presentacion, categoria, costo, publico, iva)
    """
    if pdfplumber is None:
        raise RuntimeError("Falta instalar pdfplumber.\n\nAbre una terminal y escribe:\n    pip install pdfplumber")

    paginas, flujos = [], []
    with pdfplumber.open(ruta) as pdf:
        for pag in pdf.pages:
            paginas.append(pag.extract_text() or "")
            try:
                flujos.append(_mapa_flujo(pag))
            except Exception:
                flujos.append({})
    if not any(p.strip() for p in paginas):
        raise RuntimeError("El PDF no tiene texto seleccionable (parece una imagen escaneada).\n"
                           "Pidele al proveedor el PDF original o el Excel.")

    primera = paginas[0]
    perfil_id = perfil_id if perfil_id in PERFILES else _detectar_perfil(primera + "\n" + os.path.basename(ruta))
    perfil = PERFILES[perfil_id]
    vigencia = _detectar_vigencia("\n".join(paginas[:2]))

    filas, avisos = [], []
    for texto, flujo in zip(paginas, flujos):
        iva_pagina = ""
        up = texto.upper()
        if perfil.get("iva_fijo"):
            iva_pagina = perfil["iva_fijo"]
        elif perfil_id == "hills":
            iva_pagina = "Incl." if "C/IVA" in up else "?"
        elif "IVA INCLUIDO" in up or "CON IVA" in up:
            iva_pagina = "Incl."
        else:
            iva_pagina = "?"
        nuevas = _leer_pagina(texto, perfil_id, perfil, iva_pagina, avisos)
        if perfil.get("codigo") and not perfil.get("hills"):
            for f in nuevas:
                limpio = flujo.get(f["codigo"])
                # solo se reemplaza si son las mismas letras en distinto orden (texto revuelto)
                if limpio and limpio != f["nombre"] and _firma(limpio) == _firma(f["nombre"]):
                    f["nombre"] = limpio
        filas.extend(nuevas)

    for f in filas:
        if f["costo"] is None and f["publico"] is None:
            avisos.append(f"Sin precio: {f['nombre']}")
    return {"perfil": perfil_id, "vigencia": vigencia, "filas": filas, "avisos": avisos}


def _leer_pagina(texto, perfil_id, perfil, iva, avisos):
    filas = []
    pendientes = []          # lineas sin precio que pueden ser parte del nombre del siguiente renglon
    categoria = ""
    linea_hills = ""
    ultima = None            # ultima fila creada (para continuaciones)
    ultima_cosida = False    # su nombre se armo con lineas anteriores

    for crudo in texto.split("\n"):
        linea = crudo.strip()
        if not linea:
            continue

        precios_tok = _RE_PRECIO.findall(linea)
        primer = _RE_PRECIO.search(linea)
        if not precios_tok:
            m = _RE_PRECIO_SIN_SIGNO.search(linea)     # Zauna: "Spray brillo 150.00"
            if m and perfil_id == "zauna":
                precios_tok = [m.group(1)]
                primer = m

        # ---------- linea SIN precio: encabezado, continuacion o basura
        if not precios_tok:
            if perfil_id == "hills":
                mh = re.match(r"HILL'?S\s+(PRESCRIPTION|SCIENCE)\s+DIET\s+(CANINO|FELINO)", linea, re.I)
                if mh:
                    linea_hills = ("PD " if mh.group(1).upper() == "PRESCRIPTION" else "SD ") + mh.group(2).capitalize()
                    continue
            if _BASURA.match(linea):
                continue
            es_cont = (
                ultima is not None and perfil.get("continuaciones")
                and (linea[0].islower() or linea[0].isdigit() or (ultima_cosida and linea.isupper()))
            )
            if es_cont:
                ultima["nombre"] = (ultima["nombre"] + " " + linea).strip()
                continue
            ultima, ultima_cosida = None, False
            if len(linea) <= 160:
                if not perfil.get("sin_categoria"):
                    categoria = linea
                pendientes = [linea]
            continue

        # ---------- linea CON precio
        nombre = linea[:primer.start()].strip() if primer else linea
        precios = [_a_numero(t) for t in precios_tok]

        if perfil.get("cantidad_inicial"):
            nombre = re.sub(r"^\d+\s*", "", nombre)

        cosida = False
        if not nombre or nombre in ("1",):
            if pendientes:
                nombre = pendientes[-1]
                cosida = True
            else:
                nombre = "(sin nombre)"

        codigo, presentacion = "", ""
        if perfil.get("hills"):
            m = re.match(r"^(\S+)\s+(.*?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+)$", nombre)
            if m:
                codigo, desc, lb, kg, uds = m.groups()
                nombre = f"Hill's {linea_hills} {desc}".replace("  ", " ").strip()
                presentacion = f"{lb} lb / {kg} kg" + (f" · caja x{uds}" if uds != "1" else "")
            else:
                avisos.append(f"Renglon Hill's no reconocido: {linea}")
        elif perfil.get("codigo"):
            m = re.match(r"^([A-Za-z]{0,3}\d[\w-]*)\s+(.+)$", nombre)
            if m:
                codigo, nombre = m.groups()
        if perfil.get("arena") and re.match(r"^(premium\s+)?\d+\s*kg$", nombre, re.I):
            nombre = "Arena Kern Kat " + nombre.title().replace("Kg", "kg")

        nombre = re.sub(r"\s*\*+\s*$", "", nombre).strip()
        costo, publico = _asignar_precios(precios, perfil)
        fila = {
            "codigo": codigo,
            "nombre": nombre,
            "presentacion": presentacion,
            "categoria": categoria if categoria != nombre else "",
            "costo": costo,
            "publico": publico,
            "iva": iva,
            "linea": linea_hills,
        }
        filas.append(fila)
        ultima, ultima_cosida = fila, cosida
        pendientes = []
    return filas