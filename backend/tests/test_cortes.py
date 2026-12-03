"""Corte de valoracion (utils/cortes.armar_corte): convierte la cartera valuada en la cabecera y el detalle que se guardan."""
import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import cortes  # noqa: E402

D = Decimal


def vista(**cambios):
    base = {
        "holdings": [
            {"symbol": "AAPL", "type": "accion", "quantity": 10, "currency": "USD", "price": 200.0, "value": 35000.0},
            {"symbol": "CETES28", "type": "bono", "quantity": 5, "value": 49.5, "value_basis": "devengado"},
        ],
        "cash": 15000.5,
        "invested_total": 35049.5,
        "portfolio_total": 50050.0,
        "fx_rates": {"USD": 17.5},
        "incomplete": False,
    }
    base.update(cambios)
    return base


class ArmarCorteTest(unittest.TestCase):
    def test_la_cabecera_suma_efectivo_e_invertido(self):
        corte = cortes.armar_corte(vista(), date(2026, 12, 3))
        self.assertEqual(corte["fecha_corte"], date(2026, 12, 3))
        self.assertEqual(corte["efectivo_mxn"], D("15000.50"))
        self.assertEqual(corte["invertido_mxn"], D("35049.50"))
        self.assertEqual(corte["patrimonio_mxn"], D("50050.00"))
        self.assertEqual(corte["calidad"], "completa")

    def test_una_accion_guarda_precio_moneda_tipo_de_cambio_y_fuente(self):
        accion = cortes.armar_corte(vista(), date(2026, 12, 3))["posiciones"][0]
        self.assertEqual(
            (accion["simbolo"], accion["tipo"], accion["cantidad"], accion["precio"], accion["moneda"], accion["tipo_cambio"]),
            ("AAPL", "accion", D("10"), D("200.0"), "USD", D("17.5")))
        self.assertEqual((accion["valor_mxn"], accion["fuente_precio"], accion["base_valuacion"]), (D("35000.00"), "yahoo", "mercado"))

    def test_un_bono_guarda_su_base_de_valuacion_y_su_precio_en_pesos_por_titulo(self):
        bono = cortes.armar_corte(vista(), date(2026, 12, 3))["posiciones"][1]
        self.assertEqual((bono["tipo"], bono["moneda"], bono["tipo_cambio"], bono["fuente_precio"]), ("bono", "MXN", D("1"), "banxico"))
        self.assertEqual((bono["base_valuacion"], bono["precio"], bono["valor_mxn"]), ("devengado", D("9.9"), D("49.50")))

    def test_una_accion_sin_precio_deja_el_corte_parcial_y_no_inventa_valor(self):
        sin_precio = {"symbol": "XOM", "type": "accion", "quantity": 3, "currency": "USD", "price": None, "value": None}
        corte = cortes.armar_corte(vista(holdings=[sin_precio], invested_total=0.0, portfolio_total=15000.5, incomplete=True),
                                   date(2026, 12, 3))
        self.assertEqual(corte["calidad"], "parcial")
        self.assertEqual(corte["posiciones"], [])
        self.assertIn("XOM", corte["nota"])

    def test_una_cartera_vacia_solo_tiene_efectivo(self):
        corte = cortes.armar_corte(vista(holdings=[], invested_total=0.0, portfolio_total=15000.5), date(2026, 12, 3))
        self.assertEqual((corte["invertido_mxn"], corte["patrimonio_mxn"], corte["posiciones"]), (D("0.00"), D("15000.50"), []))

    def test_el_patrimonio_es_la_suma_aunque_el_redondeo_de_origen_difiera(self):
        corte = cortes.armar_corte(vista(portfolio_total=50050.01), date(2026, 12, 3))
        self.assertEqual(corte["patrimonio_mxn"], corte["efectivo_mxn"] + corte["invertido_mxn"])


class MarcarConciliacionTest(unittest.TestCase):
    def corte(self, nota=None):
        return {**cortes.armar_corte(vista(), date(2026, 12, 3)), "nota": nota, "calidad": "completa"}

    def test_conciliado_o_sin_conciliar_no_cambia_el_corte(self):
        for estado in ("conciliada", "sin_conciliar"):
            c = self.corte()
            self.assertEqual(cortes.marcar_conciliacion(c, {"estado": estado, "criticas": 0}), c)

    def test_con_diferencias_el_corte_queda_parcial_y_lo_dice(self):
        r = cortes.marcar_conciliacion(self.corte(), {"estado": "con_diferencias", "criticas": 2})
        self.assertEqual((r["calidad"], r["nota"]), ("parcial", "Con 2 diferencia(s) de conciliación sin resolver"))

    def test_conserva_la_nota_que_ya_traia(self):
        r = cortes.marcar_conciliacion(self.corte("Sin precio de mercado, fuera del corte: KO"), {"estado": "con_diferencias", "criticas": 1})
        self.assertTrue(r["nota"].startswith("Sin precio de mercado, fuera del corte: KO. Con 1"))


if __name__ == "__main__":
    unittest.main()
