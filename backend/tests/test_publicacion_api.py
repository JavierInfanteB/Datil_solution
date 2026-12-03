"""Lo que se publica al cliente: fecha de corte y estado de conciliacion en /api/portfolio, y calidad del corte (criterios 1 y 6).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_publicacion_api.py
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


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class PublicacionApiTest(unittest.TestCase):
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
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor"),
                                     ("beto", "usuario", "Inversionista"), ("carla", "usuario", "Inversionista")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]
        for simbolo in ("AAPL", "KO"):
            cls.dueno.execute("INSERT INTO acciones_catalogo (simbolo, nombre, moneda) VALUES (%s, %s, 'USD')", (simbolo, simbolo))
        cls.emision_id = cls.dueno.execute(
            "INSERT INTO emisiones (instrumento_id, clave, fecha_emision, fecha_vencimiento) VALUES ('CETES28', 'C28-20261201', '2026-12-01', '2026-12-29')"
            " RETURNING id").fetchone()["id"]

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
        self.dueno.execute(
            "TRUNCATE conciliacion_excepciones, conciliaciones, cortes_valoracion_posiciones, cortes_valoracion, historial_patrimonio,"
            " posiciones_accion, transacciones, movimientos_efectivo, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("UPDATE usuarios SET efectivo_mxn = 0")
        self.dueno.execute("SET session_replication_role = origin")

    def auth(self, quien):
        return {"Authorization": f"Bearer {self.tokens[quien]}"}

    def cartera(self, quien="beto", cliente=None):
        return self.cliente.get("/api/portfolio", headers=self.auth(quien), query_string={"client": cliente} if cliente else None)

    def conciliar(self):
        r = self.cliente.post("/api/reconciliation/runs", headers=self.auth("root"))
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()

    def descuadrar(self, usuario="beto"):
        """Una posicion guardada sin transacciones que la respalden: excepcion critica de libro."""
        self.dueno.execute(
            "INSERT INTO posiciones_accion (usuario_id, simbolo, cantidad, costo_promedio, costo_base_mxn) VALUES (%s, 'AAPL', 3, 10, 30)",
            (self.ids[usuario],))

    def corte(self, quien="beto"):
        return self.cliente.post("/api/valuation/cut", headers=self.auth(quien))

    # --- criterio 1: fecha de corte visible
    def test_la_cartera_dice_de_cuando_son_sus_datos(self):
        from datetime import date, datetime, timezone
        cuerpo = self.cartera().get_json()
        self.assertEqual(cuerpo["fecha_corte"], date.today().isoformat())
        self.assertGreaterEqual(datetime.fromisoformat(cuerpo["calculado_en"]).astimezone(timezone.utc).date().isoformat(), cuerpo["fecha_corte"])
        self.assertIsNone(cuerpo["ultimo_corte"])

    def test_despues_de_guardar_un_corte_la_cartera_lo_muestra(self):
        self.assertEqual(self.corte().status_code, 201)
        ultimo = self.cartera().get_json()["ultimo_corte"]
        self.assertEqual(ultimo["calidad"], "completa")
        self.assertEqual(ultimo["fecha_corte"], self.cartera().get_json()["fecha_corte"])

    # --- criterio 6: estado de conciliacion
    def test_sin_corridas_la_cartera_esta_sin_conciliar(self):
        self.assertEqual(self.cartera().get_json()["conciliacion"], {"estado": "sin_conciliar", "ejecutada_en": None, "criticas": 0})

    def test_con_una_corrida_limpia_queda_conciliada(self):
        self.conciliar()
        c = self.cartera().get_json()["conciliacion"]
        self.assertEqual((c["estado"], c["criticas"]), ("conciliada", 0))
        self.assertIsNotNone(c["ejecutada_en"])

    def test_una_diferencia_critica_marca_solo_al_cliente_afectado_y_una_corrida_limpia_lo_corrige(self):
        self.descuadrar("beto")
        self.conciliar()
        self.assertEqual(self.cartera("beto").get_json()["conciliacion"]["estado"], "con_diferencias")
        self.assertEqual(self.cartera("beto").get_json()["conciliacion"]["criticas"], 1)
        self.assertEqual(self.cartera("root", cliente="carla").get_json()["conciliacion"]["estado"], "conciliada")
        self.dueno.execute("DELETE FROM posiciones_accion")
        self.conciliar()
        self.assertEqual(self.cartera("beto").get_json()["conciliacion"]["estado"], "conciliada")

    def test_manda_la_corrida_mas_reciente(self):
        self.conciliar()
        self.descuadrar("beto")
        self.conciliar()
        self.assertEqual(self.cartera().get_json()["conciliacion"]["estado"], "con_diferencias")

    def test_un_corte_con_diferencias_sin_resolver_se_guarda_parcial_con_su_nota(self):
        self.descuadrar("beto")
        self.conciliar()
        r = self.corte()
        self.assertEqual(r.status_code, 201, r.get_json())
        cuerpo = r.get_json()
        self.assertEqual((cuerpo["calidad"], cuerpo["nota"]), ("parcial", "Con 1 diferencia(s) de conciliación sin resolver"))
        self.assertEqual(self.cartera().get_json()["ultimo_corte"]["calidad"], "parcial")

    def test_un_corte_con_todo_conciliado_es_completo(self):
        self.conciliar()
        cuerpo = self.corte().get_json()
        self.assertEqual((cuerpo["calidad"], cuerpo["nota"]), ("completa", None))

    def test_otro_cliente_no_ve_el_estado_de_un_tercero(self):
        self.assertEqual(self.cliente.get("/api/portfolio", headers=self.auth("ana"), query_string={"client": "beto"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
