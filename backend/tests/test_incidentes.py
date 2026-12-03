"""Incidentes de integraciones (criterio 8): cuando una fuente se degrada o cae se abre un incidente y se avisa al administrador;
si empeora se escala; cuando vuelve a operar se cierra. Logica pura, sin base de datos.

Desde backend/:  python -I tests/test_incidentes.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import integraciones  # noqa: E402

ABIERTO_DEGRADADA = {"tipo": "apertura", "gravedad": "degradada"}
ABIERTO_CAIDA = {"tipo": "escalada", "gravedad": "caida"}
CERRADO = {"tipo": "cierre", "gravedad": None}
RESUMEN = {"fuente": "yahoo", "llamadas": 10, "fallidas": 6, "tasa_fallas_pct": 60.0}


class DecidirIncidente(unittest.TestCase):
    def test_abre_cuando_la_fuente_se_degrada_o_cae_y_no_hay_incidente_abierto(self):
        self.assertEqual(integraciones.decidir_incidente("degradada", None), ("apertura", "degradada"))
        self.assertEqual(integraciones.decidir_incidente("caida", None), ("apertura", "caida"))
        self.assertEqual(integraciones.decidir_incidente("caida", CERRADO), ("apertura", "caida"))

    def test_escala_solo_cuando_empeora(self):
        self.assertEqual(integraciones.decidir_incidente("caida", ABIERTO_DEGRADADA), ("escalada", "caida"))
        self.assertIsNone(integraciones.decidir_incidente("degradada", ABIERTO_CAIDA))   # mejora parcial: sigue abierto, sin nuevo aviso

    def test_cierra_cuando_la_fuente_vuelve_a_operar(self):
        self.assertEqual(integraciones.decidir_incidente("operativa", ABIERTO_DEGRADADA), ("cierre", None))
        self.assertEqual(integraciones.decidir_incidente("operativa", ABIERTO_CAIDA), ("cierre", None))

    def test_no_repite_avisos_ni_inventa_incidentes(self):
        self.assertIsNone(integraciones.decidir_incidente("caida", ABIERTO_CAIDA))
        self.assertIsNone(integraciones.decidir_incidente("degradada", ABIERTO_DEGRADADA))
        self.assertIsNone(integraciones.decidir_incidente("operativa", None))
        self.assertIsNone(integraciones.decidir_incidente("operativa", CERRADO))
        self.assertIsNone(integraciones.decidir_incidente("sin_datos", None))
        self.assertIsNone(integraciones.decidir_incidente("sin_datos", ABIERTO_CAIDA))   # sin llamadas en la ventana no prueba que se arreglo


class Mensaje(unittest.TestCase):
    def test_el_aviso_dice_que_fuente_que_paso_y_cuanto(self):
        texto = integraciones.mensaje_incidente("apertura", "caida", RESUMEN)
        self.assertIn("Yahoo Finance", texto)
        self.assertIn("caída", texto)
        self.assertIn("60.0%", texto)
        self.assertIn("6 de 10", texto)

    def test_cada_tipo_tiene_su_texto(self):
        textos = {t: integraciones.mensaje_incidente(t, g, RESUMEN) for t, g in (("apertura", "degradada"), ("escalada", "caida"), ("cierre", None))}
        self.assertEqual(len(set(textos.values())), 3)
        self.assertIn("degradada", textos["apertura"])
        self.assertIn("empeoró", textos["escalada"])
        self.assertIn("volvió a operar", textos["cierre"])


PARAMETROS = {"tasa_fallas_degradada_pct": 20, "tasa_fallas_caida_pct": 50}


class Clasificar(unittest.TestCase):
    def test_los_umbrales_son_inclusivos(self):
        r = lambda f: {"llamadas": 10, "fallidas": f}  # noqa: E731
        self.assertEqual(integraciones.clasificar(r(1), PARAMETROS), "operativa")
        self.assertEqual(integraciones.clasificar(r(2), PARAMETROS), "degradada")
        self.assertEqual(integraciones.clasificar(r(5), PARAMETROS), "caida")
        self.assertEqual(integraciones.clasificar({"llamadas": 0, "fallidas": 0}, PARAMETROS), "sin_datos")

    def test_la_tasa_es_porcentaje_con_dos_decimales(self):
        self.assertEqual(integraciones.tasa_fallas({"llamadas": 3, "fallidas": 1}), 33.33)
        self.assertEqual(integraciones.tasa_fallas({"llamadas": 4, "fallidas": 4}), 100.0)

    def test_una_fuente_sin_llamadas_aparece_con_ceros(self):
        filas = integraciones.estado_fuentes([], PARAMETROS)
        self.assertEqual([f["fuente"] for f in filas], ["banxico", "yahoo"])
        self.assertEqual((filas[0]["llamadas"], filas[0]["fallidas"], filas[0]["con_reintento"]), (0, 0, 0))
        self.assertEqual(filas[0]["estado"], "sin_datos")


if __name__ == "__main__":
    unittest.main()
