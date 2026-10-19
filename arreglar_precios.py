import sqlite3
import csv

def arreglar_precios(archivo_excel):
    conn = sqlite3.connect("veterinaria.db")
    cursor = conn.cursor()
    
    actualizados = 0
    
    try:
        with open(archivo_excel, mode='r', encoding='latin1') as archivo:
            lector = csv.reader(archivo, delimiter='\t')
            next(lector) # Saltamos los encabezados
            
            for fila in lector:
                if len(fila) < 6: continue
                
                codigo = fila[0].strip()
                
                # Extraemos el costo y precio, limpiando los símbolos de dólar y comas
                costo_str = fila[2].replace('$', '').replace(',', '').strip()
                precio_str = fila[3].replace('$', '').replace(',', '').strip()
                
                costo = float(costo_str) if costo_str else 0.0
                precio = float(precio_str) if precio_str else 0.0
                
                # Actualizamos únicamente los precios respetando tu inventario
                cursor.execute("""
                    UPDATE productos 
                    SET costo_referencia = ?, precio_publico = ? 
                    WHERE codigo = ?""", (costo, precio, codigo))
                
                actualizados += 1
                
        conn.commit()
        print(f"✅ ¡Éxito! Precios corregidos para {actualizados} productos.")
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        conn.close()

# Ejecutar el parche
arreglar_precios("BASE.xls")