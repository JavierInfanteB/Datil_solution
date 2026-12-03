"""Conciliacion (utils/conciliacion): libro de transacciones vs posiciones guardadas, posiciones vs custodio y efectivo."""
import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import conciliacion  # noqa: E402

D = Decimal


def tx(usuario, simbolo, lado, cantidad, n=0):
    return {"id": n, "usuario": usuario, "simbolo": simbolo, "lado": lado, "cantidad": D(str(cantidad))}


def tipos(excepciones):
    return sorted((e["usuario"], e["simbolo"], e["tipo"]) for e in excepciones)


class PosicionesEsperadasTest(unittest.TestCase):
    def test_compras_menos_ventas_por_cliente_y_simbolo(self):
        esperadas = conciliacion.posiciones_esperadas([
            tx("beto", "AAPL", "compra", 10, 1), tx("beto", "AAPL", "compra", 5, 2), tx("beto", "AAPL", "venta", 4, 3),
            tx("beto", "KO", "compra", 2, 4), tx("carla", "AAPL", "compra", 7, 5)])
        self.assertEqual({k: v["cantidad"] for k, v in esperadas.items()},
                         {("beto", "AAPL"): D("11"), ("beto", "KO"): D("2"), ("carla", "AAPL"): D("7")})

    def test_vender_mas_de_lo_comprado_marca_saldo_negativo(self):
        esperadas = conciliacion.posiciones_esperadas([tx("beto", "AAPL", "compra", 1, 1), tx("beto", "AAPL", "venta", 3, 2)])
        self.assertEqual((esperadas[("beto", "AAPL")]["cantidad"], esperadas[("beto", "AAPL")]["negativa"]), (D("-2"), True))

    def test_el_orden_de_llegada_no_cambia_la_cantidad_final(self):
        a = conciliacion.posiciones_esperadas([tx("beto", "AAPL", "venta", 3, 2), tx("beto", "AAPL", "compra", 5, 1)])
        self.assertEqual(a[("beto", "AAPL")]["cantidad"], D("2"))


class CompararLibroTest(unittest.TestCase):
    def comparar(self, transacciones, guardadas):
        return conciliacion.comparar_libro(conciliacion.posiciones_esperadas(transacciones), guardadas)

    def test_todo_cuadra(self):
        r = self.comparar([tx("beto", "AAPL", "compra", 10)], {("beto", "AAPL"): D("10")})
        self.assertEqual(r["excepciones"], [])
        self.assertEqual((r["revisadas"], r["coinciden"]), (1, 1))

    def test_cantidad_distinta(self):
        r = self.comparar([tx("beto", "AAPL", "compra", 10)], {("beto", "AAPL"): D("9")})
        self.assertEqual(tipos(r["excepciones"]), [("beto", "AAPL", "DESCUADRE_CANTIDAD")])
        self.assertEqual((r["excepciones"][0]["esperado"], r["excepciones"][0]["encontrado"]), (D("10"), D("9")))

    def test_el_historial_dice_que_hay_posicion_y_no_existe(self):
        r = self.comparar([tx("beto", "AAPL", "compra", 10)], {})
        self.assertEqual(tipos(r["excepciones"]), [("beto", "AAPL", "POSICION_FALTANTE")])

    def test_posicion_sin_ninguna_transaccion_que_la_respalde(self):
        r = self.comparar([], {("beto", "AAPL"): D("3")})
        self.assertEqual(tipos(r["excepciones"]), [("beto", "AAPL", "POSICION_HUERFANA")])

    def test_saldo_negativo_en_el_historial(self):
        r = self.comparar([tx("beto", "AAPL", "compra", 1, 1), tx("beto", "AAPL", "venta", 3, 2)], {})
        self.assertEqual(tipos(r["excepciones"]), [("beto", "AAPL", "SALDO_NEGATIVO")])

    def test_una_posicion_vendida_por_completo_no_debe_existir_y_no_es_excepcion(self):
        r = self.comparar([tx("beto", "AAPL", "compra", 5, 1), tx("beto", "AAPL", "venta", 5, 2)], {})
        self.assertEqual(r["excepciones"], [])

    def test_las_diferencias_de_redondeo_menores_a_un_millonesimo_se_toleran(self):
        r = self.comparar([tx("beto", "AAPL", "compra", "1.0000004")], {("beto", "AAPL"): D("1")})
        self.assertEqual(r["excepciones"], [])

    def test_resumen_cuenta_las_revisadas_las_que_coinciden_y_las_criticas(self):
        r = self.comparar([tx("beto", "AAPL", "compra", 10), tx("beto", "KO", "compra", 2), tx("carla", "AAPL", "compra", 7)],
                          {("beto", "AAPL"): D("10"), ("beto", "KO"): D("1"), ("carla", "AAPL"): D("7")})
        self.assertEqual((r["revisadas"], r["coinciden"], len(r["excepciones"]), r["criticas"]), (3, 2, 1, 1))


class CompararCustodioTest(unittest.TestCase):
    def comparar(self, propias, externas):
        return conciliacion.comparar_custodio(propias, externas)

    def test_cuadran(self):
        r = self.comparar({("beto", "AAPL", "accion"): D("10")}, {("beto", "AAPL", "accion"): D("10")})
        self.assertEqual((r["excepciones"], r["revisadas"], r["coinciden"]), ([], 1, 1))

    def test_el_custodio_dice_otra_cantidad(self):
        r = self.comparar({("beto", "AAPL", "accion"): D("10")}, {("beto", "AAPL", "accion"): D("12")})
        self.assertEqual(tipos(r["excepciones"]), [("beto", "AAPL", "CUSTODIO_DIFIERE")])

    def test_solo_en_el_custodio_y_solo_en_datil(self):
        r = self.comparar({("beto", "KO", "accion"): D("5")}, {("beto", "AAPL", "accion"): D("1")})
        self.assertEqual(tipos(r["excepciones"]), [("beto", "AAPL", "SOLO_EN_CUSTODIO"), ("beto", "KO", "SOLO_EN_DATIL")])

    def test_una_posicion_en_cero_de_un_lado_equivale_a_no_tenerla(self):
        r = self.comparar({("beto", "AAPL", "accion"): D("0")}, {})
        self.assertEqual(r["excepciones"], [])

    def test_acciones_y_bonos_con_el_mismo_simbolo_no_se_mezclan(self):
        r = self.comparar({("beto", "X", "accion"): D("1")}, {("beto", "X", "bono"): D("1")})
        self.assertEqual(len(r["excepciones"]), 2)


class CompararEfectivoTest(unittest.TestCase):
    def test_solo_las_diferencias_distintas_de_cero_son_excepcion(self):
        filas = [{"usuario": "beto", "efectivo_mxn": D("100.00"), "suma_movimientos": D("100.00"), "diferencia": D("0.00")},
                 {"usuario": "carla", "efectivo_mxn": D("90.00"), "suma_movimientos": D("100.00"), "diferencia": D("-10.00")}]
        r = conciliacion.comparar_efectivo(filas)
        self.assertEqual((r["revisadas"], r["coinciden"], tipos(r["excepciones"])), (2, 1, [("carla", "MXN", "DESCUADRE_EFECTIVO")]))
        self.assertEqual((r["excepciones"][0]["esperado"], r["excepciones"][0]["encontrado"]), (D("100.00"), D("90.00")))


class OrdenYSeveridadTest(unittest.TestCase):
    def test_las_excepciones_salen_ordenadas_y_todas_son_criticas_por_ahora(self):
        r = conciliacion.comparar_libro(conciliacion.posiciones_esperadas([tx("zoe", "A", "compra", 1), tx("ana", "B", "compra", 1)]), {})
        self.assertEqual([e["usuario"] for e in r["excepciones"]], ["ana", "zoe"])
        self.assertEqual({e["severidad"] for e in r["excepciones"]}, {"critica"})
        self.assertTrue(all(e["mensaje"] for e in r["excepciones"]))


class EstadoPublicacionTest(unittest.TestCase):
    def test_sin_corrida_no_esta_conciliado(self):
        self.assertEqual(conciliacion.estado_publicacion(None, 0), {"estado": "sin_conciliar", "ejecutada_en": None, "criticas": 0})

    def test_con_criticas_en_la_ultima_corrida_hay_diferencias_y_sin_ellas_esta_conciliado(self):
        self.assertEqual(conciliacion.estado_publicacion("2026-12-03", 2), {"estado": "con_diferencias", "ejecutada_en": "2026-12-03", "criticas": 2})
        self.assertEqual(conciliacion.estado_publicacion("2026-12-03", 0)["estado"], "conciliada")


if __name__ == "__main__":
    unittest.main()
