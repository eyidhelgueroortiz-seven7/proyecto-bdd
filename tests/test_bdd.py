import os
import psycopg2
import pytest
from dotenv import load_dotenv

load_dotenv()

DB_CFG = dict(
    host="localhost",
    dbname=os.getenv("PG_DB", "bdd_logistica"),
    user=os.getenv("PG_USER", "postgres"),
    password=os.getenv("PG_PASSWORD", "tu_clave_aqui"),
)
PUERTOS = [5441, 5442, 5443, 5444, 5445, 5446]

def test_total_50000_ventas():
    """Comprueba que la suma nacional de ventas en los 6 nodos sea exactamente 50.000."""
    total = 0
    for p in PUERTOS:
        conn = psycopg2.connect(port=p, **DB_CFG)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM ventas;")
            total += cur.fetchone()[0]
        conn.close()
    assert total == 50000, f"Se esperaban 50000 ventas, pero hay {total}"

def test_detalle_venta_consistente():
    """Comprueba que todas las ventas tengan al menos un detalle asociado."""
    for p in PUERTOS:
        conn = psycopg2.connect(port=p, **DB_CFG)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM ventas;")
            v = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM detalle_venta;")
            d = cur.fetchone()[0]
        conn.close()
        assert d >= v, f"Nodo puerto {p} tiene menos detalles ({d}) que ventas ({v})"

def test_fragmentacion_horizontal_rechaza_depto_ajeno():
    """Comprueba que el Nodo 2 (Santa Cruz) rechace insertar una venta de La Paz ('LP')."""
    conn = psycopg2.connect(port=5442, **DB_CFG)
    with conn.cursor() as cur:
        cur.execute("SELECT id_cliente FROM clientes_datos_generales LIMIT 1;")
        id_cli = cur.fetchone()[0]
        with pytest.raises(psycopg2.errors.CheckViolation):
            cur.execute(
                "INSERT INTO ventas (departamento_id, id_cliente, id_empleado, total_bs) "
                "VALUES ('LP', %s, 1, 250.00);",
                (id_cli,)
            )
    conn.rollback()
    conn.close()

def test_fragmentacion_vertical_clientes_financiero():
    """Comprueba que clientes_financiero tenga registros en La Paz y esté vacía en los demás."""
    conn_lp = psycopg2.connect(port=5441, **DB_CFG)
    with conn_lp.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM clientes_financiero;")
        count_lp = cur.fetchone()[0]
    conn_lp.close()
    assert count_lp > 0, "Nodo 1 (La Paz) debe tener datos financieros"

    for p in [5442, 5443, 5444, 5445, 5446]:
        conn = psycopg2.connect(port=p, **DB_CFG)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM clientes_financiero;")
            count_otro = cur.fetchone()[0]
        conn.close()
        assert count_otro == 0, f"Nodo puerto {p} no debería tener datos financieros"

def test_consulta_remota_fdw_desde_lapaz():
    """Comprueba que La Paz puede leer las 14.000 ventas de Santa Cruz vía FDW."""
    conn = psycopg2.connect(port=5441, **DB_CFG)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM remoto_n2.ventas;")
        ventas_sc = cur.fetchone()[0]
    conn.close()
    assert ventas_sc == 14000
