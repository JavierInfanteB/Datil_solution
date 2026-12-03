"""Llamadas externas con reintento y registro (utils/reintentos) y salud de integraciones (utils/integraciones)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import integraciones, reintentos  # noqa: E402


class ErrorHttp(Exception):
    def __init__(self, estado):
        super().__init__(f"HTTP {estado}")
        self.response = type("R", (), {"status_code": estado})()


class Llamada:
    """Falla con los errores que se le den y luego responde 'ok'."""
    def __init__(self, *errores):
        self.errores, self.veces = list(errores), 0

    def __call__(self):
        self.veces += 1
        if self.errores:
            raise self.errores.pop(0)
        return "ok"


class ReintentosTest(unittest.TestCase):
    def setUp(self):
        self.eventos, self.esperas, self.reloj = [], [], iter(range(0, 1000, 1))
        reintentos.registrador = self.eventos.append
        self.addCleanup(setattr, reintentos, "registrador", None)

    def correr(self, llamada, **kw):
        return reintentos.ejecutar("banxico", "op", llamada, dormir=self.esperas.append, reloj=lambda: next(self.reloj) / 1000, **kw)

    def test_la_llamada_buena_se_registra_con_un_intento_y_sin_error(self):
        self.assertEqual(self.correr(Llamada()), "ok")
        self.assertEqual(self.eventos, [{"fuente": "banxico", "operacion": "op", "exito": True, "intentos": 1, "latencia_ms": 1, "error": None}])
        self.assertEqual(self.esperas, [])

    def test_un_5xx_o_un_429_se_reintenta_y_se_registra_un_solo_evento_con_dos_intentos(self):
        for estado in (500, 503, 429):
            self.eventos.clear()
            llamada = Llamada(ErrorHttp(estado))
            self.assertEqual(self.correr(llamada), "ok")
            self.assertEqual((llamada.veces, len(self.eventos), self.eventos[0]["intentos"], self.eventos[0]["exito"]), (2, 1, 2, True), estado)

    def test_una_falla_de_red_se_reintenta(self):
        llamada = Llamada(ConnectionError("sin red"))
        self.assertEqual(self.correr(llamada), "ok")
        self.assertEqual(llamada.veces, 2)

    def test_un_4xx_o_un_dato_mal_formado_no_se_reintenta_y_se_registra_como_falla(self):
        for error in (ErrorHttp(404), ErrorHttp(401), ValueError("sin datos"), KeyError("bmx")):
            self.eventos.clear()
            llamada = Llamada(error)
            with self.assertRaises(type(error)):
                self.correr(llamada)
            self.assertEqual((llamada.veces, self.eventos[0]["exito"], self.eventos[0]["intentos"]), (1, False, 1), error)
            self.assertTrue(self.eventos[0]["error"])

    def test_si_sigue_fallando_levanta_el_ultimo_error_y_registra_los_intentos_hechos(self):
        llamada = Llamada(ErrorHttp(503), ErrorHttp(502), ErrorHttp(500))
        with self.assertRaises(ErrorHttp):
            self.correr(llamada)
        self.assertEqual((llamada.veces, self.eventos[0]["intentos"], self.eventos[0]["exito"]), (2, 2, False))
        self.assertIn("HTTP 502", self.eventos[0]["error"])

    def test_la_espera_crece_al_doble_en_cada_reintento(self):
        with self.assertRaises(ErrorHttp):
            self.correr(Llamada(*[ErrorHttp(503)] * 4), intentos=4, espera=0.5)
        self.assertEqual(self.esperas, [0.5, 1.0, 2.0])

    def test_si_el_registrador_falla_la_llamada_sigue_funcionando(self):
        def roto(evento):
            raise RuntimeError("base caida")
        reintentos.registrador = roto
        self.assertEqual(self.correr(Llamada()), "ok")
        with self.assertRaises(ValueError):
            self.correr(Llamada(ValueError("x")))

    def test_sin_registrador_no_pasa_nada(self):
        reintentos.registrador = None
        self.assertEqual(self.correr(Llamada()), "ok")

    def test_el_error_registrado_no_pasa_de_300_caracteres(self):
        with self.assertRaises(ValueError):
            self.correr(Llamada(ValueError("x" * 1000)))
        self.assertEqual(len(self.eventos[0]["error"]), 300)


PARAMETROS = {"ventana_horas": 24, "tasa_fallas_degradada_pct": 10, "tasa_fallas_caida_pct": 50}


def resumen(llamadas, fallidas, fuente="yahoo"):
    return {"fuente": fuente, "llamadas": llamadas, "fallidas": fallidas, "con_reintento": 0, "latencia_prom_ms": 120, "ultima_exitosa": None}


class SaludTest(unittest.TestCase):
    def test_estados_segun_la_tasa_de_fallas(self):
        casos = [(0, 0, "sin_datos"), (100, 0, "operativa"), (100, 9, "operativa"), (100, 10, "degradada"), (100, 49, "degradada"), (100, 50, "caida"), (4, 4, "caida")]
        for llamadas, fallidas, esperado in casos:
            self.assertEqual(integraciones.clasificar(resumen(llamadas, fallidas), PARAMETROS), esperado, (llamadas, fallidas))

    def test_siempre_aparecen_las_fuentes_conocidas_aunque_no_tengan_llamadas(self):
        filas = integraciones.estado_fuentes([resumen(10, 0, "yahoo")], PARAMETROS)
        self.assertEqual([(f["fuente"], f["estado"]) for f in filas], [("banxico", "sin_datos"), ("yahoo", "operativa")])
        self.assertEqual((filas[0]["llamadas"], filas[0]["tasa_fallas_pct"]), (0, None))

    def test_una_fuente_nueva_con_datos_tambien_se_muestra(self):
        filas = integraciones.estado_fuentes([resumen(10, 6, "telegram")], PARAMETROS)
        self.assertEqual([(f["fuente"], f["estado"], f["tasa_fallas_pct"]) for f in filas], [("banxico", "sin_datos", None), ("telegram", "caida", 60.0), ("yahoo", "sin_datos", None)])


if __name__ == "__main__":
    unittest.main()
