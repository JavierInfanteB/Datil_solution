-- 180: los modulos nuevos (perfil de riesgo, rendimiento y monitoreo) llegan a los puestos que ya existen.
-- El administrador ve todos los modulos sin que se le asigne nada; operaciones es solo suyo. A los puestos se les suman
-- los permisos sin quitar ni repetir ninguno, asi que volver a aplicarlo no cambia nada.
SET search_path TO datil, public;

UPDATE puestos SET permisos = permisos || ARRAY(
    SELECT p FROM unnest(ARRAY['perfil','rendimiento','monitoreo']) AS p WHERE NOT p = ANY(permisos))
WHERE nombre = 'Inversionista';

UPDATE puestos SET permisos = permisos || ARRAY(
    SELECT p FROM unnest(ARRAY['monitoreo']) AS p WHERE NOT p = ANY(permisos))
WHERE nombre = 'Consultor';
