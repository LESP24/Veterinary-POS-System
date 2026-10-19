import csv
import os
import shutil
import sqlite3
from datetime import datetime

ARCHIVO = "BASE.xls"        # Catálogo exportado de Abarrotes PDV (texto separado por tabulaciones)
DB = "veterinaria.db"       # Base de datos del sistema


def numero(texto):
    """Convierte '$1,200.00' -> 1200.0 (vacío o inválido -> 0.0)."""
    t = str(texto).replace("$", "").replace(",", "").strip()
    try:
        return float(t)
    except ValueError:
        return 0.0


def importar():
    if not os.path.exists(ARCHIVO):
        print(f"No encuentro '{ARCHIVO}'. Ponlo en la misma carpeta que este script.")
        return
    if not os.path.exists(DB):
        print(f"No encuentro '{DB}'. Ejecuta este script dentro de la carpeta del sistema.")
        return

    # Si el archivo es un Excel real (binario), csv no lo puede leer
    with open(ARCHIVO, "rb") as f:
        if f.read(4) == b"\xd0\xcf\x11\xe0":
            print("BASE.xls es un Excel binario. Ábrelo en Excel y guárdalo como")
            print("'Texto (delimitado por tabulaciones) (*.txt)', luego cambia ARCHIVO en este script.")
            return

    # Copia de seguridad antes de tocar la base
    respaldo = f"veterinaria_antes_de_importar_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    shutil.copy(DB, respaldo)
    print(f"Respaldo creado: {respaldo}")

    conn = sqlite3.connect(DB)
    cursor = conn.cursor()
    agregados = 0

    try:
        with open(ARCHIVO, mode="r", encoding="cp1252", errors="replace", newline="") as archivo:
            lector = csv.reader(archivo, delimiter="\t", quoting=csv.QUOTE_NONE)
            next(lector)  # encabezados

            for fila in lector:
                if len(fila) < 6:
                    continue
                fila = fila + [""] * (8 - len(fila))

                codigo = fila[0].strip()
                if not codigo:
                    continue
                nombre = fila[1].strip() or "Sin descripción"
                costo = numero(fila[2])
                publico = numero(fila[3])
                mayoreo = numero(fila[4])
                cantidad = numero(fila[5])
                minimo = int(numero(fila[6]))
                depto = fila[7].strip()
                laboratorio = "" if depto.startswith("- Sin Departamento") else depto

                # Sin precio de mayoreo, se usa el público (evita ventas a $0 con "Colega")
                if mayoreo <= 0:
                    mayoreo = publico

                # Se borra y se vuelve a insertar: correrlo dos veces no duplica el stock
                cursor.execute("DELETE FROM lotes WHERE codigo_producto=?", (codigo,))
                cursor.execute("DELETE FROM productos WHERE codigo=?", (codigo,))
                cursor.execute(
                    "INSERT INTO productos VALUES (?,?,?,?,?,?,?,?)",
                    (codigo, nombre, "General", laboratorio, costo, publico, mayoreo, minimo),
                )
                cursor.execute(
                    "INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) VALUES (?,?,?)",
                    (codigo, cantidad, "2030-01-01"),
                )
                agregados += 1

        conn.commit()
        print(f"\nMIGRACIÓN COMPLETADA: {agregados} productos con su inventario cargados.")

    except Exception as e:
        conn.rollback()
        print(f"Error en la migración (no se cambió nada): {e}")
    finally:
        conn.close()


importar()