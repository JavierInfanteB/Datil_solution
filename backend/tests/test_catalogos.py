"""Cambios a metodologias (utils/catalogos): fusionar, validar parametros por clave y numerar la version (RF-12)."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import catalogos  # noqa: E402

LIMITES = {"emisor_pct": 15, "sector_pct": 35, "divisa_extranjera_pct": 25, "caida_maxima_pct": -10, "avisos_vencimiento_dias": [30, 15, 3],
           "sla_horas": {"critica": 4, "alta": 24, "media": 72, "baja": 168}, "notificar_prioridades": ["critica", "alta", "media"],
           "integraciones": {"ventana_horas": 24, "tasa_fallas_degradada_pct": 10, "tasa_fallas_caida_pct": 50}}
IDONEIDAD = {"exigir_perfil": True,
             "matriz": {c: {"nivel_maximo": n, "renta_variable_max_pct": p} for c, n, p in
                        (("conservador", 1, 10), ("moderado", 2, 25), ("balanceado", 3, 50), ("crecimiento", 4, 80), ("agresivo", 5, 100))},
             "nivel_riesgo": {"cetes": 1, "bonde_d": 2, "bonde_f": 2, "bpa": 2, "udibono": 2, "bono_m": 3, "accion_bajo": 3, "accion_medio": 4,
                              "accion_alto": 5, "accion_sin_calificar": 4}}
VALORACION = {"moneda_base": "MXN", "antiguedad_maxima_precio_dias": 7}
RENDIMIENTO = {"anualiza_desde_dias": 365}


def problemas(clave, parametros):
    with_ = None
    try:
        catalogos.validar_parametros(clave, parametros)
    except ValueError as exc:
        with_ = str(exc)
    return with_


class FusionarTest(unittest.TestCase):
    def test_los_cambios_pisan_solo_lo_que_traen_y_dejan_el_resto(self):
        r = catalogos.fusionar(LIMITES, {"emisor_pct": 12, "sla_horas": {"critica": 2}})
        self.assertEqual((r["emisor_pct"], r["sector_pct"], r["sla_horas"]), (12, 35, {"critica": 2, "alta": 24, "media": 72, "baja": 168}))

    def test_no_modifica_el_original_y_las_listas_se_reemplazan_completas(self):
        original = copy.deepcopy(LIMITES)
        r = catalogos.fusionar(LIMITES, {"avisos_vencimiento_dias": [45, 7]})
        self.assertEqual((LIMITES, r["avisos_vencimiento_dias"]), (original, [45, 7]))


class LimitesTest(unittest.TestCase):
    def test_los_umbrales_de_integraciones_se_validan(self):
        malos = [None, {}, {"ventana_horas": 24}, {**LIMITES["integraciones"], "ventana_horas": 0}, {**LIMITES["integraciones"], "ventana_horas": 721},
                 {**LIMITES["integraciones"], "tasa_fallas_caida_pct": 101}, {**LIMITES["integraciones"], "tasa_fallas_degradada_pct": 0},
                 {**LIMITES["integraciones"], "tasa_fallas_degradada_pct": 60}, {**LIMITES["integraciones"], "tasa_fallas_caida_pct": True}]
        for malo in malos:
            self.assertIsNotNone(problemas("limites", {**LIMITES, "integraciones": malo}), malo)

    def test_los_actuales_son_validos(self):
        self.assertIsNone(problemas("limites", LIMITES))

    def test_porcentajes_fuera_de_rango_o_tipo_incorrecto(self):
        for campo, valor in (("emisor_pct", 0), ("emisor_pct", 101), ("sector_pct", "35"), ("divisa_extranjera_pct", True), ("caida_maxima_pct", 5),
                             ("caida_maxima_pct", -100)):
            self.assertIsNotNone(problemas("limites", {**LIMITES, campo: valor}), (campo, valor))

    def test_avisos_de_vencimiento_enteros_positivos_sin_repetir(self):
        for malo in ([], [30, 30], [0, 3], [3.5], "30", [30, -1]):
            self.assertIsNotNone(problemas("limites", {**LIMITES, "avisos_vencimiento_dias": malo}), malo)

    def test_sla_con_las_cuatro_prioridades_en_horas_positivas(self):
        self.assertIsNotNone(problemas("limites", {**LIMITES, "sla_horas": {"critica": 4}}))
        self.assertIsNotNone(problemas("limites", {**LIMITES, "sla_horas": {**LIMITES["sla_horas"], "alta": 0}}))
        self.assertIsNotNone(problemas("limites", {**LIMITES, "sla_horas": {**LIMITES["sla_horas"], "urgente": 1}}))

    def test_un_plazo_mas_corto_en_la_prioridad_menor_no_tiene_sentido(self):
        self.assertIn("critica", problemas("limites", {**LIMITES, "sla_horas": {"critica": 100, "alta": 24, "media": 72, "baja": 168}}))

    def test_notificar_solo_prioridades_conocidas(self):
        self.assertIsNotNone(problemas("limites", {**LIMITES, "notificar_prioridades": ["urgente"]}))
        self.assertIsNone(problemas("limites", {**LIMITES, "notificar_prioridades": []}))


class IdoneidadTest(unittest.TestCase):
    def test_los_actuales_son_validos(self):
        self.assertIsNone(problemas("idoneidad", IDONEIDAD))

    def test_matriz_completa_con_niveles_y_porcentajes_en_rango(self):
        faltante = copy.deepcopy(IDONEIDAD)
        del faltante["matriz"]["agresivo"]
        self.assertIsNotNone(problemas("idoneidad", faltante))
        for cambio in ({"nivel_maximo": 6}, {"nivel_maximo": 0}, {"renta_variable_max_pct": 101}, {"renta_variable_max_pct": -1}):
            malo = copy.deepcopy(IDONEIDAD)
            malo["matriz"]["moderado"].update(cambio)
            self.assertIsNotNone(problemas("idoneidad", malo), cambio)

    def test_la_matriz_no_puede_dar_mas_riesgo_a_un_perfil_menos_agresivo(self):
        malo = copy.deepcopy(IDONEIDAD)
        malo["matriz"]["conservador"]["nivel_maximo"] = 4
        self.assertIsNotNone(problemas("idoneidad", malo))

    def test_niveles_de_riesgo_por_instrumento_de_1_a_5_y_exigir_perfil_booleano(self):
        malo = copy.deepcopy(IDONEIDAD)
        malo["nivel_riesgo"]["cetes"] = 9
        self.assertIsNotNone(problemas("idoneidad", malo))
        malo = copy.deepcopy(IDONEIDAD)
        del malo["nivel_riesgo"]["accion_alto"]
        self.assertIsNotNone(problemas("idoneidad", malo))
        self.assertIsNotNone(problemas("idoneidad", {**IDONEIDAD, "exigir_perfil": "si"}))


class OtrasClavesTest(unittest.TestCase):
    def test_valoracion_y_rendimiento(self):
        self.assertIsNone(problemas("valoracion", VALORACION))
        self.assertIsNone(problemas("rendimiento", RENDIMIENTO))
        self.assertIsNotNone(problemas("valoracion", {**VALORACION, "antiguedad_maxima_precio_dias": 0}))
        self.assertIsNotNone(problemas("valoracion", {**VALORACION, "moneda_base": "USD"}))
        self.assertIsNotNone(problemas("rendimiento", {"anualiza_desde_dias": -5}))

    def test_los_parametros_deben_ser_un_objeto_y_la_clave_conocida(self):
        for malo in (None, [], "x"):
            self.assertIsNotNone(problemas("limites", malo))
        with self.assertRaises(ValueError):
            catalogos.validar_parametros("inventada", {})


class VersionTest(unittest.TestCase):
    def test_numera_segun_el_tipo_de_cambio(self):
        self.assertEqual(catalogos.siguiente_version("v1.0.0", "patch"), "v1.0.1")
        self.assertEqual(catalogos.siguiente_version("v1.4.2", "minor"), "v1.5.0")
        self.assertEqual(catalogos.siguiente_version("v1.4.2", "major"), "v2.0.0")

    def test_el_tipo_de_cambio_es_obligatorio_y_conocido_y_la_version_debe_ser_valida(self):
        for malo in (("v1.0.0", "enorme"), ("1.0", "minor"), ("vx.y.z", "minor")):
            with self.assertRaises(ValueError, msg=malo):
                catalogos.siguiente_version(*malo)


class JustificacionTest(unittest.TestCase):
    def test_exige_una_justificacion_real(self):
        catalogos.validar_justificacion("Ajuste aprobado por el comité de riesgos")
        for mala in (None, "", "corta", "          "):
            with self.assertRaises(ValueError, msg=mala):
                catalogos.validar_justificacion(mala)


if __name__ == "__main__":
    unittest.main()
