-- 170: las tablas de evidencia tambien se protegen contra TRUNCATE (RF-11).
-- Los triggers por fila de solo insercion no se disparan con TRUNCATE y la cuenta de la aplicacion no tiene ese permiso, pero
-- el propietario si podia vaciar la bitacora de un golpe. Este trigger de sentencia lo impide; para vaciar una tabla (por
-- ejemplo en pruebas) hay que hacerlo de forma deliberada con session_replication_role = replica, que queda fuera de la aplicacion.
SET search_path TO datil, public;

CREATE OR REPLACE FUNCTION fn_registro_no_truncar() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'La tabla % es de solo inserción (TRUNCATE no permitido)', TG_TABLE_NAME
        USING ERRCODE = 'insufficient_privilege';
END $$;

DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'auditoria_general', 'transacciones', 'movimientos_efectivo',
        'cortes_valoracion', 'cortes_valoracion_posiciones', 'perfiles_riesgo', 'excepciones_idoneidad',
        'cargas', 'posiciones_externas', 'conciliaciones', 'conciliacion_excepciones', 'alertas_monitoreo_eventos']
    LOOP
        EXECUTE format('CREATE TRIGGER trg_%s_no_truncar BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION fn_registro_no_truncar()', t, t);
    END LOOP;
END $$;
