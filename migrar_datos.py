import sqlite3
import csv

def importar_catalogo_a_hachivet(archivo_exportado):
    """Lee el catálogo de Abarrotes PDV y lo inyecta en HachiVet."""
    conn = sqlite3.connect("veterinaria.db")
    cursor = conn.cursor()
    
    productos_agregados = 0
    
    try:
        # Leemos el archivo con formato de tabulaciones y codificación latin1
        with open(archivo_exportado, mode='r', encoding='latin1') as archivo:
            lector = csv.reader(archivo, delimiter='\t')
            next(lector) # Saltamos la fila de los encabezados
            
            for fila in lector:
                # Si la fila está incompleta, la saltamos
                if len(fila) < 6: continue
                
                codigo = fila[0].strip()
                nombre = fila[1].strip() if fila[1].strip() else "Sin descripción"
                
                # Limpiamos los signos de peso y comas para SQLite
                costo_str = fila[2].replace('$', '').replace(',', '').strip()
                precio_str = fila[3].replace('$', '').replace(',', '').strip()
                cantidad_str = fila[5].strip()
                
                costo = float(costo_str) if costo_str else 0.0
                precio = float(precio_str) if precio_str else 0.0
                cantidad = float(cantidad_str) if cantidad_str else 0.0
                
                # 1. Inyectamos usando los nombres CORRECTOS de tu base de datos
                cursor.execute("""
                    INSERT OR IGNORE INTO productos (codigo, nombre, costo_referencia, precio_publico) 
                    VALUES (?,?,?,?)""", (codigo, nombre, costo, precio))
                
                # 2. Inyectamos el stock físico
                cursor.execute("""
                    INSERT INTO lotes (codigo_producto, cantidad, fecha_caducidad) 
                    VALUES (?,?,?)""", (codigo, cantidad, "2030-01-01"))
                
                productos_agregados += 1
                
        conn.commit()
        print(f"\n✅ ¡MIGRACIÓN COMPLETADA EXITOSAMENTE!")
        print(f"📦 Se transfirieron {productos_agregados} productos con su inventario a HachiVet.")
        
    except Exception as e:
        print(f"Error en la migración: {e}")
    finally:
        conn.close()

# Ejecutamos la migración
importar_catalogo_a_hachivet("BASE.xls")