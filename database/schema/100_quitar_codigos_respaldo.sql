-- 100: Se eliminan los codigos de respaldo (creados en 090). El segundo paso es solo el codigo de la app o del correo.
-- Si alguien pierde su segundo factor, un administrador reinicia su verificacion desde la pestana Seguridad.
SET search_path TO datil, public;

DROP TABLE IF EXISTS codigos_respaldo;
