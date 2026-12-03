"""Lectura y validacion de cargas (utils/ingesta): CSV y JSON, fila por fila, todos los errores a la vez y hash del contenido."""
import json
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import ingesta  # noqa: E402

D = Decimal
AHORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def csv_bytes(texto):
    return texto.encode("utf-8")


class HashTest(unittest.TestCase):
    def test_el_mismo_contenido_da_el_mismo_hash_y_otro_contenido_otro(self):
        self.assertEqual(ingesta.hash_contenido(b"abc"), ingesta.hash_contenido(b"abc"))
        self.assertNotEqual(ingesta.hash_contenido(b"abc"), ingesta.hash_contenido(b"abd"))
        self.assertEqual(len(ingesta.hash_contenido(b"abc")), 64)


class LeerCsvTest(unittest.TestCase):
    def test_lee_filas_con_coma_y_numera_desde_la_linea_del_archivo(self):
        r = ingesta.leer(csv_bytes("usuario,tipo\nbeto,deposito\ncarla,retiro\n"), "csv")
        self.assertEqual(r["errores"], [])
        self.assertEqual(r["total"], 2)
        self.assertEqual(r["filas"], [(2, {"usuario": "beto", "tipo": "deposito"}), (3, {"usuario": "carla", "tipo": "retiro"})])

    def test_detecta_punto_y_coma_tabulador_y_barra(self):
        for sep in (";", "\t", "|"):
            r = ingesta.leer(csv_bytes(f"usuario{sep}tipo\nbeto{sep}deposito\n"), "csv")
            self.assertEqual(r["filas"], [(2, {"usuario": "beto", "tipo": "deposito"})], repr(sep))

    def test_tolera_bom_mayusculas_en_el_encabezado_y_lineas_en_blanco(self):
        r = ingesta.leer("﻿Usuario,TIPO\n\nbeto,deposito\n\n".encode("utf-8"), "csv")
        self.assertEqual(r["filas"], [(3, {"usuario": "beto", "tipo": "deposito"})])

    def test_una_fila_con_columnas_de_mas_o_de_menos_se_reporta_y_las_demas_siguen(self):
        r = ingesta.leer(csv_bytes("a,b\n1,2\n1,2,3\n4,5\n"), "csv")
        self.assertEqual([n for n, _ in r["filas"]], [2, 4])
        self.assertEqual(r["errores"][0]["fila"], 3)
        self.assertEqual(r["total"], 3)

    def test_las_celdas_vacias_no_entran_a_la_fila(self):
        r = ingesta.leer(csv_bytes("a,b\n1,\n"), "csv")
        self.assertEqual(r["filas"], [(2, {"a": "1"})])

    def test_archivo_vacio_o_sin_filas_o_que_no_es_utf8(self):
        for contenido in (b"", b"\n\n", b"a,b\n", b"\xff\xfe\x00"):
            r = ingesta.leer(contenido, "csv")
            self.assertTrue(r["errores"] and r["errores"][0]["fila"] == 0, contenido)

    def test_demasiadas_filas(self):
        cuerpo = "a\n" + "1\n" * (ingesta.MAX_FILAS + 1)
        r = ingesta.leer(csv_bytes(cuerpo), "csv")
        self.assertIn("filas", r["errores"][0]["mensaje"])


class LeerJsonTest(unittest.TestCase):
    def test_arreglo_de_objetos_y_objeto_con_rows(self):
        for contenido in (b'[{"a": 1}, {"a": 2}]', b'{"rows": [{"a": 1}, {"a": 2}]}'):
            r = ingesta.leer(contenido, "json")
            self.assertEqual(r["errores"], [])
            self.assertEqual([n for n, _ in r["filas"]], [1, 2])

    def test_los_decimales_de_json_no_pasan_por_float(self):
        r = ingesta.leer(b'[{"monto": 0.1}]', "json")
        self.assertEqual(r["filas"][0][1]["monto"], D("0.1"))

    def test_json_invalido_no_arreglo_nan_y_fila_que_no_es_objeto(self):
        for contenido in (b"{no", b'"hola"', b'[{"a": NaN}]', b"[]"):
            r = ingesta.leer(contenido, "json")
            self.assertEqual(r["errores"][0]["fila"], 0, contenido)
        r = ingesta.leer(b'[{"a": 1}, 5]', "json")
        self.assertEqual((len(r["filas"]), r["errores"][0]["fila"]), (1, 2))

    def test_formato_desconocido(self):
        with self.assertRaises(ValueError):
            ingesta.leer(b"x", "xml")


class ValidarPreciosTest(unittest.TestCase):
    def validar(self, filas):
        return ingesta.validar("precios", filas, AHORA)

    def test_una_fila_valida_se_normaliza(self):
        validas, errores = self.validar([(2, {"fuente": "banxico", "codigo": "SF43936", "fecha": "2026-12-01", "valor": "10.25"})])
        self.assertEqual(errores, [])
        self.assertEqual(validas, [(2, {"fuente": "banxico", "codigo": "SF43936", "fecha": date(2026, 12, 1), "valor": D("10.25")})])

    def test_cada_campo_malo_se_reporta_con_fila_y_campo_y_todos_a_la_vez(self):
        validas, errores = self.validar([(2, {"fuente": "bolsa", "codigo": "SF43936", "fecha": "ayer", "valor": "-1"}),
                                         (3, {"fuente": "yahoo", "codigo": "AAPL", "fecha": "2026-12-01", "valor": "abc"})])
        self.assertEqual(validas, [])
        self.assertEqual({(e["fila"], e["campo"]) for e in errores}, {(2, "fuente"), (2, "fecha"), (2, "valor"), (3, "valor")})

    def test_falta_un_campo_obligatorio(self):
        _, errores = self.validar([(2, {"fuente": "banxico", "codigo": "SF43936", "fecha": "2026-12-01"})])
        self.assertEqual([(e["campo"], "obligatorio" in e["mensaje"]) for e in errores], [("valor", True)])

    def test_una_fecha_futura_se_rechaza(self):
        _, errores = self.validar([(2, {"fuente": "banxico", "codigo": "X", "fecha": "2026-12-10", "valor": "1"})])
        self.assertEqual(errores[0]["campo"], "fecha")

    def test_el_mismo_dato_dos_veces_en_el_archivo_se_rechaza_la_segunda(self):
        fila = {"fuente": "banxico", "codigo": "SF43936", "fecha": "2026-12-01", "valor": "10"}
        validas, errores = self.validar([(2, dict(fila)), (3, dict(fila))])
        self.assertEqual(len(validas), 1)
        self.assertEqual((errores[0]["fila"], "fila 2" in errores[0]["mensaje"]), (3, True))

    def test_numeros_no_finitos_y_columnas_de_mas_se_rechazan(self):
        _, errores = self.validar([(2, {"fuente": "banxico", "codigo": "X", "fecha": "2026-12-01", "valor": "NaN", "extra": "1"})])
        self.assertEqual({e["campo"] for e in errores}, {"valor", "extra"})


class ValidarMovimientosTest(unittest.TestCase):
    def validar(self, filas):
        return ingesta.validar("movimientos", filas, AHORA)

    def test_deposito_y_retiro_se_normalizan_con_fecha_utc(self):
        validas, errores = self.validar([(2, {"usuario": "beto", "fecha_hora": "2026-12-01", "tipo": "deposito", "monto_mxn": "5000"}),
                                         (3, {"usuario": "beto", "fecha_hora": "2026-12-02T10:30:00-06:00", "tipo": "retiro",
                                              "monto_mxn": "100.5", "nota": "SPEI"})])
        self.assertEqual(errores, [])
        self.assertEqual(validas[0][1]["fecha_hora"], datetime(2026, 12, 1, tzinfo=timezone.utc))
        self.assertEqual(validas[1][1]["fecha_hora"], datetime(2026, 12, 2, 16, 30, tzinfo=timezone.utc))
        self.assertEqual((validas[1][1]["monto_mxn"], validas[1][1]["nota"]), (D("100.5"), "SPEI"))

    def test_monto_cero_negativo_con_mas_de_dos_decimales_o_enorme(self):
        for monto in ("0", "-5", "10.123", "1000000000000"):
            _, errores = self.validar([(2, {"usuario": "beto", "fecha_hora": "2026-12-01", "tipo": "deposito", "monto_mxn": monto})])
            self.assertEqual([e["campo"] for e in errores], ["monto_mxn"], monto)

    def test_tipo_invalido_y_fecha_futura(self):
        _, errores = self.validar([(2, {"usuario": "beto", "fecha_hora": "2026-12-04", "tipo": "compra", "monto_mxn": "1"})])
        self.assertEqual({e["campo"] for e in errores}, {"tipo", "fecha_hora"})

    def test_dos_movimientos_iguales_en_el_archivo_son_duplicado(self):
        fila = {"usuario": "beto", "fecha_hora": "2026-12-01", "tipo": "deposito", "monto_mxn": "5000"}
        validas, errores = self.validar([(2, dict(fila)), (3, dict(fila))])
        self.assertEqual((len(validas), errores[0]["fila"]), (1, 3))


class ValidarPosicionesTest(unittest.TestCase):
    def validar(self, filas):
        return ingesta.validar("posiciones", filas, AHORA)

    def test_posicion_valida_acepta_cantidad_cero_y_costo_opcional(self):
        validas, errores = self.validar([(2, {"usuario": "beto", "simbolo": "aapl", "tipo": "accion", "cantidad": "0",
                                              "fecha_corte": "2026-12-01", "costo_mxn": "1500.25"})])
        self.assertEqual(errores, [])
        self.assertEqual((validas[0][1]["simbolo"], validas[0][1]["cantidad"], validas[0][1]["costo_mxn"]),
                         ("AAPL", D("0"), D("1500.25")))

    def test_cantidad_negativa_tipo_malo_y_misma_posicion_dos_veces(self):
        _, errores = self.validar([(2, {"usuario": "beto", "simbolo": "AAPL", "tipo": "futuro", "cantidad": "-1", "fecha_corte": "2026-12-01"})])
        self.assertEqual({e["campo"] for e in errores}, {"tipo", "cantidad"})
        fila = {"usuario": "beto", "simbolo": "AAPL", "tipo": "accion", "cantidad": "1", "fecha_corte": "2026-12-01"}
        validas, errores = self.validar([(2, dict(fila)), (3, {**fila, "cantidad": "2"})])
        self.assertEqual((len(validas), errores[0]["fila"]), (1, 3))


class ErroresTest(unittest.TestCase):
    def test_se_guardan_a_lo_mas_500_pero_se_cuentan_todos(self):
        filas = [(n, {"fuente": "x"}) for n in range(2, 2 + 400)]  # 400 filas con varios errores cada una
        _, errores = ingesta.validar("precios", filas, AHORA)
        recortados, total = ingesta.recortar_errores(errores)
        self.assertEqual((len(recortados), total), (ingesta.MAX_ERRORES, len(errores)))

    def test_tipo_de_carga_desconocido(self):
        with self.assertRaises(ValueError):
            ingesta.validar("pedidos", [], AHORA)


BASES = {
    "precios": {"fuente": "banxico", "codigo": "SF1", "fecha": "2026-12-01", "valor": "10.5"},
    "movimientos": {"usuario": "beto", "fecha_hora": "2026-12-01T10:00:00", "tipo": "deposito", "monto_mxn": "100.50", "nota": "ok"},
    "posiciones": {"usuario": "beto", "simbolo": "KO", "tipo": "accion", "cantidad": "1.5", "fecha_corte": "2026-12-01", "costo_mxn": "10.50"},
    "eventos": {"simbolo": "AAPL", "tipo": "accion", "evento": "dividendo", "fecha_ex": "2026-12-10", "monto": "0.25", "moneda": "USD",
                "factor": "2", "nota": "n"},
}


def validar_uno(clase, /, **cambios):
    """(fila normalizada o None, errores) de la fila base del tipo con esos cambios; un valor None quita el campo."""
    cruda = {k: v for k, v in {**BASES[clase], **cambios}.items() if v is not None}
    validas, errores = ingesta.validar(clase, [(2, cruda)], AHORA)
    return (validas[0][1] if validas else None), errores


class EsquemasFronterasTest(unittest.TestCase):
    def test_las_filas_base_son_validas(self):
        for tipo in BASES:
            self.assertEqual(validar_uno(tipo)[1], [], tipo)

    def test_cada_campo_obligatorio_se_exige_y_cada_opcional_no(self):
        obligatorios = {"precios": {"fuente", "codigo", "fecha", "valor"}, "movimientos": {"usuario", "fecha_hora", "tipo", "monto_mxn"},
                        "posiciones": {"usuario", "simbolo", "tipo", "cantidad", "fecha_corte"}, "eventos": {"simbolo", "tipo", "evento", "fecha_ex"}}
        for tipo, base in BASES.items():
            self.assertEqual(set(base), set(ingesta.ESQUEMAS[tipo]["campos"]), tipo)
            for campo in base:
                _, errores = validar_uno(tipo, **{campo: None})
                faltan = [e for e in errores if e["campo"] == campo and e["mensaje"] == "Campo obligatorio"]
                self.assertEqual(bool(faltan), campo in obligatorios[tipo], f"{tipo}.{campo}")

    def test_los_textos_aceptan_su_maximo_y_rechazan_uno_mas(self):
        for tipo, campo, maximo in (("precios", "codigo", 30), ("movimientos", "usuario", 50), ("movimientos", "nota", 200),
                                    ("posiciones", "usuario", 50), ("posiciones", "simbolo", 20), ("eventos", "simbolo", 20),
                                    ("eventos", "nota", 200)):
            self.assertEqual(validar_uno(tipo, **{campo: "x" * maximo})[1], [], f"{tipo}.{campo}")
            self.assertTrue(validar_uno(tipo, **{campo: "x" * (maximo + 1)})[1], f"{tipo}.{campo}")
            self.assertTrue(validar_uno(tipo, **{campo: "   "})[1], f"{tipo}.{campo} en blanco")

    def test_el_texto_conserva_mayusculas_salvo_el_simbolo(self):
        self.assertEqual(validar_uno("precios", codigo="sfAb")[0]["codigo"], "sfAb")
        self.assertEqual(validar_uno("posiciones", usuario="Beto", simbolo="ko")[0]["usuario"], "Beto")
        self.assertEqual(validar_uno("posiciones", simbolo="ko")[0]["simbolo"], "KO")
        self.assertEqual(validar_uno("eventos", simbolo="aapl")[0]["simbolo"], "AAPL")

    def test_los_decimales_y_limites_numericos(self):
        casos = [("posiciones", "cantidad", "1.123456", "1.1234567"), ("posiciones", "costo_mxn", "1.12", "1.123"),
                 ("movimientos", "monto_mxn", "100.5", "100.505"), ("eventos", "monto", "0.123456", "0.1234567"),
                 ("eventos", "factor", "999.999999", "1000"), ("eventos", "factor", "1.123456", "1.1234567")]
        for tipo, campo, bueno, malo in casos:
            self.assertEqual(validar_uno(tipo, **{campo: bueno})[1], [], f"{tipo}.{campo}={bueno}")
            self.assertTrue(validar_uno(tipo, **{campo: malo})[1], f"{tipo}.{campo}={malo}")
        self.assertEqual(validar_uno("posiciones", cantidad="0", costo_mxn="0")[1], [])
        self.assertTrue(validar_uno("posiciones", cantidad="-1")[1])
        self.assertTrue(validar_uno("precios", valor="0")[1])
        self.assertTrue(validar_uno("eventos", factor="0")[1])
        self.assertTrue(validar_uno("eventos", monto="-1")[1])
        self.assertTrue(validar_uno("movimientos", monto_mxn="0")[1])

    def test_la_fecha_de_hoy_vale_y_la_de_manana_no(self):
        self.assertEqual(validar_uno("precios", fecha="2026-12-03")[1], [])
        self.assertTrue(validar_uno("precios", fecha="2026-12-04")[1])
        self.assertEqual(validar_uno("movimientos", fecha_hora="2026-12-03T12:00:00")[1], [])
        self.assertTrue(validar_uno("movimientos", fecha_hora="2026-12-03T12:00:01")[1])

    def test_la_fecha_ex_acepta_un_anio_adelante_y_cinco_atras_exactos(self):
        hoy = AHORA.date()
        for dias, valida in ((365, True), (366, False), (-5 * 365, True), (-5 * 365 - 1, False)):
            fecha = (hoy + timedelta(days=dias)).isoformat()
            self.assertEqual(validar_uno("eventos", fecha_ex=fecha)[1] == [], valida, f"{dias} dias")


class LimitesDeArchivoTest(unittest.TestCase):
    def test_exactamente_el_maximo_de_filas_se_acepta_y_una_mas_no(self):
        for formato, hacer in (("csv", lambda n: "usuario\n" + "beto\n" * n), ("json", lambda n: json.dumps([{"usuario": "beto"}] * n))):
            ok = ingesta.leer(hacer(ingesta.MAX_FILAS).encode(), formato)
            self.assertEqual((ok["errores"], ok["total"]), ([], ingesta.MAX_FILAS), formato)
            de_mas = ingesta.leer(hacer(ingesta.MAX_FILAS + 1).encode(), formato)
            self.assertEqual([(e["fila"], "excede" in e["mensaje"]) for e in de_mas["errores"]], [(0, True)], formato)

    def test_un_csv_mal_formado_da_un_solo_error_y_un_json_invalido_no_cuenta_filas(self):
        r = ingesta.leer(("usuario\n" + "a" * 200000 + "\n").encode(), "csv")
        self.assertEqual(len(r["errores"]), 1)
        self.assertIn("mal formado", r["errores"][0]["mensaje"])
        invalido = ingesta.leer(b"{no es json", "json")
        self.assertEqual((invalido["total"], len(invalido["errores"])), (0, 1))

    def test_el_json_descarta_los_valores_nulos_y_vacios_pero_no_los_demas(self):
        r = ingesta.leer(json.dumps([{"a": None, "b": "", "c": "x", "d": 0}]).encode(), "json")
        self.assertEqual(r["filas"], [(1, {"c": "x", "d": 0})])

    def test_los_errores_guardados_se_recortan_al_maximo_y_el_mensaje_tambien(self):
        guardados, total = ingesta.recortar_errores([{"x": i} for i in range(ingesta.MAX_ERRORES + 1)])
        self.assertEqual((len(guardados), total), (ingesta.MAX_ERRORES, ingesta.MAX_ERRORES + 1))
        self.assertEqual(len(ingesta._error(1, "c", "m" * 1000)["mensaje"]), ingesta.MAX_MENSAJE)


if __name__ == "__main__":
    unittest.main()
