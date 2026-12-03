"""Catalogo de monedas (RF-12): validacion de altas y cambios, y reglas para dar de baja una moneda. Logica pura.

Desde backend/:  python -I tests/test_monedas.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import monedas  # noqa: E402

JUSTIFICACION = "Se opera con instrumentos denominados en esta moneda"
USD = {"codigo": "USD", "nombre": "Dólar estadounidense", "decimales": 2, "activa": True}


def cuerpo(**cambios):
    base = {"code": "usd", "name": "Dólar estadounidense", "decimals": 2, "active": True, "justification": JUSTIFICACION}
    base.update(cambios)
    return base


class Validar(unittest.TestCase):
    def test_un_alta_valida_se_normaliza(self):
        self.assertEqual(monedas.validar(cuerpo(), None), USD)

    def test_el_codigo_es_de_tres_letras(self):
        for malo in ("US", "USDX", "U5D", "", None, 3):
            with self.assertRaises(ValueError, msg=str(malo)):
                monedas.validar(cuerpo(code=malo), None)

    def test_nombre_decimales_y_activa_se_validan(self):
        for malo in ({"name": ""}, {"name": "x" * 61}, {"decimals": -1}, {"decimals": 7}, {"decimals": "2"}, {"decimals": True},
                     {"active": "si"}, {"active": None}):
            with self.assertRaises(ValueError, msg=str(malo)):
                monedas.validar(cuerpo(**malo), None)

    def test_todo_cambio_exige_justificacion(self):
        with self.assertRaises(ValueError):
            monedas.validar(cuerpo(justification="corto"), None)

    def test_un_cambio_que_no_cambia_nada_se_rechaza(self):
        with self.assertRaises(ValueError) as e:
            monedas.validar(cuerpo(), USD)
        self.assertIn("no cambia", str(e.exception))
        self.assertEqual(monedas.validar(cuerpo(decimals=4), USD)["decimales"], 4)


class Baja(unittest.TestCase):
    def test_la_moneda_base_nunca_se_da_de_baja(self):
        with self.assertRaises(ValueError) as e:
            monedas.validar(cuerpo(code="MXN", name="Peso mexicano", active=False), {"codigo": "MXN", "nombre": "Peso mexicano", "decimales": 2, "activa": True})
        self.assertIn("base", str(e.exception))

    def test_no_se_da_de_baja_una_moneda_en_uso(self):
        with self.assertRaises(ValueError) as e:
            monedas.validar(cuerpo(active=False), USD, en_uso=3)
        self.assertIn("3", str(e.exception))
        self.assertFalse(monedas.validar(cuerpo(active=False), USD, en_uso=0)["activa"])

    def test_el_uso_no_estorba_si_la_moneda_sigue_activa(self):
        self.assertEqual(monedas.validar(cuerpo(decimals=4), USD, en_uso=5)["decimales"], 4)


class Fronteras(unittest.TestCase):
    def test_el_nombre_acepta_de_1_a_60_caracteres(self):
        self.assertEqual(monedas.validar(cuerpo(name="x"), None)["nombre"], "x")
        self.assertEqual(len(monedas.validar(cuerpo(name="x" * 60), None)["nombre"]), 60)

    def test_los_decimales_aceptan_de_0_a_6(self):
        self.assertEqual(monedas.validar(cuerpo(decimals=0), None)["decimales"], 0)
        self.assertEqual(monedas.validar(cuerpo(decimals=6), None)["decimales"], 6)

    def test_la_baja_sin_indicar_uso_se_permite_y_la_de_la_base_no(self):
        self.assertFalse(monedas.validar(cuerpo(active=False), USD)["activa"])
        mxn = {"codigo": "MXN", "nombre": "Peso mexicano", "decimales": 2, "activa": True}
        with self.assertRaises(ValueError) as e:
            monedas.validar(cuerpo(code="MXN", name="Peso mexicano", active=False), mxn, en_uso=0)
        self.assertIn("base", str(e.exception))


if __name__ == "__main__":
    unittest.main()
