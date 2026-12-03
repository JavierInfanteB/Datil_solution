"""Exportacion segura (utils/exportacion): CSV sin inyeccion de formulas, JSON y huella del contenido (RF-11)."""
import csv
import io
import json
import os
import sys
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import exportacion  # noqa: E402

COLUMNAS = ["id", "accion", "despues"]


def leer(texto):
    return list(csv.reader(io.StringIO(texto, newline="")))


class NeutralizarTest(unittest.TestCase):
    def test_los_textos_que_una_hoja_de_calculo_ejecutaria_se_vuelven_texto(self):
        for peligroso in ("=1+1", "+cmd|' /C calc'!A0", "-2+3", "@SUM(A1)", "\t=1", "\r=1", "=HYPERLINK(\"http://x\")"):
            self.assertEqual(exportacion.neutralizar(peligroso), "'" + peligroso, peligroso)

    def test_lo_demas_queda_igual(self):
        for normal in ("login", "usuario ana", "1+1", "", "a=b"):
            self.assertEqual(exportacion.neutralizar(normal), normal)

    def test_los_numeros_no_se_tocan_aunque_sean_negativos(self):
        self.assertEqual([exportacion.neutralizar(v) for v in (-5, Decimal("-1.5"), 3.2)], [-5, Decimal("-1.5"), 3.2])


class CsvTest(unittest.TestCase):
    def test_encabezado_filas_y_vacios(self):
        texto = exportacion.a_csv([{"id": 1, "accion": "login", "despues": None}], COLUMNAS)
        self.assertEqual(leer(texto), [["id", "accion", "despues"], ["1", "login", ""]])

    def test_los_diccionarios_y_listas_salen_como_json_compacto_y_fechas_en_iso(self):
        fila = {"id": 2, "accion": datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc), "despues": {"b": [1, 2], "a": date(2026, 1, 2)}}
        r = leer(exportacion.a_csv([fila], COLUMNAS))[1]
        self.assertEqual(r[1], "2026-12-03T12:00:00+00:00")
        self.assertEqual(json.loads(r[2]), {"a": "2026-01-02", "b": [1, 2]})

    def test_una_celda_con_formula_queda_neutralizada_incluso_dentro_de_comillas_y_comas(self):
        texto = exportacion.a_csv([{"id": 3, "accion": "=cmd()", "despues": 'dijo "hola", y siguió'}], COLUMNAS)
        r = leer(texto)[1]
        self.assertEqual((r[1], r[2]), ("'=cmd()", 'dijo "hola", y siguió'))

    def test_el_encabezado_tambien_se_neutraliza_y_las_columnas_ausentes_salen_vacias(self):
        self.assertEqual(leer(exportacion.a_csv([{"a": 1}], ["=mal", "a"]))[0][0], "'=mal")
        self.assertEqual(leer(exportacion.a_csv([{}], ["a"]))[1], [""])


class JsonYHuellaTest(unittest.TestCase):
    def test_json_con_decimales_y_fechas_serializables(self):
        datos = json.loads(exportacion.a_json([{"id": 1, "monto": Decimal("1.50"), "dia": date(2026, 1, 2)}]))
        self.assertEqual(datos, [{"id": 1, "monto": "1.50", "dia": "2026-01-02"}])

    def test_la_huella_cambia_con_cualquier_cambio_y_es_estable(self):
        a = exportacion.a_csv([{"id": 1, "accion": "x", "despues": None}], COLUMNAS)
        b = exportacion.a_csv([{"id": 1, "accion": "y", "despues": None}], COLUMNAS)
        self.assertEqual(exportacion.huella(a.encode()), exportacion.huella(a.encode()))
        self.assertNotEqual(exportacion.huella(a.encode()), exportacion.huella(b.encode()))
        self.assertEqual(len(exportacion.huella(b"")), 64)


class NombreTest(unittest.TestCase):
    def test_nombre_con_fecha_y_extension_sin_caracteres_raros(self):
        ahora = datetime(2026, 12, 3, 9, 5, 7, tzinfo=timezone.utc)
        self.assertEqual(exportacion.nombre_archivo("auditoria", ahora, "csv"), "auditoria-20261203T090507Z.csv")


if __name__ == "__main__":
    unittest.main()
