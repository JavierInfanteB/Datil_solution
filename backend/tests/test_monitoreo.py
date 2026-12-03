"""Reglas de monitoreo (utils/monitoreo): concentracion, divisa, desviacion del perfil, caida maxima y vencimientos (RF-08)."""
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import monitoreo  # noqa: E402

HOY = date(2026, 12, 3)
AHORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
LIMITES = {"emisor_pct": 15, "sector_pct": 35, "divisa_extranjera_pct": 25, "caida_maxima_pct": -10, "avisos_vencimiento_dias": [30, 15, 3]}
MATRIZ = {"conservador": {"nivel_maximo": 1, "renta_variable_max_pct": 10}, "balanceado": {"nivel_maximo": 3, "renta_variable_max_pct": 50},
          "agresivo": {"nivel_maximo": 5, "renta_variable_max_pct": 100}}


def accion(simbolo, valor, moneda="MXN"):
    return {"symbol": simbolo, "type": "accion", "currency": moneda, "value": valor}


def bono(lote, valor, vence):
    return {"symbol": "CETES28", "type": "bono", "lot_id": lote, "value": valor, "maturity_date": vence}


def vista(*holdings, efectivo=0):
    invertido = sum(h["value"] or 0 for h in holdings)
    return {"holdings": list(holdings), "cash": efectivo, "portfolio_total": invertido + efectivo}


def perfil(categoria="agresivo", dias=200):
    return {"categoria": categoria, "vigente_hasta": AHORA + timedelta(days=dias)}


def evaluar(v, p=None, serie=None):
    return monitoreo.evaluar(v, p, LIMITES, MATRIZ, serie or {}, HOY, AHORA)


def reglas(alertas):
    return sorted((a["regla"], a["clave"]) for a in alertas)


class ConcentracionTest(unittest.TestCase):
    def test_un_emisor_arriba_del_limite_alerta_con_su_porcentaje(self):
        a = evaluar(vista(accion("AAPL", 20000), accion("KO", 80000)), perfil())
        self.assertEqual(reglas(a), [("CONCENTRACION_EMISOR", "AAPL"), ("CONCENTRACION_EMISOR", "KO")])
        ko = next(x for x in a if x["clave"] == "KO")
        self.assertEqual((ko["valor"], ko["umbral"], ko["prioridad"]), (80.0, 15, "critica"))
        self.assertEqual(next(x for x in a if x["clave"] == "AAPL")["prioridad"], "alta")

    def test_por_encima_del_limite_pero_menos_del_doble_es_alta(self):
        a = evaluar(vista(accion("AAPL", 20), accion("KO", 40), accion("PEP", 40)), perfil())
        self.assertEqual(sorted((x["clave"], x["prioridad"]) for x in a if x["regla"] == "CONCENTRACION_EMISOR"),
                         [("AAPL", "alta"), ("KO", "critica"), ("PEP", "critica")])
        a = evaluar(vista(accion("A", 20), accion("B", 20), accion("C", 20), accion("D", 20), accion("E", 20)), perfil())
        self.assertEqual({x["prioridad"] for x in a if x["regla"] == "CONCENTRACION_EMISOR"}, {"alta"})

    def test_exactamente_en_el_limite_no_alerta_y_el_efectivo_cuenta_en_el_patrimonio(self):
        self.assertEqual(evaluar(vista(accion("AAPL", 15), efectivo=85), perfil()), [])

    def test_los_bonos_de_gobierno_no_cuentan_como_emisor(self):
        a = evaluar(vista(bono(1, 100, date(2027, 6, 1))), perfil())
        self.assertEqual([x for x in a if x["regla"] == "CONCENTRACION_EMISOR"], [])

    def test_una_posicion_sin_precio_se_ignora_y_sin_patrimonio_no_hay_alertas(self):
        self.assertEqual(evaluar(vista(accion("AAPL", None), accion("KO", 10), efectivo=90), perfil()), [])
        self.assertEqual(evaluar(vista(), perfil()), [])


class DivisaTest(unittest.TestCase):
    def test_el_20_por_ciento_en_moneda_extranjera_no_supera_el_limite_de_25(self):
        a = evaluar(vista(accion("AAPL", 10, "USD"), accion("X", 10, "EUR"), efectivo=80), perfil())
        self.assertFalse([x for x in a if x["regla"] == "LIMITE_DIVISA"])

    def test_alerta_cuando_supera_y_sube_de_prioridad_con_1_5_veces(self):
        a = evaluar(vista(accion("AAPL", 30, "USD"), efectivo=70), perfil())
        d = next(x for x in a if x["regla"] == "LIMITE_DIVISA")
        self.assertEqual((d["valor"], d["umbral"], d["prioridad"]), (30.0, 25, "media"))
        a = evaluar(vista(accion("AAPL", 40, "USD"), efectivo=60), perfil())
        self.assertEqual(next(x for x in a if x["regla"] == "LIMITE_DIVISA")["prioridad"], "alta")

    def test_en_pesos_no_cuenta(self):
        a = evaluar(vista(accion("AAPL", 50, "MXN"), efectivo=50), perfil())
        self.assertFalse([x for x in a if x["regla"] == "LIMITE_DIVISA"])


class PerfilTest(unittest.TestCase):
    def test_renta_variable_arriba_de_lo_que_admite_el_perfil(self):
        a = evaluar(vista(accion("A", 10), accion("B", 10), accion("C", 10), accion("D", 10), accion("E", 10), accion("F", 10), efectivo=40),
                    perfil("conservador"))
        d = next(x for x in a if x["regla"] == "DESVIACION_PERFIL")
        self.assertEqual((d["valor"], d["umbral"], d["prioridad"], d["clave"]), (60.0, 10, "alta", "conservador"))

    def test_dentro_del_perfil_no_alerta(self):
        a = evaluar(vista(accion("A", 10), efectivo=90), perfil("conservador"))
        self.assertFalse([x for x in a if x["regla"] == "DESVIACION_PERFIL"])

    def test_sin_perfil_vencido_y_por_vencer(self):
        v = vista(accion("A", 10), efectivo=90)
        self.assertIn(("SIN_PERFIL", "perfil"), reglas(evaluar(v, None)))
        self.assertIn(("PERFIL_VENCIDO", "perfil"), reglas(evaluar(v, perfil(dias=-1))))
        por_vencer = next(x for x in evaluar(v, perfil(dias=10)) if x["regla"] == "PERFIL_POR_VENCER")
        self.assertEqual((por_vencer["prioridad"], por_vencer["valor"]), ("baja", 10))
        self.assertFalse([x for x in evaluar(v, perfil(dias=200)) if x["regla"].startswith("PERFIL")])

    def test_con_perfil_vencido_no_se_mide_la_desviacion(self):
        a = evaluar(vista(accion("A", 90), efectivo=10), perfil("conservador", dias=-1))
        self.assertFalse([x for x in a if x["regla"] == "DESVIACION_PERFIL"])

    def test_sin_patrimonio_no_se_pide_perfil(self):
        self.assertEqual(evaluar(vista(), None), [])


class CaidaTest(unittest.TestCase):
    def test_una_caida_menor_al_limite_no_alerta(self):
        a = evaluar(vista(efectivo=950), perfil(), {date(2026, 11, 20): 1000})
        self.assertEqual([x for x in a if x["regla"] == "CAIDA_MAXIMA"], [])

    def test_alerta_con_prioridad_alta_y_critica_al_doble(self):
        serie = {date(2026, 11, 20): 1000}
        a = evaluar(vista(efectivo=880), perfil(), serie)
        c = next(x for x in a if x["regla"] == "CAIDA_MAXIMA")
        self.assertEqual((c["valor"], c["umbral"], c["prioridad"]), (-12.0, -10, "alta"))
        a = evaluar(vista(efectivo=790), perfil(), serie)
        self.assertEqual(next(x for x in a if x["regla"] == "CAIDA_MAXIMA")["prioridad"], "critica")

    def test_sin_historia_o_en_maximos_no_hay_alerta(self):
        self.assertEqual([x for x in evaluar(vista(efectivo=500), perfil(), {}) if x["regla"] == "CAIDA_MAXIMA"], [])
        self.assertEqual([x for x in evaluar(vista(efectivo=1500), perfil(), {date(2026, 11, 1): 1000}) if x["regla"] == "CAIDA_MAXIMA"], [])

    def test_una_serie_con_fechas_futuras_no_cuenta(self):
        a = evaluar(vista(efectivo=500), perfil(), {date(2027, 1, 1): 1000})
        self.assertEqual([x for x in a if x["regla"] == "CAIDA_MAXIMA"], [])


class VencimientoTest(unittest.TestCase):
    def test_ventanas_de_30_15_y_3_dias_con_su_prioridad(self):
        casos = [(25, "30", "baja"), (15, "15", "media"), (10, "15", "media"), (3, "3", "alta"), (0, "3", "alta"), (30, "30", "baja")]
        for dias, ventana, prioridad in casos:
            a = evaluar(vista(bono(7, 100, HOY + timedelta(days=dias))), perfil())
            v = next(x for x in a if x["regla"] == "VENCIMIENTO_BONO")
            self.assertEqual((v["clave"], v["prioridad"], v["valor"]), (f"7:{ventana}", prioridad, dias), dias)

    def test_fuera_de_ventana_o_ya_vencido_no_alerta(self):
        for dias in (31, 90, -1):
            a = evaluar(vista(bono(7, 100, HOY + timedelta(days=dias))), perfil())
            self.assertFalse([x for x in a if x["regla"] == "VENCIMIENTO_BONO"], dias)

    def test_acepta_la_fecha_como_texto_iso(self):
        a = evaluar(vista(bono(7, 100, (HOY + timedelta(days=2)).isoformat())), perfil())
        self.assertEqual(next(x for x in a if x["regla"] == "VENCIMIENTO_BONO")["clave"], "7:3")


class SalidaTest(unittest.TestCase):
    def test_cada_alerta_trae_mensaje_prioridad_valida_y_el_orden_es_por_prioridad(self):
        a = evaluar(vista(accion("AAPL", 90), bono(1, 5, HOY + timedelta(days=20)), efectivo=5), perfil("conservador"))
        self.assertTrue(all(x["mensaje"] and x["prioridad"] in monitoreo.PRIORIDADES for x in a))
        orden = [monitoreo.PRIORIDADES.index(x["prioridad"]) for x in a]
        self.assertEqual(orden, sorted(orden))


if __name__ == "__main__":
    unittest.main()
