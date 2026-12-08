-- 1. Creamos el portal al Nodo 2 (Santa Cruz)
CREATE EXTENSION postgres_fdw;
CREATE SERVER nodo2_sc FOREIGN DATA WRAPPER postgres_fdw
  OPTIONS (host 'nodo2_sc', port '5432', dbname 'bd_santacruz');

CREATE USER MAPPING FOR postgres SERVER nodo2_sc
  OPTIONS (user 'postgres', password 'postgres');

-- 2. Creamos la tabla virtual que apunta a Santa Cruz
CREATE FOREIGN TABLE ventas_sc (
  id_venta BIGINT, fecha_hora TIMESTAMP, departamento_id CHAR(2),
  id_cliente BIGINT, id_empleado INT, total_bs NUMERIC(12,2)
) SERVER nodo2_sc OPTIONS (table_name 'ventas');

-- 3. Creamos la VISTA NACIONAL (Uniendo todos los nodos)
CREATE VIEW ventas_nacionales AS
SELECT * FROM ventas WHERE departamento_id = 'LP'
UNION ALL SELECT * FROM ventas_sc -- Santa Cruz
UNION ALL SELECT * FROM ventas_cb -- Cochabamba
UNION ALL SELECT * FROM ventas_tj_ch -- Tarija/Chuquisaca
UNION ALL SELECT * FROM ventas_or_po -- Oruro/Potosí
UNION ALL SELECT * FROM ventas_be_pa; -- Beni/Pando