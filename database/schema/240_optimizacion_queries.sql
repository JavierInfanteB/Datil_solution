-- 240: Optimizacion de consultas del tablero y auditoria.
SET search_path TO datil, public;

-- 1. Recuperacion de la conciliacion mas reciente.
CREATE INDEX IF NOT EXISTS ix_conciliaciones_fecha
ON conciliaciones (ejecutada_en DESC, id DESC);

-- 2. Recuperacion del ultimo corte de valoracion por cliente.
CREATE INDEX IF NOT EXISTS ix_cortes_usuario_fecha_id
ON cortes_valoracion (usuario_id, fecha_corte DESC, id DESC);

-- Sustitucion del indice anterior para evitar redundancia.
DROP INDEX IF EXISTS datil.ix_cortes_usuario_fecha;

-- 3. Filtrado por fecha en la bitacora de accesos.
CREATE INDEX IF NOT EXISTS ix_intentos_fecha
ON intentos_login (fecha_hora DESC);
