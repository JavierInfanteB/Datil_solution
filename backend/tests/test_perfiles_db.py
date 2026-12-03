"""Esquema de perfiles de riesgo, excepciones de idoneidad y metodologias de idoneidad y limites (migracion 140, RF-06, RF-07, RF-12).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`). Variables: TEST_DB_HOST, TEST_DB_PORT,
POSTGRES_USER y POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_perfiles_db.py
"""
import os
import sys
import unittest
from pathlib import Path

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
CATEGORIAS = {"conservador", "moderado", "balanceado", "crecimiento", "agresivo"}


def conectar(usuario, clave):
    return psycopg.connect(
        host=os.environ.get("TEST_DB_HOST", "localhost"), port=os.environ.get("TEST_DB_PORT", "5432"),
        dbname=os.environ["TEST_DB_NAME"], user=usuario, password=clave,
        options="-c search_path=datil,public -c timezone=UTC", autocommit=True, row_factory=dict_row)


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class PerfilesDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATIL_APP_PASSWORD"], os.environ["DATIL_READONLY_PASSWORD"] = APP_PASSWORD, RO_PASSWORD
        cls.dueno = conectar(os.environ.get("POSTGRES_USER", "datil_owner"), os.environ.get("POSTGRES_PASSWORD", ""))
        cls.dueno.execute("DROP SCHEMA IF EXISTS datil CASCADE")
        run_migrations.apply_schema(cls.dueno)
        cls.app = conectar("datil_app", APP_PASSWORD)
        ids = {}
        for usuario, rol in (("beto", "usuario"), ("ana", "consultor")):
            ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol) VALUES (%s, %s, 'x', %s) RETURNING id",
                (usuario, usuario, rol)).fetchone()["id"]
        cls.cliente_id, cls.consultor_id = ids["beto"], ids["ana"]
        cls.metodologia_id = cls.dueno.execute(
            "SELECT id FROM metodologias WHERE clave = 'idoneidad' AND vigente_hasta IS NULL").fetchone()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls.dueno.close()

    def perfil(self, conexion=None, usuario_id=None, categoria="balanceado"):
        return (conexion or self.app).execute(
            "INSERT INTO perfiles_riesgo (usuario_id, categoria, categoria_por_puntaje, puntaje, topes_aplicados, respuestas,"
            " horizonte_anios, necesidad_liquidez, conocimiento, clases_restringidas, fuente, consentimiento_en, metodologia_id,"
            " vigente_hasta, creado_por) VALUES (%s, %s, %s, 50, '{}', '{}', 10, 'baja', 'avanzado', '{}', 'cliente', now(), %s,"
            " now() + interval '365 days', %s) RETURNING id",
            (usuario_id or self.cliente_id, categoria, categoria, self.metodologia_id, usuario_id or self.cliente_id)).fetchone()["id"]

    def excepcion(self, justificacion="El cliente conoce el riesgo", acepto=True):
        return self.app.execute(
            "INSERT INTO excepciones_idoneidad (usuario_id, simbolo, tipo, monto_mxn, hallazgos, justificacion, cliente_acepto,"
            " autorizado_por, evaluacion, metodologia_id) VALUES (%s, 'AAPL', 'accion', 10000, ARRAY['NIVEL_DE_RIESGO_EXCEDIDO'],"
            " %s, %s, %s, '{}', %s) RETURNING id",
            (self.cliente_id, justificacion, acepto, self.cliente_id, self.metodologia_id)).fetchone()["id"]

    # --- metodologias que parametrizan la idoneidad y los limites
    def test_la_metodologia_de_idoneidad_trae_matriz_niveles_y_si_exige_perfil(self):
        p = self.dueno.execute("SELECT parametros FROM metodologias WHERE clave = 'idoneidad' AND vigente_hasta IS NULL").fetchone()["parametros"]
        self.assertEqual(set(p["matriz"]), CATEGORIAS)
        self.assertEqual(p["matriz"]["conservador"], {"nivel_maximo": 1, "renta_variable_max_pct": 10})
        self.assertIs(p["exigir_perfil"], True)
        self.assertEqual(p["nivel_riesgo"]["cetes"], 1)
        self.assertEqual({p["nivel_riesgo"][k] for k in ("accion_bajo", "accion_medio", "accion_alto")}, {3, 4, 5})

    def test_la_metodologia_de_limites_trae_emisor_sector_divisa_y_caida(self):
        p = self.dueno.execute("SELECT parametros FROM metodologias WHERE clave = 'limites' AND vigente_hasta IS NULL").fetchone()["parametros"]
        self.assertEqual((p["emisor_pct"], p["sector_pct"], p["divisa_extranjera_pct"], p["caida_maxima_pct"]), (15, 35, 25, -10))
        self.assertEqual(p["avisos_vencimiento_dias"], [30, 15, 3])

    # --- perfiles de riesgo (RF-06)
    def test_un_perfil_se_guarda_y_el_historial_conserva_los_anteriores(self):
        primero, segundo = self.perfil(), self.perfil(categoria="crecimiento")
        ids = [f["id"] for f in self.dueno.execute(
            "SELECT id FROM perfiles_riesgo WHERE usuario_id = %s ORDER BY creado_en DESC, id DESC", (self.cliente_id,)).fetchall()]
        self.assertEqual(ids[:2], [segundo, primero])

    def test_un_perfil_es_de_solo_insercion(self):
        perfil = self.perfil()
        for conexion in (self.app, self.dueno):
            with self.assertRaises(errors.InsufficientPrivilege):
                conexion.execute("UPDATE perfiles_riesgo SET categoria = 'agresivo' WHERE id = %s", (perfil,))
            with self.assertRaises(errors.InsufficientPrivilege):
                conexion.execute("DELETE FROM perfiles_riesgo WHERE id = %s", (perfil,))

    def test_solo_los_clientes_tienen_perfil(self):
        with self.assertRaises(errors.CheckViolation):
            self.perfil(usuario_id=self.consultor_id)

    def test_la_categoria_debe_ser_una_de_las_cinco(self):
        with self.assertRaises(errors.CheckViolation):
            self.perfil(categoria="temerario")

    # --- excepciones de idoneidad (RF-07)
    def test_una_excepcion_exige_justificacion_y_aceptacion_del_cliente(self):
        self.assertTrue(self.excepcion())
        with self.assertRaises(errors.CheckViolation):
            self.excepcion(justificacion="corta")
        with self.assertRaises(errors.CheckViolation):
            self.excepcion(acepto=False)

    def test_una_excepcion_es_de_solo_insercion(self):
        excepcion = self.excepcion()
        with self.assertRaises(errors.InsufficientPrivilege):
            self.app.execute("DELETE FROM excepciones_idoneidad WHERE id = %s", (excepcion,))


if __name__ == "__main__":
    unittest.main()
