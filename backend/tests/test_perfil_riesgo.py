"""Perfil de riesgo del cliente (utils/perfil_riesgo): cuestionario 0-100, categoria, topes prudenciales y vigencia."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import perfil_riesgo as pr  # noqa: E402

D = Decimal


def cuestionario(respuestas=3, horizonte=10, liquidez="baja", conocimiento="avanzado"):
    return {
        "objetivo": respuestas, "tolerancia_perdida": respuestas, "reaccion_caida": respuestas,
        "estabilidad_ingresos": respuestas, "experiencia": respuestas,
        "horizonte_anios": horizonte, "necesidad_liquidez": liquidez, "conocimiento": conocimiento,
    }


class PuntajeTest(unittest.TestCase):
    def test_todo_en_uno_es_cero_y_conservador(self):
        r = pr.puntuar(cuestionario(1))
        self.assertEqual((r["puntaje"], r["categoria"]), (D("0.00"), "conservador"))

    def test_todo_en_cinco_es_cien_y_agresivo(self):
        r = pr.puntuar(cuestionario(5))
        self.assertEqual((r["puntaje"], r["categoria"]), (D("100.00"), "agresivo"))

    def test_todo_en_tres_es_cincuenta_y_balanceado(self):
        r = pr.puntuar(cuestionario(3))
        self.assertEqual((r["puntaje"], r["categoria"]), (D("50.00"), "balanceado"))

    def test_los_componentes_pesan_25_25_20_15_15(self):
        r = pr.puntuar(cuestionario(5))
        self.assertEqual(r["componentes"],
                         {"objetivo": D("25.00"), "tolerancia_perdida": D("25.00"), "reaccion_caida": D("20.00"),
                          "estabilidad_ingresos": D("15.00"), "experiencia": D("15.00")})

    def test_los_limites_de_categoria_son_inclusivos_por_arriba(self):
        for puntaje, categoria in (("20", "conservador"), ("20.01", "moderado"), ("40", "moderado"), ("40.01", "balanceado"),
                                   ("60", "balanceado"), ("60.01", "crecimiento"), ("80", "crecimiento"), ("80.01", "agresivo")):
            self.assertEqual(pr.categoria_por_puntaje(D(puntaje)), categoria, puntaje)


class TopesTest(unittest.TestCase):
    def test_horizonte_corto_baja_a_moderado(self):
        r = pr.puntuar(cuestionario(5, horizonte=2))
        self.assertEqual((r["categoria_por_puntaje"], r["categoria"], r["topes"]), ("agresivo", "moderado", ["HORIZONTE_MENOR_3_ANIOS"]))

    def test_necesidad_alta_de_liquidez_baja_a_balanceado(self):
        r = pr.puntuar(cuestionario(5, liquidez="alta"))
        self.assertEqual((r["categoria"], r["topes"]), ("balanceado", ["NECESIDAD_LIQUIDEZ_ALTA"]))

    def test_novato_baja_a_balanceado(self):
        r = pr.puntuar(cuestionario(5, conocimiento="novato"))
        self.assertEqual((r["categoria"], r["topes"]), ("balanceado", ["CONOCIMIENTO_NOVATO"]))

    def test_un_tope_que_no_cambia_nada_no_se_registra(self):
        # Ya es conservador por puntaje: el tope de horizonte no lo baja mas.
        r = pr.puntuar(cuestionario(1, horizonte=1))
        self.assertEqual((r["categoria"], r["topes"]), ("conservador", []))

    def test_los_topes_se_acumulan_hacia_el_mas_estricto(self):
        r = pr.puntuar(cuestionario(5, horizonte=1, liquidez="alta", conocimiento="novato"))
        self.assertEqual((r["categoria"], r["topes"]), ("moderado", ["HORIZONTE_MENOR_3_ANIOS"]))


class ValidacionTest(unittest.TestCase):
    def test_un_cuestionario_valido_se_normaliza(self):
        self.assertEqual(pr.validar_cuestionario(cuestionario(3))["horizonte_anios"], 10)

    def test_respuestas_fuera_de_1_a_5_se_rechazan(self):
        for malo in (0, 6, "3", 2.5, None, True):
            datos = cuestionario(3)
            datos["objetivo"] = malo
            with self.assertRaises(ValueError, msg=repr(malo)):
                pr.validar_cuestionario(datos)

    def test_falta_un_campo(self):
        datos = cuestionario(3)
        del datos["reaccion_caida"]
        with self.assertRaises(ValueError):
            pr.validar_cuestionario(datos)

    def test_horizonte_liquidez_y_conocimiento_validos(self):
        for campo, malo in (("horizonte_anios", 0), ("horizonte_anios", 61), ("horizonte_anios", "10"),
                            ("necesidad_liquidez", "extrema"), ("conocimiento", "gurú")):
            datos = cuestionario(3)
            datos[campo] = malo
            with self.assertRaises(ValueError, msg=f"{campo}={malo}"):
                pr.validar_cuestionario(datos)

    def test_no_es_un_diccionario(self):
        with self.assertRaises(ValueError):
            pr.validar_cuestionario("hola")


class VigenciaTest(unittest.TestCase):
    ahora = datetime(2026, 12, 3, tzinfo=timezone.utc)

    def test_vigente_un_anio(self):
        self.assertEqual(pr.vigente_hasta(self.ahora), self.ahora + timedelta(days=365))

    def test_vencido_y_dias_para_vencer(self):
        manana = self.ahora + timedelta(days=1)
        self.assertFalse(pr.vencido(manana, self.ahora))
        self.assertTrue(pr.vencido(self.ahora, self.ahora))
        self.assertTrue(pr.vencido(None, self.ahora))
        self.assertEqual(pr.dias_para_vencer(self.ahora + timedelta(days=20), self.ahora), 20)
        self.assertIsNone(pr.dias_para_vencer(None, self.ahora))

    def test_aviso_de_renovacion_a_los_30_dias(self):
        self.assertTrue(pr.por_renovar(self.ahora + timedelta(days=30), self.ahora))
        self.assertFalse(pr.por_renovar(self.ahora + timedelta(days=31), self.ahora))
        self.assertFalse(pr.por_renovar(self.ahora - timedelta(days=1), self.ahora))  # ya vencido: no es "por" renovar


if __name__ == "__main__":
    unittest.main()
