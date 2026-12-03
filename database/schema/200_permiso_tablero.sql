-- 200: el tablero por rol (RF-08) llega a los puestos que ya existen. El administrador lo ve sin asignar nada.
-- Se suma el permiso sin quitar ni repetir ninguno, asi que volver a aplicarlo no cambia nada.
SET search_path TO datil, public;

UPDATE puestos SET permisos = permisos || ARRAY(
    SELECT p FROM unnest(ARRAY['tablero']) AS p WHERE NOT p = ANY(permisos))
WHERE nombre IN ('Inversionista', 'Consultor');
