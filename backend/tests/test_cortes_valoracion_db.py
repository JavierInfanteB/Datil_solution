"""Esquema de metodologias versionadas y cortes de valoracion (migracion 130, RF-04 y RF-12).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`). Variables: TEST_DB_HOST, TEST_DB_PORT,
POSTGRES_USER y POSTGRES_PASSWORD (propietario). Desde backend/:  python -I tests/test_cortes_valoracion_db.py
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"


def conectar(usuario, clave):
    return psycopg.connect(
        host=os.environ.get("TEST_DB_HOST", "localhost"), port=os.environ.get("TEST_DB_PORT", "5432"),
        dbname=os.environ["TEST_DB_NAME"], user=usuario, password=clave,
        options="-c search_path=datil,public -c timezone=UTC", autocommit=True, row_factory=dict_row)


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class CortesValoracionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATIL_APP_PASSWORD"], os.environ["DATIL_READONLY_PASSWORD"] = APP_PASSWORD, RO_PASSWORD
        cls.dueno = conectar(os.environ.get("POSTGRES_USER", "datil_owner"), os.environ.get("POSTGRES_PASSWORD", ""))
        cls.dueno.execute("DROP SCHEMA IF EXISTS datil CASCADE")
        run_migrations.apply_schema(cls.dueno)
        cls.app = conectar("datil_app", APP_PASSWORD)
        cls.cliente_id = cls.dueno.execute(
            "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol) VALUES ('beto', 'Beto', 'x', 'usuario') RETURNING id"
        ).fetchone()["id"]
        cls.val_id = cls.dueno.execute(
            "SELECT id FROM metodologias WHERE clave = 'valoracion' AND vigente_hasta IS NULL").fetchone()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls.dueno.close()

    def nuevo_corte(self, conexion, dia):
        return conexion.execute(
            "INSERT INTO cortes_valoracion (usuario_id, fecha_corte, metodologia_id, patrimonio_mxn, efectivo_mxn, invertido_mxn, calidad)"
            " VALUES (%s, %s, %s, 150000, 50000, 100000, 'completa') RETURNING id",
            (self.cliente_id, dia, self.val_id)).fetchone()["id"]

    # --- catalogo de metodologias (RF-12)
    def test_cada_clave_tiene_una_sola_metodologia_vigente_y_estan_valoracion_y_rendimiento(self):
        filas = self.dueno.execute(
            "SELECT clave, count(*) AS n FROM metodologias WHERE vigente_hasta IS NULL GROUP BY clave").fetchall()
        vigentes = {f["clave"]: f["n"] for f in filas}
        self.assertTrue({"valoracion", "rendimiento"} <= set(vigentes))
        self.assertEqual(set(vigentes.values()), {1})

    def test_no_puede_haber_dos_vigentes_de_la_misma_clave(self):
        with self.assertRaises(errors.UniqueViolation):
            self.dueno.execute(
                "INSERT INTO metodologias (clave, version, descripcion, parametros, vigente_desde)"
                " VALUES ('valoracion', 'v9.9.9', 'otra', '{}', CURRENT_DATE)")

    def test_la_aplicacion_cierra_una_version_y_abre_la_siguiente(self):
        self.app.execute("UPDATE metodologias SET vigente_hasta = '2030-01-01' WHERE clave = 'rendimiento' AND vigente_hasta IS NULL")
        self.app.execute(
            "INSERT INTO metodologias (clave, version, descripcion, parametros, vigente_desde)"
            " VALUES ('rendimiento', 'v2.0.0', 'siguiente', '{}', '2030-01-01')")
        vigentes = self.dueno.execute(
            "SELECT version FROM metodologias WHERE clave = 'rendimiento' AND vigente_hasta IS NULL").fetchall()
        self.assertEqual([v["version"] for v in vigentes], ["v2.0.0"])

    # --- cortes de valoracion (RF-04)
    def test_un_corte_con_su_detalle_se_guarda_y_se_lee(self):
        corte = self.nuevo_corte(self.app, date(2026, 12, 1))
        self.app.execute(
            "INSERT INTO cortes_valoracion_posiciones (corte_id, simbolo, tipo, cantidad, precio, moneda, tipo_cambio, valor_mxn,"
            " fuente_precio, base_valuacion) VALUES (%s, 'AAPL', 'accion', 10, 200, 'USD', 17.5, 35000, 'yahoo', 'mercado')", (corte,))
        n = self.dueno.execute("SELECT count(*) AS n FROM cortes_valoracion_posiciones WHERE corte_id = %s", (corte,)).fetchone()["n"]
        self.assertEqual(n, 1)

    def test_no_se_repite_el_corte_de_un_cliente_en_la_misma_fecha_y_metodologia(self):
        self.nuevo_corte(self.app, date(2026, 12, 2))
        with self.assertRaises(errors.UniqueViolation):
            self.nuevo_corte(self.app, date(2026, 12, 2))

    def test_un_corte_es_de_solo_insercion_incluso_para_el_propietario(self):
        corte = self.nuevo_corte(self.app, date(2026, 12, 3))
        for conexion in (self.app, self.dueno):
            with self.assertRaises(errors.InsufficientPrivilege):
                conexion.execute("UPDATE cortes_valoracion SET patrimonio_mxn = 1 WHERE id = %s", (corte,))
            with self.assertRaises(errors.InsufficientPrivilege):
                conexion.execute("DELETE FROM cortes_valoracion WHERE id = %s", (corte,))

    def test_el_detalle_del_corte_tambien_es_de_solo_insercion(self):
        corte = self.nuevo_corte(self.app, date(2026, 12, 4))
        self.app.execute(
            "INSERT INTO cortes_valoracion_posiciones (corte_id, simbolo, tipo, cantidad, precio, moneda, tipo_cambio, valor_mxn,"
            " fuente_precio, base_valuacion) VALUES (%s, 'CETES28', 'bono', 5, 9.9, 'MXN', 1, 49.5, 'banxico', 'devengado')", (corte,))
        with self.assertRaises(errors.InsufficientPrivilege):
            self.app.execute("UPDATE cortes_valoracion_posiciones SET valor_mxn = 0 WHERE corte_id = %s", (corte,))

    def test_el_patrimonio_del_dia_apunta_al_corte_que_lo_calculo(self):
        corte = self.nuevo_corte(self.app, date(2026, 12, 5))
        self.app.execute(
            "INSERT INTO historial_patrimonio (usuario_id, fecha, patrimonio_mxn, efectivo_mxn, invertido_mxn, corte_id)"
            " VALUES (%s, '2026-12-05', 150000, 50000, 100000, %s)", (self.cliente_id, corte))
        fila = self.dueno.execute(
            "SELECT h.corte_id, m.version FROM historial_patrimonio h JOIN cortes_valoracion c ON c.id = h.corte_id"
            " JOIN metodologias m ON m.id = c.metodologia_id WHERE h.usuario_id = %s AND h.fecha = '2026-12-05'",
            (self.cliente_id,)).fetchone()
        self.assertEqual(fila["corte_id"], corte)
        self.assertTrue(fila["version"])


if __name__ == "__main__":
    unittest.main()
