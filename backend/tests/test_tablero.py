"""Tablero por rol (RF-08, criterio 7): semaforo, filtros, totales, pendientes y filas exportables. Logica pura, sin base de datos.

Desde backend/:  python -I tests/test_tablero.py
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import tablero  # noqa: E402

AHORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
CORTE_OK = {"patrimonio_mxn": 100000.0, "fecha_corte": "2026-12-02", "calidad": "completo"}
CORTE_PARCIAL = {**CORTE_OK, "calidad": "parcial"}
SIN_DIFERENCIAS = {"estado": "conciliada"}
CON_DIFERENCIAS = {"estado": "con_diferencias"}


def perfil(dias):
    return {"categoria": "moderado", "vigente_hasta": AHORA + timedelta(days=dias)}


def alerta(prioridad="media", vence_en_horas=24):
    return {"prioridad": prioridad, "atendida_en": None, "vence_sla_en": AHORA + timedelta(hours=vence_en_horas)}


def resumen(*alertas):
    return tablero.resumen_alertas(list(alertas), AHORA)


SIN_ALERTAS = resumen()
VIGENTE = tablero.estado_perfil(perfil(200), AHORA)


def cliente(usuario="beto", consultor="ana"):
    return {"username": usuario, "name": usuario.title(), "consultant": consultor}


class EstadoPerfil(unittest.TestCase):
    def test_sin_perfil(self):
        self.assertEqual(tablero.estado_perfil(None, AHORA), {"estado": "sin_perfil", "categoria": None, "dias_para_vencer": None})

    def test_vigente_por_vencer_y_vencido(self):
        self.assertEqual(tablero.estado_perfil(perfil(200), AHORA)["estado"], "vigente")
        self.assertEqual(tablero.estado_perfil(perfil(30), AHORA)["estado"], "por_vencer")
        self.assertEqual(tablero.estado_perfil(perfil(-1), AHORA)["estado"], "vencido")
        self.assertEqual(tablero.estado_perfil(perfil(30), AHORA)["dias_para_vencer"], 30)


class ResumenAlertas(unittest.TestCase):
    def test_cuenta_por_prioridad_y_plazos_vencidos(self):
        r = resumen(alerta("critica"), alerta("alta", vence_en_horas=-1), alerta("media"))
        self.assertEqual(r["abiertas"], 3)
        self.assertEqual(r["por_prioridad"], {"critica": 1, "alta": 1, "media": 1, "baja": 0})
        self.assertEqual(r["vencidas_sla"], 1)

    def test_sin_alertas(self):
        self.assertEqual(SIN_ALERTAS, {"abiertas": 0, "por_prioridad": {"critica": 0, "alta": 0, "media": 0, "baja": 0}, "vencidas_sla": 0})


class Semaforo(unittest.TestCase):
    def color(self, alertas=SIN_ALERTAS, perfil_=VIGENTE, conciliacion=SIN_DIFERENCIAS, corte=CORTE_OK):
        return tablero.semaforo(alertas, perfil_, conciliacion, corte)

    def test_verde_cuando_nada_esta_pendiente(self):
        self.assertEqual(self.color(), ("verde", []))

    def test_rojo_por_alerta_critica_plazo_vencido_o_diferencia(self):
        self.assertEqual(self.color(alertas=resumen(alerta("critica"))), ("rojo", ["ALERTAS_CRITICAS"]))
        self.assertEqual(self.color(alertas=resumen(alerta("baja", vence_en_horas=-5))), ("rojo", ["PLAZO_VENCIDO", "ALERTAS_ABIERTAS"]))
        self.assertEqual(self.color(conciliacion=CON_DIFERENCIAS), ("rojo", ["DIFERENCIA_DE_CONCILIACION"]))

    def test_amarillo_por_perfil_alertas_o_corte(self):
        self.assertEqual(self.color(perfil_=tablero.estado_perfil(None, AHORA)), ("amarillo", ["SIN_PERFIL"]))
        self.assertEqual(self.color(perfil_=tablero.estado_perfil(perfil(-3), AHORA)), ("amarillo", ["PERFIL_VENCIDO"]))
        self.assertEqual(self.color(perfil_=tablero.estado_perfil(perfil(10), AHORA)), ("amarillo", ["PERFIL_POR_VENCER"]))
        self.assertEqual(self.color(alertas=resumen(alerta("alta"))), ("amarillo", ["ALERTAS_ABIERTAS"]))
        self.assertEqual(self.color(corte=None), ("amarillo", ["SIN_CORTE"]))
        self.assertEqual(self.color(corte=CORTE_PARCIAL), ("amarillo", ["CORTE_PARCIAL"]))

    def test_rojo_manda_sobre_amarillo_y_conserva_todos_los_motivos(self):
        color, motivos = self.color(alertas=resumen(alerta("critica")), perfil_=tablero.estado_perfil(None, AHORA), corte=None)
        self.assertEqual(color, "rojo")
        self.assertEqual(motivos, ["ALERTAS_CRITICAS", "SIN_PERFIL", "SIN_CORTE"])


class FilaYOrden(unittest.TestCase):
    def fila(self, usuario, alertas=(), conciliacion=SIN_DIFERENCIAS, corte=CORTE_OK, perfil_=perfil(200)):
        return tablero.fila_cliente(cliente(usuario), corte, list(alertas), perfil_, conciliacion, AHORA)

    def test_la_fila_lleva_valores_y_fecha_de_corte_del_cliente(self):
        f = self.fila("beto")
        self.assertEqual((f["usuario"], f["nombre"], f["consultor"], f["patrimonio_mxn"], f["fecha_corte"], f["calidad_corte"]),
                         ("beto", "Beto", "ana", 100000.0, "2026-12-02", "completo"))
        self.assertEqual((f["semaforo"], f["conciliacion"], f["perfil"]["estado"]), ("verde", "conciliada", "vigente"))

    def test_sin_corte_no_inventa_patrimonio_ni_fecha(self):
        f = self.fila("beto", corte=None)
        self.assertEqual((f["patrimonio_mxn"], f["fecha_corte"], f["calidad_corte"]), (None, None, None))

    def test_ordena_rojo_primero_y_por_patrimonio_dentro_del_color(self):
        verde = self.fila("v")
        rojo_chico = self.fila("a", conciliacion=CON_DIFERENCIAS, corte={**CORTE_OK, "patrimonio_mxn": 10.0})
        rojo_grande = self.fila("b", conciliacion=CON_DIFERENCIAS, corte={**CORTE_OK, "patrimonio_mxn": 500.0})
        amarillo = self.fila("c", perfil_=None)
        self.assertEqual([f["usuario"] for f in tablero.ordenar([verde, rojo_chico, amarillo, rojo_grande])], ["b", "a", "c", "v"])

    def test_filtra_por_semaforo_y_perfil_y_rechaza_valores_desconocidos(self):
        filas = [self.fila("v"), self.fila("c", perfil_=None), self.fila("r", conciliacion=CON_DIFERENCIAS)]
        self.assertEqual([f["usuario"] for f in tablero.filtrar(filas, estado="rojo")], ["r"])
        self.assertEqual([f["usuario"] for f in tablero.filtrar(filas, perfil="sin_perfil")], ["c"])
        self.assertEqual(len(tablero.filtrar(filas)), 3)
        with self.assertRaises(ValueError):
            tablero.filtrar(filas, estado="azul")
        with self.assertRaises(ValueError):
            tablero.filtrar(filas, perfil="raro")

    def test_totales(self):
        filas = [self.fila("v"), self.fila("c", perfil_=None, corte=None),
                 self.fila("r", alertas=[alerta("critica"), alerta("baja", vence_en_horas=-1)])]
        t = tablero.totales(filas)
        self.assertEqual(t["clientes"], 3)
        self.assertEqual(t["por_semaforo"], {"rojo": 1, "amarillo": 1, "verde": 1})
        self.assertEqual(t["patrimonio_mxn"], 200000.0)
        self.assertEqual((t["sin_corte"], t["alertas_abiertas"], t["alertas_criticas"], t["alertas_vencidas_sla"], t["perfiles_por_atender"]),
                         (1, 2, 1, 1, 1))

    def test_totales_de_nadie_son_cero(self):
        t = tablero.totales([])
        self.assertEqual((t["clientes"], t["patrimonio_mxn"], t["por_semaforo"]), (0, 0, {"rojo": 0, "amarillo": 0, "verde": 0}))


class Pendientes(unittest.TestCase):
    def codigos(self, perfil_, alertas=SIN_ALERTAS, conciliacion=SIN_DIFERENCIAS, corte=CORTE_OK):
        return [p["codigo"] for p in tablero.pendientes_cliente(tablero.estado_perfil(perfil_, AHORA), alertas, conciliacion, corte)]

    def test_nada_pendiente(self):
        self.assertEqual(self.codigos(perfil(200)), [])

    def test_en_orden_de_urgencia_y_con_destino(self):
        pendientes = tablero.pendientes_cliente(tablero.estado_perfil(None, AHORA), resumen(alerta("critica")), CON_DIFERENCIAS, None)
        self.assertEqual([p["codigo"] for p in pendientes], ["SIN_PERFIL", "ALERTAS_ABIERTAS", "DIFERENCIA_DE_CONCILIACION", "SIN_CORTE"])
        self.assertEqual([p["destino"] for p in pendientes], ["perfil", "monitoreo", None, "rendimiento"])
        self.assertIn("1 crítica", pendientes[1]["mensaje"])

    def test_perfil_vencido_y_por_vencer(self):
        self.assertEqual(self.codigos(perfil(-1)), ["PERFIL_VENCIDO"])
        self.assertEqual(self.codigos(perfil(12)), ["PERFIL_POR_VENCER"])


class Exportacion(unittest.TestCase):
    def test_registros_planos_con_fecha_de_corte_y_columnas_declaradas(self):
        f = tablero.fila_cliente(cliente("beto"), CORTE_OK, [alerta("critica")], perfil(200), SIN_DIFERENCIAS, AHORA)
        (registro,) = tablero.filas_exportables([f], "2026-12-03")
        self.assertEqual(list(registro), tablero.COLUMNAS_EXPORTACION)
        self.assertEqual((registro["fecha_corte_tablero"], registro["fecha_corte_cliente"], registro["alertas_criticas"], registro["semaforo"]),
                         ("2026-12-03", "2026-12-02", 1, "rojo"))
        self.assertEqual(registro["motivos"], "ALERTAS_CRITICAS")


class OrdenFronteraTest(unittest.TestCase):
    def test_un_patrimonio_ausente_va_despues_de_uno_positivo_aunque_sea_menor_a_uno(self):
        rojo = tablero.SEMAFOROS[0]
        filas = [{"semaforo": rojo, "patrimonio_mxn": None, "usuario": "a"}, {"semaforo": rojo, "patrimonio_mxn": 0.5, "usuario": "b"}]
        self.assertEqual([f["usuario"] for f in tablero.ordenar(filas)], ["b", "a"])


if __name__ == "__main__":
    unittest.main()
