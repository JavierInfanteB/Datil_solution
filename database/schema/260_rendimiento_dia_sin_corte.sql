-- 260: metodologia de rendimiento v1.1.0 (RF-04, RF-12 y criterio 2).
--
-- Cambia como se valua un dia sin corte. En la v1.0.0 valia el ultimo corte (0 si no habia): un deposito hecho despues
-- del ultimo corte quedaba fuera del valor final y se reportaba como perdida (y el TWR lo contaba como caida). Desde la
-- v1.1.0 vale el ultimo corte mas los depositos y menos los retiros posteriores: se supone que el mercado no se movio
-- desde ese corte, pero el dinero que entro o salio si cuenta. El calculo esta en backend/utils/rendimiento.py.
-- Como cambia el resultado, se abre una version nueva: lo calculado antes sigue diciendo con cual version se hizo.
SET search_path TO datil, public;

UPDATE metodologias SET vigente_hasta = current_date WHERE clave = 'rendimiento' AND vigente_hasta IS NULL;

INSERT INTO metodologias (clave, version, descripcion, parametros, vigente_desde) VALUES
('rendimiento', 'v1.1.0',
 'Rendimiento: TWR geometrico por subperiodos (el flujo externo ocurre al cierre de su dia) y MWR como TIR anualizada Act/365. '
 'Un dia sin corte vale el ultimo corte mas los depositos y menos los retiros posteriores (sin cambio de mercado). '
 'Solo se anualiza desde 365 dias.',
 '{"twr": "geometrico por subperiodos", "mwr": "TIR Act/365", "flujos_externos": ["deposito", "retiro"], '
 '"dia_sin_corte": "ultimo corte + flujos externos posteriores", "anualiza_desde_dias": 365}',
 current_date);
