-- 270: metodologia de valoracion v1.0.1 (RF-03, RF-12 y criterio 2).
--
-- Correccion en el precio de mercado de los bonos con cupon fijo (Bono M y Udibono). En la v1.0.0 cada pago se descontaba
-- con el plazo de su propio periodo elevado a j; con periodos iguales es la formula de Banxico, pero si el vencimiento se
-- recorria por un dia inhabil el principal quedaba descontado veinte veces con ese plazo y un Bono M a 10 anios salia
-- +0.2 % caro. Desde la v1.0.1 se descuenta periodo por periodo (backend/utils/bond_math.py, _dirty_per_unit): con
-- periodos iguales da lo mismo que antes y que Banxico; con un pago recorrido, el precio cambia solo lo de esos dias.
-- Los cortes ya guardados no cambian: cada uno dice con que version se calculo.
SET search_path TO datil, public;

UPDATE metodologias SET vigente_hasta = current_date WHERE clave = 'valoracion' AND vigente_hasta IS NULL;

INSERT INTO metodologias (clave, version, descripcion, parametros, vigente_desde) VALUES
('valoracion', 'v1.0.1',
 'Valoracion a mercado en pesos: acciones a su ultimo precio por el tipo de cambio del dia; bonos y CETES a mercado con la '
 'curva de Banxico y, si no responde, devengados. Los bonos con cupon se descuentan periodo por periodo con los dias reales.',
 '{"moneda_base": "MXN", "acciones": "precio de mercado x tipo de cambio del dia", "bonos": "mercado con curva Banxico; devengado si no hay curva", '
 '"bonos_con_cupon": "descuento periodo por periodo con dias reales", "antiguedad_maxima_precio_dias": 7}',
 current_date);
