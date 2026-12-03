"""Ciclo de atencion de alertas y plazo (SLA) (utils/ciclo_alerta): transiciones validas, vencimiento y porcentaje oportuno (RF-08)."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import ciclo_alerta as ciclo  # noqa: E402

SLA = {"critica": 4, "alta": 24, "media": 72, "baja": 168}
T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def h(horas):
    return T0 + timedelta(hours=horas)


def alerta(prioridad="alta", atendida=None, estado="abierta"):
    return {"prioridad": prioridad, "creada_en": T0, "vence_sla_en": ciclo.vence_sla(T0, prioridad, SLA), "atendida_en": atendida, "estado": estado}


class TransicionesTest(unittest.TestCase):
    def test_el_camino_normal_y_los_atajos_validos(self):
        for actual, nuevo in (("abierta", "en_atencion"), ("en_atencion", "resuelta"), ("en_atencion", "descartada"),
                              ("abierta", "resuelta"), ("abierta", "descartada")):
            ciclo.validar_transicion(actual, nuevo, "Se revisó con el cliente y se ajustó la cartera")

    def test_lo_cerrado_no_se_reabre_ni_se_repite_el_estado(self):
        for actual, nuevo in (("resuelta", "abierta"), ("descartada", "en_atencion"), ("resuelta", "descartada"),
                              ("abierta", "abierta"), ("en_atencion", "abierta"), ("en_atencion", "en_atencion")):
            with self.assertRaises(ValueError, msg=(actual, nuevo)):
                ciclo.validar_transicion(actual, nuevo, "nota suficientemente larga")

    def test_cerrar_exige_una_nota_con_evidencia_y_atender_no(self):
        ciclo.validar_transicion("abierta", "en_atencion", None)
        for nota in (None, "", "corta", "   corta   "):
            for cierre in ("resuelta", "descartada"):
                with self.assertRaises(ValueError, msg=(cierre, nota)):
                    ciclo.validar_transicion("en_atencion", cierre, nota)

    def test_estado_desconocido(self):
        with self.assertRaises(ValueError):
            ciclo.validar_transicion("abierta", "borrada", "nota suficientemente larga")


class VencimientoSlaTest(unittest.TestCase):
    def test_el_plazo_depende_de_la_prioridad(self):
        self.assertEqual([ciclo.vence_sla(T0, p, SLA) for p in ("critica", "alta", "media", "baja")], [h(4), h(24), h(72), h(168)])

    def test_prioridad_sin_plazo_definido(self):
        with self.assertRaises(ValueError):
            ciclo.vence_sla(T0, "urgente", SLA)


class EstadoSlaTest(unittest.TestCase):
    def test_sin_atender_esta_en_plazo_o_vencida(self):
        self.assertEqual(ciclo.estado_sla(alerta("alta"), h(23)), "en_plazo")
        self.assertEqual(ciclo.estado_sla(alerta("alta"), h(24)), "en_plazo")      # el plazo incluye su ultimo instante
        self.assertEqual(ciclo.estado_sla(alerta("alta"), h(25)), "vencida")

    def test_atendida_a_tiempo_o_tarde(self):
        self.assertEqual(ciclo.estado_sla(alerta("alta", atendida=h(10)), h(500)), "cumplida")
        self.assertEqual(ciclo.estado_sla(alerta("alta", atendida=h(30)), h(500)), "incumplida")


class ResumenTest(unittest.TestCase):
    def test_porcentaje_de_atendidas_oportunamente_por_prioridad(self):
        alertas = [alerta("alta", atendida=h(10)), alerta("alta", atendida=h(30)), alerta("critica"), alerta("media")]
        r = ciclo.resumen_sla(alertas, h(30))
        self.assertEqual((r["total"], r["cumplidas"], r["incumplidas"], r["vencidas"], r["en_plazo"]), (4, 1, 1, 1, 1))
        self.assertEqual(r["porcentaje_oportuno"], 33.33)   # 1 de las 3 que ya tienen resultado (la media sigue en plazo)
        self.assertEqual(r["por_prioridad"]["alta"], {"total": 2, "cumplidas": 1, "incumplidas": 1, "vencidas": 0, "en_plazo": 0})
        self.assertEqual(r["por_prioridad"]["critica"]["vencidas"], 1)

    def test_sin_alertas_o_sin_resultados_el_porcentaje_es_nulo(self):
        self.assertIsNone(ciclo.resumen_sla([], h(1))["porcentaje_oportuno"])
        self.assertIsNone(ciclo.resumen_sla([alerta("baja")], h(1))["porcentaje_oportuno"])


if __name__ == "__main__":
    unittest.main()
