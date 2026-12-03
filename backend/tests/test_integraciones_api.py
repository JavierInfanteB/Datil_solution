"""Monitoreo de integraciones contra PostgreSQL real: registro de llamadas, GET /api/integrations/status y solo insercion.

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_integraciones_api.py
"""
import os
import sys
import unittest
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"


class Respuesta:
    def __init__(self, estado=200):
        self.status_code = estado

    def raise_for_status(self):
        if self.status_code >= 400:
            error = RuntimeError(f"HTTP {self.status_code}")
            error.response = self
            raise error


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class IntegracionesApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATIL_APP_PASSWORD"], os.environ["DATIL_READONLY_PASSWORD"] = APP_PASSWORD, RO_PASSWORD
        host, port = os.environ.get("TEST_DB_HOST", "localhost"), os.environ.get("TEST_DB_PORT", "5432")
        cls.dueno = psycopg.connect(
            host=host, port=port, dbname=os.environ["TEST_DB_NAME"], user=os.environ.get("POSTGRES_USER", "datil_owner"),
            password=os.environ.get("POSTGRES_PASSWORD", ""), options="-c search_path=datil,public -c timezone=UTC",
            autocommit=True, row_factory=dict_row)
        cls.dueno.execute("DROP SCHEMA IF EXISTS datil CASCADE")
        run_migrations.apply_schema(cls.dueno)
        os.environ.update(DB_HOST=host, DB_PORT=port, DB_NAME=os.environ["TEST_DB_NAME"], DB_USER="datil_app", DB_PASSWORD=APP_PASSWORD)

        cls.ids = {}
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor"), ("beto", "usuario", "Inversionista")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]

        import app as aplicacion
        from auth.jwt_handler import create_token
        cls.cliente = aplicacion.app.test_client()
        cls.tokens = {}
        for usuario, rol in (("root", "admin"), ("ana", "consultor"), ("beto", "usuario")):
            with aplicacion.app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
                cls.tokens[usuario] = create_token(cls.ids[usuario], usuario, rol)

    @classmethod
    def tearDownClass(cls):
        cls.dueno.close()

    def setUp(self):
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE integraciones_eventos RESTART IDENTITY")
        self.dueno.execute("SET session_replication_role = origin")

    def estado(self, quien="root"):
        return self.cliente.get("/api/integrations/status", headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    def evento(self, fuente, exito=True, intentos=1, latencia=100, error=None, horas_atras=0):
        self.dueno.execute(
            "INSERT INTO integraciones_eventos (fuente, operacion, exito, intentos, latencia_ms, error, creado_en)"
            " VALUES (%s, 'chart', %s, %s, %s, %s, now() - make_interval(hours => %s))",
            (fuente, exito, intentos, latencia, None if exito else (error or "HTTP 503"), horas_atras))

    # --- registro desde las llamadas reales
    def test_una_llamada_de_banxico_con_un_reintento_queda_registrada(self):
        from unittest import mock
        from utils import banxico_api
        respuestas = iter([Respuesta(503), Respuesta(200)])
        with mock.patch.object(banxico_api.requests, "get", side_effect=lambda *a, **k: next(respuestas)), \
                mock.patch("utils.reintentos.time.sleep"):
            banxico_api._get("https://ejemplo.invalid/serie", "get_bond_rate")
        fila = self.dueno.execute("SELECT fuente, operacion, exito, intentos, error FROM integraciones_eventos").fetchall()
        self.assertEqual(fila, [{"fuente": "banxico", "operacion": "get_bond_rate", "exito": True, "intentos": 2, "error": None}])

    def test_una_falla_definitiva_de_yahoo_queda_con_su_error(self):
        from unittest import mock
        from utils import yahoo_api
        sesion = mock.Mock()
        sesion.get.return_value = Respuesta(404)
        with mock.patch.object(yahoo_api, "_session", return_value=sesion):
            with self.assertRaises(RuntimeError):
                yahoo_api._get("chart", "https://ejemplo.invalid/ZZZ", params={}, timeout=10)
        fila = self.dueno.execute("SELECT fuente, exito, intentos, error FROM integraciones_eventos").fetchone()
        self.assertEqual((fila["fuente"], fila["exito"], fila["intentos"]), ("yahoo", False, 1))
        self.assertIn("HTTP 404", fila["error"])

    # --- estado
    def test_sin_llamadas_las_dos_fuentes_aparecen_sin_datos(self):
        cuerpo = self.estado().get_json()
        self.assertEqual([(f["fuente"], f["estado"], f["llamadas"]) for f in cuerpo["fuentes"]], [("banxico", "sin_datos", 0), ("yahoo", "sin_datos", 0)])
        self.assertEqual((cuerpo["ventana_horas"], cuerpo["fallas"]), (24, []))

    def test_estado_por_fuente_con_tasa_de_fallas_reintentos_y_latencia(self):
        for _ in range(9):
            self.evento("yahoo", latencia=100)
        self.evento("yahoo", exito=False, intentos=2, latencia=300, error="HTTP 503")
        for _ in range(2):
            self.evento("banxico", exito=False)
        self.evento("banxico")
        cuerpo = self.estado().get_json()
        por = {f["fuente"]: f for f in cuerpo["fuentes"]}
        self.assertEqual((por["yahoo"]["estado"], por["yahoo"]["llamadas"], por["yahoo"]["fallidas"], por["yahoo"]["con_reintento"], por["yahoo"]["tasa_fallas_pct"]),
                         ("degradada", 10, 1, 1, 10.0))
        self.assertEqual(por["yahoo"]["latencia_prom_ms"], 120)
        self.assertIsNotNone(por["yahoo"]["ultima_exitosa"])
        self.assertEqual((por["banxico"]["estado"], por["banxico"]["tasa_fallas_pct"]), ("caida", 66.67))
        self.assertEqual({f["fuente"] for f in cuerpo["fallas"]}, {"yahoo", "banxico"})
        self.assertEqual(len(cuerpo["fallas"]), 3)

    def test_lo_anterior_a_la_ventana_no_cuenta(self):
        self.evento("yahoo", exito=False, horas_atras=30)
        self.evento("yahoo", horas_atras=2)
        cuerpo = self.estado().get_json()
        yahoo = next(f for f in cuerpo["fuentes"] if f["fuente"] == "yahoo")
        self.assertEqual((yahoo["llamadas"], yahoo["estado"]), (1, "operativa"))
        self.assertEqual(cuerpo["fallas"], [])

    def test_la_ventana_y_los_umbrales_salen_de_la_metodologia_vigente(self):
        self.evento("yahoo", exito=False, horas_atras=30)
        self.dueno.execute("UPDATE metodologias SET parametros = jsonb_set(parametros, '{integraciones,ventana_horas}', '48')"
                           " WHERE clave = 'limites' AND vigente_hasta IS NULL")
        try:
            cuerpo = self.estado().get_json()
            self.assertEqual(cuerpo["ventana_horas"], 48)
            self.assertEqual(next(f for f in cuerpo["fuentes"] if f["fuente"] == "yahoo")["estado"], "caida")
        finally:
            self.dueno.execute("UPDATE metodologias SET parametros = jsonb_set(parametros, '{integraciones,ventana_horas}', '24')"
                               " WHERE clave = 'limites' AND vigente_hasta IS NULL")

    def test_solo_el_administrador_lo_consulta(self):
        self.assertEqual(self.estado("root").status_code, 200)
        self.assertEqual(self.estado("ana").status_code, 403)
        self.assertEqual(self.estado("beto").status_code, 403)
        self.assertEqual(self.cliente.get("/api/integrations/status").status_code, 401)

    # --- solo insercion
    def test_los_eventos_no_se_pueden_modificar_borrar_ni_vaciar(self):
        self.evento("yahoo")
        for sql in ("UPDATE integraciones_eventos SET exito = false", "DELETE FROM integraciones_eventos", "TRUNCATE integraciones_eventos"):
            with self.assertRaises(psycopg.Error, msg=sql):
                self.dueno.execute(sql)
        self.assertEqual(self.dueno.execute("SELECT COUNT(*) AS n FROM integraciones_eventos").fetchone()["n"], 1)

    def test_el_error_es_obligatorio_si_fallo_y_prohibido_si_no(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.dueno.execute("INSERT INTO integraciones_eventos (fuente, operacion, exito, intentos, latencia_ms) VALUES ('yahoo', 'x', false, 1, 5)")
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.dueno.execute("INSERT INTO integraciones_eventos (fuente, operacion, exito, intentos, latencia_ms, error) VALUES ('yahoo', 'x', true, 1, 5, 'raro')")


if __name__ == "__main__":
    unittest.main()
