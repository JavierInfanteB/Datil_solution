-- 120: recuperacion del segundo paso por correo. Quien pierde su app autenticadora recibe un codigo de un solo uso en
-- su correo registrado ('recuperacion'), y quien registra o cambia ese correo lo comprueba con otro codigo ('vincular').
SET search_path TO datil, public;

ALTER TABLE desafios_2fa DROP CONSTRAINT IF EXISTS desafios_2fa_proposito_check;
ALTER TABLE desafios_2fa ALTER COLUMN proposito TYPE VARCHAR(20);
ALTER TABLE desafios_2fa ADD CONSTRAINT desafios_2fa_proposito_check
    CHECK (proposito IN ('login','activacion','accion','recuperacion','vincular'));
