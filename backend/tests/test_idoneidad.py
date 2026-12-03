"""Idoneidad de una compra (utils/idoneidad.evaluar): bloqueos que no se pueden saltar y advertencias que piden excepcion."""
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import idoneidad  # noqa: E402

D = Decimal
AHORA = datetime(2026, 12, 3, tzinfo=timezone.utc)
HOY = AHORA.date()

PARAMETROS = {
    "exigir_perfil": True,
    "limite_emisor_pct": 15,
    "limite_divisa_pct": 25,
    "matriz": {
        "conservador": {"nivel_maximo": 1, "renta_variable_max_pct": 10},
        "moderado": {"nivel_maximo": 2, "renta_variable_max_pct": 25},
        "balanceado": {"nivel_maximo": 3, "renta_variable_max_pct": 50},
        "crecimiento": {"nivel_maximo": 4, "renta_variable_max_pct": 80},
        "agresivo": {"nivel_maximo": 5, "renta_variable_max_pct": 100},
    },
}


def perfil(categoria="balanceado", horizonte=10, liquidez="baja", restringidas=(), vigente=True):
    return {
        "categoria": categoria, "horizonte_anios": horizonte, "necesidad_liquidez": liquidez,
        "clases_restringidas": list(restringidas),
        "vigente_hasta": AHORA + timedelta(days=100 if vigente else -1),
    }


def accion(nivel=3, simbolo="AAPL", moneda="USD", activo=True):
    return {"simbolo": simbolo, "tipo": "accion", "nivel_riesgo": nivel, "liquidez": "alta", "vencimiento": None, "moneda": moneda, "activo": activo}


def bono(nivel=1, vencimiento=None, tipo="cetes", liquidez="media"):
    return {"simbolo": "CETES28", "tipo": tipo, "nivel_riesgo": nivel, "liquidez": liquidez, "vencimiento": vencimiento, "moneda": "MXN", "activo": True}


def codigos(resultado, clave):
    return [h["codigo"] for h in resultado[clave]]


def evaluar(inst, per, cartera=None, monto=None, params=PARAMETROS):
    return idoneidad.evaluar(per, inst, params, AHORA, cartera=cartera, monto=monto)


class PerfilTest(unittest.TestCase):
    def test_sin_perfil_bloquea(self):
        r = evaluar(accion(), None)
        self.assertTrue(r["bloqueado"])
        self.assertEqual(codigos(r, "bloqueos"), ["SIN_PERFIL_RIESGO"])

    def test_sin_perfil_solo_advierte_si_la_metodologia_no_lo_exige(self):
        r = evaluar(accion(), None, params={**PARAMETROS, "exigir_perfil": False})
        self.assertFalse(r["bloqueado"])
        self.assertEqual(codigos(r, "advertencias"), ["SIN_PERFIL_RIESGO"])

    def test_perfil_vencido_advierte_y_sigue_evaluando(self):
        r = evaluar(accion(nivel=5), perfil(vigente=False))
        self.assertEqual(codigos(r, "advertencias")[0], "PERFIL_VENCIDO")
        self.assertIn("NIVEL_DE_RIESGO_EXCEDIDO", codigos(r, "advertencias"))

    def test_perfil_adecuado_pasa_limpio(self):
        r = evaluar(accion(nivel=3), perfil("balanceado"))
        self.assertEqual((r["aprobado"], r["bloqueado"], r["requiere_excepcion"], r["bloqueos"], r["advertencias"]),
                         (True, False, False, [], []))


class InstrumentoYRestriccionesTest(unittest.TestCase):
    def test_instrumento_inactivo_bloquea(self):
        self.assertEqual(codigos(evaluar(accion(activo=False), perfil()), "bloqueos"), ["INSTRUMENTO_INACTIVO"])

    def test_clase_restringida_bloquea_aunque_el_nivel_sea_adecuado(self):
        r = evaluar(accion(nivel=1), perfil("agresivo", restringidas=["accion"]))
        self.assertEqual(codigos(r, "bloqueos"), ["CLASE_RESTRINGIDA"])

    def test_restringir_un_tipo_no_afecta_a_otro(self):
        self.assertFalse(evaluar(bono(), perfil(restringidas=["accion"]))["bloqueado"])


class NivelDeRiesgoTest(unittest.TestCase):
    def test_conservador_con_nivel_superior_se_bloquea(self):
        r = evaluar(accion(nivel=2), perfil("conservador"))
        self.assertEqual(codigos(r, "bloqueos"), ["NIVEL_DE_RIESGO_EXCEDIDO"])
        self.assertFalse(r["requiere_excepcion"])

    def test_otros_perfiles_solo_reciben_advertencia(self):
        r = evaluar(accion(nivel=5), perfil("balanceado"))
        self.assertEqual((r["bloqueado"], r["requiere_excepcion"]), (False, True))
        self.assertEqual(codigos(r, "advertencias"), ["NIVEL_DE_RIESGO_EXCEDIDO"])

    def test_el_nivel_igual_al_maximo_pasa(self):
        self.assertTrue(evaluar(accion(nivel=4), perfil("crecimiento"))["aprobado"])


class HorizonteYLiquidezTest(unittest.TestCase):
    def test_vencimiento_mas_alla_del_horizonte_advierte(self):
        r = evaluar(bono(vencimiento=HOY + timedelta(days=365 * 5)), perfil(horizonte=3))
        self.assertEqual(codigos(r, "advertencias"), ["VENCIMIENTO_FUERA_DE_HORIZONTE"])

    def test_vencimiento_dentro_del_horizonte_pasa(self):
        self.assertTrue(evaluar(bono(vencimiento=HOY + timedelta(days=365 * 2)), perfil(horizonte=3))["aprobado"])

    def test_alta_necesidad_de_liquidez_con_instrumento_poco_liquido_advierte(self):
        r = evaluar(bono(liquidez="baja"), perfil(liquidez="alta"))
        self.assertEqual(codigos(r, "advertencias"), ["DESCALCE_DE_LIQUIDEZ"])


class ConcentracionTest(unittest.TestCase):
    def cartera(self, **cambios):
        base = {"patrimonio": D("100000"), "posiciones": [
            {"simbolo": "MSFT", "tipo": "accion", "valor_mxn": D("20000"), "moneda": "USD"},
            {"simbolo": "CETES28", "tipo": "cetes", "valor_mxn": D("30000"), "moneda": "MXN"},
        ]}
        base.update(cambios)
        return base

    def test_una_accion_arriba_del_limite_por_emisor_advierte(self):
        r = evaluar(accion(simbolo="AAPL"), perfil("agresivo"), self.cartera(), D("16000"))
        self.assertIn("EMISOR_LIMITE_EXCEDIDO", codigos(r, "advertencias"))

    def test_comprar_mas_de_lo_que_ya_tiene_suma_al_emisor(self):
        # MSFT ya pesa 20%: comprar 1 peso mas rebasa el 15% aunque la compra sea chica.
        r = evaluar(accion(simbolo="MSFT"), perfil("agresivo"), self.cartera(), D("1"))
        self.assertIn("EMISOR_LIMITE_EXCEDIDO", codigos(r, "advertencias"))

    def test_los_bonos_gubernamentales_no_tienen_limite_por_emisor(self):
        r = evaluar(bono(), perfil("conservador"), self.cartera(), D("60000"))
        self.assertNotIn("EMISOR_LIMITE_EXCEDIDO", codigos(r, "advertencias"))

    def test_renta_variable_arriba_de_la_matriz_del_perfil_advierte(self):
        # Moderado admite 25%: ya tiene 20% en acciones y compra 10% mas en otra.
        r = evaluar(accion(nivel=2, simbolo="KO", moneda="MXN"), perfil("moderado"), self.cartera(), D("10000"))
        self.assertIn("RENTA_VARIABLE_LIMITE_EXCEDIDO", codigos(r, "advertencias"))

    def test_divisa_extranjera_arriba_del_limite_advierte(self):
        # Ya hay 20% en USD; comprar otro 10% en USD llega a 30% > 25%.
        r = evaluar(accion(simbolo="NVDA"), perfil("agresivo"), self.cartera(), D("10000"))
        self.assertIn("DIVISA_LIMITE_EXCEDIDO", codigos(r, "advertencias"))

    def test_sin_monto_o_cartera_no_se_evalua_concentracion(self):
        r = evaluar(accion(simbolo="AAPL"), perfil("agresivo"))
        self.assertTrue(r["aprobado"])

    def test_patrimonio_cero_no_divide_entre_cero(self):
        r = evaluar(accion(), perfil("agresivo"), self.cartera(patrimonio=D("0")), D("100"))
        self.assertNotIn("EMISOR_LIMITE_EXCEDIDO", codigos(r, "advertencias"))


class ResultadoTest(unittest.TestCase):
    def test_un_bloqueo_y_advertencias_juntos_no_permiten_excepcion(self):
        r = evaluar(accion(nivel=2, activo=False), perfil("conservador", vigente=False))
        self.assertTrue(r["bloqueado"])
        self.assertFalse(r["requiere_excepcion"])
        self.assertFalse(r["aprobado"])

    def test_el_detalle_dice_con_que_se_evaluo(self):
        r = evaluar(accion(nivel=3), perfil("balanceado"))
        self.assertEqual(r["detalle"]["perfil"]["categoria"], "balanceado")
        self.assertEqual(r["detalle"]["perfil"]["nivel_maximo"], 3)
        self.assertEqual(r["detalle"]["instrumento"]["simbolo"], "AAPL")


if __name__ == "__main__":
    unittest.main()
