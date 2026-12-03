"""Eventos corporativos (RF-02): validacion de la carga, regla de monitoreo que avisa a quien tiene el instrumento y ventana de
aviso configurable en la metodologia de limites. Logica pura, sin base de datos.

Desde backend/:  python -I tests/test_eventos.py
"""
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import catalogos, ingesta, monitoreo  # noqa: E402

AHORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
HOY = AHORA.date()
LIMITES = {"emisor_pct": 100, "sector_pct": 100, "divisa_extranjera_pct": 100, "caida_maxima_pct": -90, "avisos_vencimiento_dias": [30, 15, 3]}
MATRIZ = {"agresivo": {"nivel_maximo": 5, "renta_variable_max_pct": 100}}


def fila(**campos):
    base = {"simbolo": "aapl", "tipo": "accion", "evento": "dividendo", "fecha_ex": "2026-12-10", "monto": "0.25", "moneda": "usd"}
    base.update(campos)
    return [(1, {k: v for k, v in base.items() if v is not None})]   # igual que los lectores: lo vacio no llega


def validar(filas):
    return ingesta.validar("eventos", filas, AHORA)


class ValidacionDeLaCarga(unittest.TestCase):
    def test_un_dividendo_valido_se_normaliza(self):
        validas, errores = validar(fila())
        self.assertEqual(errores, [])
        (_, f), = validas
        self.assertEqual((f["simbolo"], f["moneda"], f["fecha_ex"], f["monto"]), ("AAPL", "USD", date(2026, 12, 10), Decimal("0.25")))

    def test_el_evento_puede_ser_futuro_pero_no_de_mas_de_un_anio_ni_de_hace_mas_de_cinco(self):
        self.assertEqual(validar(fila(fecha_ex="2027-11-30"))[1], [])
        self.assertEqual(validar(fila(fecha_ex="2022-12-05"))[1], [])
        for fuera in ("2027-12-10", "2021-01-01"):
            _, errores = validar(fila(fecha_ex=fuera))
            self.assertEqual([e["campo"] for e in errores], ["fecha_ex"], fuera)

    def test_cada_tipo_de_evento_exige_su_dato(self):
        _, e = validar(fila(monto=None))
        self.assertEqual([x["campo"] for x in e], ["monto"])
        _, e = validar(fila(evento="split", monto=None, moneda=None))
        self.assertEqual([x["campo"] for x in e], ["factor"])
        _, e = validar(fila(evento="otro", monto=None, moneda=None))
        self.assertEqual([x["campo"] for x in e], ["nota"])
        self.assertEqual(validar(fila(evento="split", monto=None, moneda=None, factor="2"))[1], [])
        self.assertEqual(validar(fila(evento="otro", monto=None, moneda=None, nota="Fusion anunciada"))[1], [])

    def test_valores_invalidos_se_reportan_todos_a_la_vez(self):
        _, errores = validar(fila(evento="canje", monto="-1", moneda="DOLAR"))
        self.assertEqual(sorted(e["campo"] for e in errores), ["evento", "moneda", "monto"])

    def test_el_mismo_evento_dos_veces_en_el_archivo_es_duplicado(self):
        _, errores = validar(fila() + [(2, dict(fila()[0][1]))])
        self.assertEqual(len(errores), 1)
        self.assertIn("duplicada", errores[0]["mensaje"])

    def test_el_tipo_de_carga_existe(self):
        self.assertIn("eventos", ingesta.TIPOS)


def accion(simbolo, valor=1000):
    return {"symbol": simbolo, "type": "accion", "currency": "USD", "value": valor}


def vista(*holdings):
    return {"holdings": list(holdings), "cash": 0, "portfolio_total": sum(h["value"] for h in holdings)}


def evento(simbolo="AAPL", evento="dividendo", dias=7, id_=1, tipo="accion"):
    return {"id": id_, "simbolo": simbolo, "tipo": tipo, "evento": evento, "fecha_ex": HOY + timedelta(days=dias), "monto": Decimal("0.25"),
            "moneda": "USD", "factor": Decimal("2") if evento == "split" else None, "nota": None}


def evaluar(v, eventos, limites=LIMITES):
    return [a for a in monitoreo.evaluar(v, {"categoria": "agresivo", "vigente_hasta": AHORA + timedelta(days=300)}, limites, MATRIZ, {}, HOY, AHORA,
                                         eventos=eventos) if a["regla"] == "EVENTO_CORPORATIVO"]


class ReglaDeMonitoreo(unittest.TestCase):
    def test_quien_tiene_el_instrumento_recibe_la_alerta_del_evento_proximo(self):
        (a,) = evaluar(vista(accion("AAPL")), [evento()])
        self.assertEqual((a["clave"], a["prioridad"], a["valor"], a["umbral"]), ("1", "baja", 7, 14))
        self.assertIn("AAPL", a["mensaje"])
        self.assertIn("dividendo", a["mensaje"])

    def test_un_split_pesa_mas_que_un_dividendo_porque_cambia_la_cantidad(self):
        (a,) = evaluar(vista(accion("AAPL")), [evento(evento="split")])
        self.assertEqual(a["prioridad"], "media")
        self.assertIn("2", a["mensaje"])

    def test_no_avisa_si_no_tiene_el_instrumento_si_ya_paso_o_si_esta_lejos(self):
        self.assertEqual(evaluar(vista(accion("KO")), [evento("AAPL")]), [])
        self.assertEqual(evaluar(vista(accion("AAPL")), [evento(dias=-1)]), [])
        self.assertEqual(evaluar(vista(accion("AAPL")), [evento(dias=15)]), [])
        self.assertEqual(len(evaluar(vista(accion("AAPL")), [evento(dias=14)])), 1)
        self.assertEqual(len(evaluar(vista(accion("AAPL")), [evento(dias=0)])), 1)

    def test_la_ventana_sale_de_la_metodologia_cuando_la_define(self):
        self.assertEqual(evaluar(vista(accion("AAPL")), [evento(dias=20)], {**LIMITES, "eventos_dias": 30})[0]["umbral"], 30)
        self.assertEqual(evaluar(vista(accion("AAPL")), [evento(dias=20)], {**LIMITES, "eventos_dias": 7}), [])

    def test_cada_evento_tiene_su_clave_y_sin_eventos_todo_sigue_igual(self):
        a = evaluar(vista(accion("AAPL")), [evento(id_=1), evento(id_=2, evento="split")])
        self.assertEqual(sorted(x["clave"] for x in a), ["1", "2"])
        self.assertEqual(monitoreo.evaluar(vista(accion("AAPL")), None, LIMITES, MATRIZ, {}, HOY, AHORA)[0]["regla"], "SIN_PERFIL")

    def test_un_bono_con_evento_se_empata_por_su_simbolo(self):
        h = {"symbol": "CETES28", "type": "bono", "lot_id": 9, "value": 1000, "maturity_date": "2027-06-01"}
        (a,) = evaluar(vista(h), [evento("CETES28", evento="otro", tipo="bono")])
        self.assertEqual(a["clave"], "1")


class VentanaConfigurable(unittest.TestCase):
    BASE = {"emisor_pct": 15, "sector_pct": 35, "divisa_extranjera_pct": 25, "caida_maxima_pct": -10, "avisos_vencimiento_dias": [30, 15, 3],
            "sla_horas": {"critica": 4, "alta": 24, "media": 72, "baja": 120}, "notificar_prioridades": ["critica"],
            "integraciones": {"ventana_horas": 24, "tasa_fallas_degradada_pct": 10, "tasa_fallas_caida_pct": 50}}

    def test_es_opcional_pero_si_viene_debe_ser_un_entero_positivo(self):
        catalogos.validar_parametros("limites", self.BASE)
        catalogos.validar_parametros("limites", {**self.BASE, "eventos_dias": 30})
        for malo in (0, -3, "7", 2.5, True):
            with self.assertRaises(ValueError, msg=str(malo)):
                catalogos.validar_parametros("limites", {**self.BASE, "eventos_dias": malo})


if __name__ == "__main__":
    unittest.main()
