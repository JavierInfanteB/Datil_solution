"""Comparacion de dos periodos (utils/comparacion): rendimiento, movimientos, operaciones y cartera (RF-10)."""
import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import comparacion  # noqa: E402

D = Decimal


def rend(desde, hasta, vi, vf, aport=0, ret=0, ganancia=None, twr=None, mwr=None):
    return {"desde": date.fromisoformat(desde), "hasta": date.fromisoformat(hasta), "dias": 30, "valor_inicial": D(vi), "valor_final": D(vf),
            "aportaciones": D(aport), "retiros": D(ret), "ganancia": D(ganancia if ganancia is not None else vf - vi - aport + ret),
            "twr": twr, "twr_anualizado": None, "mwr": mwr, "subperiodos": []}


def pos(simbolo, cantidad, valor, tipo="accion"):
    return {"simbolo": simbolo, "tipo": tipo, "cantidad": D(cantidad), "valor_mxn": D(valor)}


def periodo(r, movimientos=None, operaciones=None, fecha_corte=None, posiciones=None):
    return {"rendimiento": r, "movimientos": movimientos or {}, "operaciones": operaciones or {},
            "cartera": {"fecha_corte": fecha_corte, "posiciones": posiciones or []}}


A = periodo(rend("2026-01-01", "2026-01-31", 100, 110, twr=0.10, mwr=0.12), {"deposito": {"n": 1, "monto": D(5000)}},
            {"compra": {"n": 2, "total": D(3000)}}, date(2026, 1, 31), [pos("AAPL", 10, 1000), pos("KO", 5, 500)])
B = periodo(rend("2026-02-01", "2026-02-28", 110, 140, 10, 0, twr=0.25, mwr=None), {"deposito": {"n": 2, "monto": D(8000)}, "retiro": {"n": 1, "monto": D(1000)}},
            {"compra": {"n": 1, "total": D(1000)}, "venta": {"n": 1, "total": D(2000)}}, date(2026, 2, 28), [pos("AAPL", 10, 1200), pos("PEP", 3, 600)])


class ResumenTest(unittest.TestCase):
    def test_cada_periodo_se_resume_con_sus_cifras_y_su_fecha_de_corte(self):
        r = comparacion.comparar(A, B)
        self.assertEqual((r["a"]["desde"], r["a"]["hasta"], r["a"]["valor_final"], r["a"]["twr"], r["a"]["fecha_corte_cartera"]),
                         (date(2026, 1, 1), date(2026, 1, 31), D(110), 0.10, date(2026, 1, 31)))
        self.assertEqual((r["b"]["aportaciones"], r["b"]["ganancia"], r["b"]["mwr"]), (D(10), D(20), None))

    def test_las_diferencias_son_b_menos_a_y_nulas_si_falta_un_lado(self):
        d = comparacion.comparar(A, B)["diferencias"]
        self.assertEqual((d["valor_final"], d["ganancia"], d["aportaciones"], d["retiros"]), (D(30), D(10), D(10), D(0)))
        self.assertAlmostEqual(d["twr"], 0.15)
        self.assertIsNone(d["mwr"])


class MovimientosTest(unittest.TestCase):
    def test_une_los_tipos_de_ambos_lados_y_calcula_la_diferencia(self):
        filas = {f["tipo"]: f for f in comparacion.comparar(A, B)["movimientos"]}
        self.assertEqual(set(filas), {"deposito", "retiro"})
        self.assertEqual((filas["deposito"]["dif_n"], filas["deposito"]["dif_monto"]), (1, D(3000)))
        self.assertEqual((filas["retiro"]["a"], filas["retiro"]["b"], filas["retiro"]["dif_monto"]), ({"n": 0, "monto": D(0)}, {"n": 1, "monto": D(1000)}, D(1000)))

    def test_operaciones_de_compra_y_venta(self):
        filas = {f["tipo"]: f for f in comparacion.comparar(A, B)["operaciones"]}
        self.assertEqual((filas["compra"]["dif_n"], filas["compra"]["dif_monto"], filas["venta"]["dif_monto"]), (-1, D(-2000), D(2000)))


class CarteraTest(unittest.TestCase):
    def test_agregadas_eliminadas_y_cambiadas(self):
        c = comparacion.comparar(A, B)["cartera"]
        self.assertEqual([p["simbolo"] for p in c["agregadas"]], ["PEP"])
        self.assertEqual([p["simbolo"] for p in c["eliminadas"]], ["KO"])
        self.assertEqual(len(c["cambiadas"]), 1)
        cambio = c["cambiadas"][0]
        self.assertEqual((cambio["simbolo"], cambio["cantidad_a"], cambio["cantidad_b"], cambio["dif_valor"]), ("AAPL", D(10), D(10), D(200)))
        self.assertEqual((c["fecha_corte_a"], c["fecha_corte_b"], c["sin_cambio"]), (date(2026, 1, 31), date(2026, 2, 28), 0))

    def test_posiciones_identicas_cuentan_como_sin_cambio(self):
        a = periodo(rend("2026-01-01", "2026-01-31", 1, 1), fecha_corte=date(2026, 1, 31), posiciones=[pos("AAPL", 10, 1000)])
        b = periodo(rend("2026-02-01", "2026-02-28", 1, 1), fecha_corte=date(2026, 2, 28), posiciones=[pos("AAPL", 10, 1000)])
        c = comparacion.comparar(a, b)["cartera"]
        self.assertEqual((c["agregadas"], c["eliminadas"], c["cambiadas"], c["sin_cambio"]), ([], [], [], 1))

    def test_acciones_y_bonos_con_el_mismo_simbolo_no_se_mezclan(self):
        a = periodo(rend("2026-01-01", "2026-01-31", 1, 1), fecha_corte=date(2026, 1, 31), posiciones=[pos("X", 1, 10, "accion")])
        b = periodo(rend("2026-02-01", "2026-02-28", 1, 1), fecha_corte=date(2026, 2, 28), posiciones=[pos("X", 1, 10, "bono")])
        c = comparacion.comparar(a, b)["cartera"]
        self.assertEqual(([p["tipo"] for p in c["agregadas"]], [p["tipo"] for p in c["eliminadas"]]), (["bono"], ["accion"]))

    def test_si_falta_el_corte_de_un_lado_no_se_compara_la_cartera_y_se_dice(self):
        sin_corte = periodo(rend("2026-01-01", "2026-01-31", 1, 1))
        c = comparacion.comparar(sin_corte, B)["cartera"]
        self.assertEqual((c["comparable"], c["agregadas"], c["eliminadas"], c["cambiadas"]), (False, [], [], []))
        self.assertTrue(comparacion.comparar(A, B)["cartera"]["comparable"])


class PeriodosTest(unittest.TestCase):
    def test_periodo_valido_y_errores(self):
        self.assertEqual(comparacion.periodo("2026-01-01", "2026-01-31"), (date(2026, 1, 1), date(2026, 1, 31)))
        for desde, hasta in (("2026-02-01", "2026-01-01"), ("ayer", "2026-01-01"), (None, "2026-01-01"), ("2026-01-01", "")):
            with self.assertRaises(ValueError, msg=(desde, hasta)):
                comparacion.periodo(desde, hasta)


if __name__ == "__main__":
    unittest.main()
