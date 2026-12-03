"""Rendimiento de la cartera (utils/rendimiento): TWR, TIR ponderada por dinero (MWR) y el resumen de un periodo.

Casos con respuesta conocida a mano. Los flujos externos son los depositos (+) y retiros (-) de
movimientos_efectivo; el valor es el patrimonio de cierre de historial_patrimonio.
"""
import os
import sys
import unittest
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import rendimiento  # noqa: E402

D = Decimal


class AnualizarTest(unittest.TestCase):
    def test_menos_de_un_anio_no_se_anualiza(self):
        self.assertIsNone(rendimiento.anualizar(D("0.10"), 180))

    def test_un_anio_es_el_mismo_rendimiento(self):
        self.assertEqual(rendimiento.anualizar(D("0.10"), 365), D("0.10"))

    def test_dos_anios_con_21_por_ciento_son_10_anual(self):
        self.assertEqual(round(float(rendimiento.anualizar(D("0.21"), 730)), 2), 0.10)

    def test_perdida_total_es_menos_uno(self):
        self.assertEqual(rendimiento.anualizar(D("-1.0"), 500), D("-1"))


class TirPonderadaPorDineroTest(unittest.TestCase):
    def test_diez_por_ciento_en_un_anio(self):
        tasa = rendimiento.mwr([(date(2024, 1, 1), D("-100000")), (date(2025, 1, 1), D("110000"))])
        self.assertEqual(round(float(tasa), 2), 0.10)

    def test_perdida_de_veinte_por_ciento(self):
        tasa = rendimiento.mwr([(date(2024, 1, 1), D("-100000")), (date(2025, 1, 1), D("80000"))])
        self.assertEqual(round(float(tasa), 2), -0.20)

    def test_sin_cambio_de_signo_no_hay_solucion(self):
        self.assertIsNone(rendimiento.mwr([(date(2025, 1, 1), D("-100")), (date(2025, 1, 15), D("-200"))]))
        self.assertIsNone(rendimiento.mwr([(date(2025, 1, 1), D("100")), (date(2025, 1, 15), D("200"))]))
        self.assertIsNone(rendimiento.mwr([(date(2025, 1, 1), D("-100"))]))
        self.assertIsNone(rendimiento.mwr([]))


def valor_de(tabla, base):
    """Valor de cierre: el ultimo de la tabla en o antes de la fecha; `base` si aun no hay."""
    def valor_en(dia):
        anteriores = [d for d in tabla if d <= dia]
        return tabla[max(anteriores)] if anteriores else base
    return valor_en


class TwrTest(unittest.TestCase):
    def test_sin_flujos_es_el_cambio_de_valor(self):
        valor = valor_de({date(2025, 1, 31): D("105000")}, D("100000"))
        twr, subs = rendimiento.twr(date(2025, 1, 1), date(2025, 1, 31), D("100000"), [], valor)
        self.assertEqual(twr, D("0.05"))
        self.assertEqual(len(subs), 1)

    def test_un_deposito_no_cuenta_como_ganancia(self):
        # 100,000 -> 110,000 (+10%); deposito de 50,000 el 15 (cierra en 160,000); 160,000 -> 176,000 (+10%).
        valor = valor_de({date(2025, 1, 15): D("160000"), date(2025, 1, 31): D("176000")}, D("100000"))
        twr, subs = rendimiento.twr(
            date(2025, 1, 1), date(2025, 1, 31), D("100000"), [(date(2025, 1, 15), D("50000"))], valor
        )
        self.assertEqual(round(float(twr), 4), 0.21)
        self.assertEqual([s["rendimiento"] for s in subs], [D("0.10"), D("0.10")])

    def test_un_retiro_tampoco_cuenta_como_perdida(self):
        # 100,000 -> 120,000 (+20%); retiro de 20,000 el 10 (cierra en 100,000); 100,000 -> 110,000 (+10%).
        valor = valor_de({date(2025, 1, 10): D("100000"), date(2025, 1, 31): D("110000")}, D("100000"))
        twr, _ = rendimiento.twr(
            date(2025, 1, 1), date(2025, 1, 31), D("100000"), [(date(2025, 1, 10), D("-20000"))], valor
        )
        self.assertEqual(round(float(twr), 4), 0.32)

    def test_subperiodo_que_arranca_en_cero_se_omite(self):
        valor = valor_de({date(2025, 1, 15): D("100000"), date(2025, 1, 31): D("105000")}, D("0"))
        twr, _ = rendimiento.twr(
            date(2025, 1, 1), date(2025, 1, 31), D("0"), [(date(2025, 1, 15), D("100000"))], valor
        )
        self.assertEqual(twr, D("0.05"))

    def test_sin_ningun_subperiodo_valido_no_hay_rendimiento(self):
        twr, _ = rendimiento.twr(date(2025, 1, 1), date(2025, 1, 31), D("0"), [], valor_de({}, D("0")))
        self.assertIsNone(twr)


class ResumenDelPeriodoTest(unittest.TestCase):
    serie = {
        date(2024, 1, 1): D("100000"),
        date(2024, 7, 1): D("160000"),   # incluye el deposito de 50,000 de ese dia
        date(2025, 1, 1): D("176000"),
    }
    flujos = [(date(2024, 7, 1), D("50000"))]

    def test_resumen_con_un_deposito(self):
        r = rendimiento.resumen_periodo(self.serie, self.flujos, date(2024, 1, 1), date(2025, 1, 1))
        self.assertEqual(r["valor_inicial"], D("100000"))
        self.assertEqual(r["valor_final"], D("176000"))
        self.assertEqual(r["aportaciones"], D("50000"))
        self.assertEqual(r["retiros"], D("0"))
        self.assertEqual(r["ganancia"], D("26000"))
        # Ganancia = valor final - inicial - aportaciones netas.
        self.assertEqual(r["dias"], 366)
        self.assertIsNotNone(r["twr"])
        self.assertIsNotNone(r["twr_anualizado"])
        self.assertIsNotNone(r["mwr"])
        # La tasa del MWR debe hacer cero el valor presente de lo que puso y recibio el inversionista.
        puestos = [(date(2024, 1, 1), -100000.0), (date(2024, 7, 1), -50000.0), (date(2025, 1, 1), 176000.0)]
        vp = sum(m * (1 + float(r["mwr"])) ** (-(d - date(2024, 1, 1)).days / 365) for d, m in puestos)
        self.assertAlmostEqual(vp, 0.0, places=4)

    def test_sin_valor_inicial_ni_serie_devuelve_nulos_sin_fallar(self):
        r = rendimiento.resumen_periodo({}, [], date(2025, 1, 1), date(2025, 2, 1))
        self.assertIsNone(r["twr"])
        self.assertIsNone(r["mwr"])
        self.assertEqual(r["valor_final"], D("0"))

    def test_periodo_al_reves_es_un_error(self):
        with self.assertRaises(ValueError):
            rendimiento.resumen_periodo(self.serie, [], date(2025, 1, 1), date(2024, 1, 1))


D1, D2, D3 = date(2026, 1, 1), date(2026, 1, 15), date(2026, 2, 1)


class FronterasTest(unittest.TestCase):
    def test_anualizar_con_perdida_parcial_o_sin_cambio(self):
        self.assertEqual(round(float(rendimiento.anualizar(D("-0.19"), 730)), 2), -0.10)
        self.assertEqual(rendimiento.anualizar(D("0"), 365), D("0"))

    def test_un_flujo_el_dia_inicial_no_cuenta_y_el_del_dia_final_si(self):
        sin_flujo, subs = rendimiento.twr(D1, D3, D(1000), [(D1, D(500))], {D1: D(1500), D3: D(1100)}.get)
        self.assertEqual((sin_flujo, len(subs), subs[-1]["flujo"]), (D("0.1"), 1, 0))
        con_flujo, subs = rendimiento.twr(D1, D3, D(1000), [(D3, D(100))], {D3: D(1200)}.get)
        self.assertEqual((con_flujo, len(subs), subs[0]["flujo"]), (D("0.1"), 1, 100))

    def test_el_flujo_del_ultimo_subperiodo_es_cero_y_se_calcula_con_bases_menores_a_uno(self):
        r, subs = rendimiento.twr(D1, D2, D("0.5"), [], {D2: D("0.6")}.get)
        self.assertEqual((r, subs[0]["flujo"]), (D("0.2"), 0))

    def test_el_resumen_acepta_el_mismo_dia_y_excluye_el_flujo_del_dia_inicial(self):
        r = rendimiento.resumen_periodo({D1: D(100)}, [(D1, D(50))], D1, D1)
        self.assertEqual((r["dias"], r["aportaciones"]), (0, 0))
        r = rendimiento.resumen_periodo({D1: D(1000), D3: D(1100)}, [(D1, D(500)), (D3, D(100))], D1, D3)
        self.assertEqual(r["aportaciones"], D(100))

    def test_aportaciones_y_retiros_menores_a_uno_y_la_ganancia(self):
        r = rendimiento.resumen_periodo({D1: D(1000), D3: D(1000)}, [(D2, D("0.5")), (D3, D("-0.25"))], D1, D3)
        self.assertEqual((r["aportaciones"], r["retiros"]), (D("0.5"), D("0.25")))
        g = rendimiento.resumen_periodo({D1: D(1000), D3: D(950)}, [(D2, D(-100))], D1, D3)
        self.assertEqual((g["retiros"], g["ganancia"]), (D(100), D(50)))

    def test_un_valor_inicial_menor_a_uno_entra_a_la_tir(self):
        r = rendimiento.resumen_periodo({D1: D("0.5"), D3: D("0.6")}, [], D1, D3)
        self.assertIsNotNone(r["mwr"])

    def test_la_tir_exige_flujos_de_los_dos_signos_y_cuenta_los_montos_pequenos(self):
        self.assertIsNone(rendimiento.mwr([(D1, D(-1)), (D3, D(-2))]))
        self.assertIsNone(rendimiento.mwr([(D1, D(1)), (D3, D(2))]))
        self.assertIsNone(rendimiento.mwr([(D1, D(-100))]))
        self.assertIsNotNone(rendimiento.mwr([(D1, D(-1)), (D3, D("0.9"))]))
        self.assertNotEqual(rendimiento.mwr([(D1, D(-100)), (D2, D(1)), (D3, D(110))]), rendimiento.mwr([(D1, D(-100)), (D3, D(110))]))


if __name__ == "__main__":
    unittest.main()
