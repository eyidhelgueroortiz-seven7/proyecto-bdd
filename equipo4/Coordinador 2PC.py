import psycopg2

# Conexiones reales a los nodos Docker de Santa Cruz (5442) y Beni (5446)
SC = dict(host="localhost", port=5442, dbname="bdd_logistica", user="postgres", password="tu_clave_aqui")
BE = dict(host="localhost", port=5446, dbname="bdd_logistica", user="postgres", password="tu_clave_aqui")

def traspasar_inventario(id_producto, cantidad):
    conn_sc = psycopg2.connect(**SC)
    conn_be = psycopg2.connect(**BE)

    try:
        # FASE 1: PREPARAR
        # Santa Cruz resta el stock en su almacén local (id_almacen = 2)
        with conn_sc.cursor() as cur:
            cur.execute("BEGIN;")
            cur.execute("UPDATE inventario SET stock_actual = stock_actual - %s WHERE id_almacen = 2 AND id_producto = %s;", (cantidad, id_producto))
            cur.execute("PREPARE TRANSACTION 'tx_sc';")

        # Beni suma el stock en su almacén local (id_almacen = 5)
        with conn_be.cursor() as cur:
            cur.execute("BEGIN;")
            cur.execute("UPDATE inventario SET stock_actual = stock_actual + %s WHERE id_almacen = 5 AND id_producto = %s;", (cantidad, id_producto))
            cur.execute("PREPARE TRANSACTION 'tx_be';")

        # FASE 2: COMMIT (Si ambos nodos respondieron OK)
        with conn_sc.cursor() as cur:
            cur.execute("COMMIT PREPARED 'tx_sc';")
        with conn_be.cursor() as cur:
            cur.execute("COMMIT PREPARED 'tx_be';")
        print("¡Traspaso 2PC exitoso entre Santa Cruz y Beni!")

    except Exception as e:
        # SI HAY FALLO (ej. se cae Beni), HACEMOS ROLLBACK AUTOMÁTICO
        print(f"Error: {e}. Haciendo Rollback automático en Santa Cruz...")
        conn_sc.rollback()
        conn_be.rollback()
        with conn_sc.cursor() as cur:
            cur.execute("ROLLBACK PREPARED 'tx_sc';")
    finally:
        conn_sc.close()
        conn_be.close()

if __name__ == "__main__":
    traspasar_inventario(id_producto=1, cantidad=10)
