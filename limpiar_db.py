import sqlite3

def limpiar_base_datos_para_produccion():
    try:
        # Conexión a tu base de datos local de HachiVet
        conn = sqlite3.connect("veterinaria.db")
        cursor = conn.cursor()

        # Tablas de prueba que vamos a vaciar (la tabla 'configuracion' no se toca)
        tablas_a_vaciar = [
            "ventas", 
            "detalle_venta", 
            "movimientos_caja", 
            "movimientos_inventario", 
            "notas_clientes", 
            "lotes", 
            "productos"
        ]

        for tabla in tablas_a_vaciar:
            # Borrar registros
            cursor.execute(f"DELETE FROM {tabla};")
            # Reiniciar los folios/IDs a 1
            cursor.execute(f"DELETE FROM sqlite_sequence WHERE name='{tabla}';")
            print(f"✅ Tabla '{tabla}' limpiada y reseteada.")

        conn.commit()
        conn.close()
        print("\n🎉 ¡Limpieza exitosa! Tu base de datos está en ceros y lista para el negocio.")

    except Exception as e:
        print(f"Error al limpiar: {e}")

# Ejecutar la limpieza
limpiar_base_datos_para_produccion()