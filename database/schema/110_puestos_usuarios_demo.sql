-- 110: los usuarios demo (usuario, consultor) quedaron sin puesto ni permisos y la plataforma les salia vacia.
-- Solo toca cuentas que no tienen ningun permiso asignado; no pisa lo que un administrador ya haya repartido.
SET search_path TO datil, public;

UPDATE usuarios
   SET puesto_id = (SELECT id FROM puestos WHERE nombre = 'Inversionista')
 WHERE usuario = 'usuario' AND rol = 'usuario' AND puesto_id IS NULL AND cardinality(permisos) = 0;

UPDATE usuarios
   SET puesto_id = (SELECT id FROM puestos WHERE nombre = 'Consultor')
 WHERE usuario = 'consultor' AND rol = 'consultor' AND puesto_id IS NULL AND cardinality(permisos) = 0;
