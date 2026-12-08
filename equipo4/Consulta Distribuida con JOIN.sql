-- Consulta ejecutada desde el Nodo 1 (La Paz)
-- Une la tabla local de clientes con la tabla foránea de ventas de Tarija
SELECT 
    c.razon_social AS cliente,
    v.fecha_hora AS fecha_venta,
    v.total_bs AS monto
FROM 
    clientes_datos_generales c 
JOIN 
    ventas_tj_ch v ON c.id_cliente = v.id_cliente
WHERE 
    c.departamento_id = 'LP';