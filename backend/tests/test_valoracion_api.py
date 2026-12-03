"""API de valoracion y rendimiento (/api/valuation) contra PostgreSQL real, con la cartera valuada simulada (sin Yahoo ni Banxico).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_valoracion_api.py
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
VISTA = {
    "holdings": [{"symbol": "AAPL", "type": "accion", "quantity": 10, "currency": "USD", "price": 200.0, "value": 35000.0}],
    "cash": 15000.0, "invested_total": 35000.0, "portfolio_total": 50000.0, "fx_rates": {"USD": 17.5}, "incomplete": False,
}


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class ValoracionApiTest(unittest.TestCase):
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
        cls.dueno.execute("INSERT INTO asignaciones_consultor (cliente_id, consultor_id, desde) VALUES (%s, %s, '2026-01-01')",
                          (cls.ids["beto"], cls.ids["ana"]))

        import app as aplicacion
        from auth.jwt_handler import create_token
        cls.cliente = aplicacion.app.test_client()
        cls.tokens = {}
        for usuario, rol in (("root", "admin"), ("ana", "consultor"), ("beto", "usuario"), ("carla", "usuario")):
            with aplicacion.app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
                cls.tokens[usuario] = create_token(cls.ids[usuario], usuario, rol)

    @classmethod
    def tearDownClass(cls):
        cls.dueno.close()

    def setUp(self):
        # Cada prueba parte sin cortes, serie ni depositos (las tablas de solo insercion se vacian solo como propietario y en modo replica).
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE cortes_valoracion_posiciones, cortes_valoracion, historial_patrimonio, movimientos_efectivo RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")

    def llamar(self, quien, metodo, ruta, **kw):
        with mock.patch("modules.valuation.build_portfolio_view", return_value=VISTA):
            return getattr(self.cliente, metodo)(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"}, **kw)

    # --- generar el corte
    def test_el_cliente_genera_su_corte_y_queda_ligado_a_la_serie_diaria(self):
        r = self.llamar("carla", "post", "/api/valuation/cut")
        self.assertEqual(r.status_code, 201, r.get_json())
        cuerpo = r.get_json()
        self.assertEqual((cuerpo["patrimonio_mxn"], cuerpo["calidad"], cuerpo["metodologia"]["clave"]), (50000.0, "completa", "valoracion"))
        fila = self.dueno.execute(
            "SELECT corte_id, patrimonio_mxn FROM historial_patrimonio WHERE usuario_id = %s AND fecha = CURRENT_DATE",
            (self.ids["carla"],)).fetchone()
        self.assertEqual(fila["corte_id"], cuerpo["id"])

    def test_el_mismo_corte_dos_veces_el_mismo_dia_es_conflicto(self):
        self.assertEqual(self.llamar("beto", "post", "/api/valuation/cut").status_code, 201)
        r = self.llamar("beto", "post", "/api/valuation/cut")
        self.assertEqual(r.status_code, 409)

    def test_el_detalle_trae_cada_posicion_con_sus_insumos(self):
        corte_id = self.llamar("ana", "post", "/api/valuation/cut?client=beto").get_json()["id"]
        r = self.llamar("beto", "get", f"/api/valuation/cuts/{corte_id}")
        self.assertEqual(r.status_code, 200)
        pos = r.get_json()["posiciones"][0]
        self.assertEqual((pos["simbolo"], pos["moneda"], pos["tipo_cambio"], pos["fuente_precio"], pos["base_valuacion"]),
                         ("AAPL", "USD", 17.5, "yahoo", "mercado"))

    # --- quien puede ver y generar
    def test_el_consultor_solo_opera_sobre_sus_clientes(self):
        self.assertEqual(self.llamar("ana", "get", "/api/valuation/cuts?client=beto").status_code, 200)
        self.assertEqual(self.llamar("ana", "get", "/api/valuation/cuts?client=carla").status_code, 403)

    def test_el_admin_necesita_indicar_el_cliente(self):
        self.assertEqual(self.llamar("root", "get", "/api/valuation/cuts").status_code, 403)
        self.assertEqual(self.llamar("root", "get", "/api/valuation/cuts?client=carla").status_code, 200)

    def test_un_cliente_no_ve_el_corte_de_otro(self):
        ajeno = self.llamar("carla", "post", "/api/valuation/cut").get_json()["id"]
        self.assertEqual(self.llamar("beto", "get", f"/api/valuation/cuts/{ajeno}").status_code, 404)

    def test_sin_sesion_no_se_puede(self):
        self.assertEqual(self.cliente.post("/api/valuation/cut").status_code, 401)

    # --- rendimiento
    def test_rendimiento_del_periodo_con_un_deposito(self):
        uid = self.ids["beto"]
        for dia, valor in (("2025-01-01", 100000), ("2025-07-01", 160000), ("2026-01-01", 176000)):
            self.dueno.execute(
                "INSERT INTO historial_patrimonio (usuario_id, fecha, patrimonio_mxn, efectivo_mxn, invertido_mxn)"
                " VALUES (%s, %s, %s, 0, %s)", (uid, dia, valor, valor))
        self.dueno.execute(
            "INSERT INTO movimientos_efectivo (usuario_id, fecha_hora, tipo, monto_mxn) VALUES (%s, '2025-07-01 12:00+00', 'deposito', 50000)",
            (uid,))
        r = self.llamar("beto", "get", "/api/valuation/performance?from=2025-01-01&to=2026-01-01")
        self.assertEqual(r.status_code, 200, r.get_json())
        p = r.get_json()
        self.assertEqual((p["valor_inicial"], p["valor_final"], p["aportaciones"], p["retiros"], p["ganancia"]),
                         (100000.0, 176000.0, 50000.0, 0.0, 26000.0))
        self.assertAlmostEqual(p["twr"], 0.21, places=4)
        self.assertEqual(p["metodologia"]["clave"], "rendimiento")
        self.assertIsNotNone(p["mwr"])

    def test_rendimiento_con_fechas_invalidas_es_400(self):
        for consulta in ("from=hoy&to=2026-01-01", "from=2026-02-01&to=2026-01-01", "from=2026-01-01"):
            self.assertEqual(self.llamar("beto", "get", f"/api/valuation/performance?{consulta}").status_code, 400, consulta)


if __name__ == "__main__":
    unittest.main()
