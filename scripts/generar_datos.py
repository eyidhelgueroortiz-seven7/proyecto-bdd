import os
import random
from datetime import datetime, timedelta
import psycopg2
from psycopg2.extras import execute_values
from faker import Faker
from dotenv import load_dotenv

load_dotenv()
fake = Faker('es_ES')

DB_USER = os.getenv("PG_USER", "postgres")
DB_PASS = os.getenv("PG_PASSWORD", "tu_clave_aqui")
DB_NAME = os.getenv("PG_DB", "bdd_logistica")

NODOS = [
    {"id": 1, "nombre": "La Paz", "puerto": 5441, "deptos": ["LP"], "ventas": 12000},
    {"id": 2, "nombre": "Santa Cruz", "puerto": 5442, "deptos": ["SC"], "ventas": 14000},
    {"id": 3, "nombre": "Cochabamba", "puerto": 5443, "deptos": ["CB"], "ventas": 10000},
    {"id": 4, "nombre": "Tarija/Chuquisaca", "puerto": 5444, "deptos": ["TJ", "CH"], "ventas": 6000},
    {"id": 5, "nombre": "Oruro/Potosí", "puerto": 5445, "deptos": ["OR", "PO"], "ventas": 4000},
    {"id": 6, "nombre": "Beni/Pando", "puerto": 5446, "deptos": ["BE", "PA"], "ventas": 4000},
]

CATEGORIAS = ["Alimentos", "Bebidas", "Limpieza", "Electrodomésticos", "Construcción", "Ferretería"]

def generar_catalogo(n_productos=100):
    productos = []
    for i in range(1, n_productos + 1):
        codigo = f"777{i:010d}"
        nombre = f"{fake.word().capitalize()} {fake.word().capitalize()} {i}"
        desc = fake.sentence(nb_words=6)
        precio = round(random.uniform(15.0, 1500.0), 2)
        cat = random.choice(CATEGORIAS)
        productos.append((i, codigo, nombre, desc, precio, cat))
    return productos

def poblar_todo():
    productos = generar_catalogo(100)
    mapa_precios = {p[0]: p[4] for p in productos}
    fecha_base = datetime(2026, 1, 1)

    for nodo in NODOS:
        print(f"--- Poblando Nodo {nodo['id']} ({nodo['nombre']}) en puerto {nodo['puerto']} ---")
        conn = psycopg2.connect(
            host="localhost",
            port=nodo["puerto"],
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASS
        )
        cur = conn.cursor()

        # 1. Replicar catalogo de productos en cada nodo
        execute_values(
            cur,
            """INSERT INTO productos_catalogo (id_producto, codigo_barras, nombre, descripcion, precio_unitario, categoria)
               VALUES %s ON CONFLICT (id_producto) DO NOTHING;""",
            productos
        )

        # 2. Crear almacenes locales e inventario
        almacenes = [
            (f"Almacén Central {depto}", depto, fake.address()[:180])
            for depto in nodo["deptos"]
        ]
        almacenes_ids = execute_values(
            cur,
            "INSERT INTO almacenes (nombre_almacen, departamento_id, direccion) VALUES %s RETURNING id_almacen;",
            almacenes,
            fetch=True
        )
        inventario = []
        for (id_alm,) in almacenes_ids:
            for id_prod in mapa_precios.keys():
                inventario.append((id_alm, id_prod, random.randint(100, 2000), 20))
        execute_values(
            cur,
            """INSERT INTO inventario (id_almacen, id_producto, stock_actual, stock_minimo)
               VALUES %s ON CONFLICT DO NOTHING;""",
            inventario
        )

        # 3. Crear 250 clientes locales
        clientes = []
        for _ in range(250):
            depto = random.choice(nodo["deptos"])
            clientes.append((
                fake.numerify("#########"),
                fake.company()[:140],
                fake.phone_number()[:25],
                fake.address()[:180],
                depto
            ))
        clientes_creados = execute_values(
            cur,
            """INSERT INTO clientes_datos_generales (nit_ci, razon_social, telefono, direccion, departamento_id)
               VALUES %s RETURNING id_cliente, departamento_id;""",
            clientes,
            fetch=True
        )

        # Fragmento vertical clientes_financiero SOLO en Nodo 1 (La Paz)
        if nodo["id"] == 1:
            financiero = []
            for (id_cli, _) in clientes_creados:
                limite = round(random.uniform(5000.0, 100000.0), 2)
                saldo = round(random.uniform(0.0, limite * 0.6), 2)
                riesgo = random.choice(["A", "B", "C", "D"])
                estado = random.choice(["ACTIVO", "ACTIVO", "ACTIVO", "SUSPENDIDO"])
                financiero.append((id_cli, limite, saldo, riesgo, estado))
            execute_values(
                cur,
                """INSERT INTO clientes_financiero (id_cliente, limite_credito, saldo_pendiente, calificacion_riesgo, estado_credito)
                   VALUES %s ON CONFLICT DO NOTHING;""",
                financiero
            )

        # 4. Generar ventas y sus detalles
        ventas_lote = []
        detalles_temp = []
        for _ in range(nodo["ventas"]):
            id_cli, depto = random.choice(clientes_creados)
            fecha = fecha_base + timedelta(days=random.randint(0, 325), minutes=random.randint(0, 1439))
            id_emp = random.randint(1, 40)

            # Entre 1 y 3 productos por venta
            items = []
            total_venta = 0.0
            for id_prod in random.sample(list(mapa_precios.keys()), random.randint(1, 3)):
                cant = random.randint(1, 10)
                precio = mapa_precios[id_prod]
                sub = round(cant * precio, 2)
                total_venta = round(total_venta + sub, 2)
                items.append((id_prod, cant, precio, sub))

            ventas_lote.append((fecha, depto, id_cli, id_emp, total_venta))
            detalles_temp.append(items)

        ventas_ids = execute_values(
            cur,
            """INSERT INTO ventas (fecha_hora, departamento_id, id_cliente, id_empleado, total_bs)
               VALUES %s RETURNING id_venta;""",
            ventas_lote,
            fetch=True
        )

        detalles_lote = []
        for (id_v,), items in zip(ventas_ids, detalles_temp):
            for id_prod, cant, precio, sub in items:
                detalles_lote.append((id_v, id_prod, cant, precio, sub))

        execute_values(
            cur,
            """INSERT INTO detalle_venta (id_venta, id_producto, cantidad, precio_aplicado, subtotal)
               VALUES %s;""",
            detalles_lote
        )

        conn.commit()
        cur.close()
        conn.close()
        print(f"OK -> {nodo['ventas']} ventas y {len(detalles_lote)} detalles insertados.")

if __name__ == "__main__":
    poblar_todo()
    print("\n¡CARGA NACIONAL DE 50.000 VENTAS COMPLETADA!")
