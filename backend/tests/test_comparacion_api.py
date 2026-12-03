"""API de comparacion de periodos (/api/valuation/compare) contra PostgreSQL real (RF-10).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_comparacion_api.py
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
CONSULTA = "from_a=2026-01-01&to_a=2026-01-31&from_b=2026-01-31&to_b=2026-02-28"


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class ComparacionApiTest(unittest.TestCase):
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
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor"), ("beto", "usuario", "Inversionista"),
                                     ("carla", "usuario", "Inversionista")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]
        cls.dueno.execute("INSERT INTO asignaciones_consultor (cliente_id, consultor_id, desde) VALUES (%s, %s, '2026-01-01')", (cls.ids["beto"], cls.ids["ana"]))
        cls.dueno.execute("INSERT INTO acciones_catalogo (simbolo, nombre, moneda) VALUES ('AAPL', 'Apple', 'USD'), ('KO', 'Coca', 'USD'), ('PEP', 'Pepsi', 'USD')")
        cls.metodologia_id = cls.dueno.execute("SELECT id FROM metodologias WHERE clave = 'valoracion'").fetchone()["id"]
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
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE cortes_valoracion_posiciones, cortes_valoracion, historial_patrimonio, movimientos_efectivo, transacciones RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")
        uid = self.ids["beto"]
        for dia, valor in (("2026-01-01", 100000), ("2026-01-31", 110000), ("2026-02-28", 140000)):
            self.dueno.execute("INSERT INTO historial_patrimonio (usuario_id, fecha, patrimonio_mxn, efectivo_mxn, invertido_mxn) VALUES (%s, %s, %s, 0, %s)", (uid, dia, valor, valor))
        for fecha, tipo, monto in (("2026-01-15 12:00+00", "deposito", 5000), ("2026-02-10 12:00+00", "deposito", 8000), ("2026-02-12 12:00+00", "deposito", 2000),
                                   ("2026-02-20 12:00+00", "retiro", -1000)):
            self.dueno.execute("INSERT INTO movimientos_efectivo (usuario_id, fecha_hora, tipo, monto_mxn) VALUES (%s, %s, %s, %s)", (uid, fecha, tipo, monto))
        for fecha, lado, simbolo, total in (("2026-01-10 12:00+00", "compra", "AAPL", 3000), ("2026-02-05 12:00+00", "compra", "PEP", 1000), ("2026-02-15 12:00+00", "venta", "KO", 2000)):
            self.dueno.execute(
                "INSERT INTO transacciones (usuario_id, fecha_hora, tipo_activo, lado, simbolo_accion, cantidad, precio, total_mxn, rol_de_quien_la_hizo, origen)"
                " VALUES (%s, %s, 'accion', %s, %s, 1, 10, %s, 'usuario', 'cliente')", (uid, fecha, lado, simbolo, total))
        self.corte("2026-01-31", [("AAPL", 10, 1000), ("KO", 5, 500)])
        self.corte("2026-02-28", [("AAPL", 10, 1200), ("PEP", 3, 600)])

    def corte(self, fecha, posiciones):
        corte_id = self.dueno.execute(
            "INSERT INTO cortes_valoracion (usuario_id, fecha_corte, metodologia_id, patrimonio_mxn, efectivo_mxn, invertido_mxn, calidad)"
            " VALUES (%s, %s, %s, 1000, 0, 1000, 'completa') RETURNING id", (self.ids["beto"], fecha, self.metodologia_id)).fetchone()["id"]
        for simbolo, cantidad, valor in posiciones:
            self.dueno.execute(
                "INSERT INTO cortes_valoracion_posiciones (corte_id, simbolo, tipo, cantidad, precio, moneda, tipo_cambio, valor_mxn, fuente_precio, base_valuacion)"
                " VALUES (%s, %s, 'accion', %s, 10, 'USD', 17, %s, 'yahoo', 'mercado')", (corte_id, simbolo, cantidad, valor))

    def comparar(self, quien="beto", consulta=CONSULTA):
        return self.cliente.get(f"/api/valuation/compare?{consulta}", headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    def test_compara_rendimiento_movimientos_operaciones_y_cartera_de_dos_periodos(self):
        r = self.comparar()
        self.assertEqual(r.status_code, 200, r.get_json())
        c = r.get_json()
        self.assertEqual((c["a"]["valor_inicial"], c["a"]["valor_final"], c["a"]["aportaciones"], c["a"]["fecha_corte_cartera"]), (100000.0, 110000.0, 5000.0, "2026-01-31"))
        self.assertEqual((c["b"]["valor_inicial"], c["b"]["valor_final"], c["b"]["aportaciones"], c["b"]["retiros"]), (110000.0, 140000.0, 10000.0, 1000.0))
        self.assertEqual((c["diferencias"]["valor_final"], c["diferencias"]["aportaciones"]), (30000.0, 5000.0))
        mov = {m["tipo"]: m for m in c["movimientos"]}
        self.assertEqual((mov["deposito"]["a"]["monto"], mov["deposito"]["b"]["monto"], mov["deposito"]["b"]["n"], mov["retiro"]["b"]["monto"]), (5000.0, 10000.0, 2, -1000.0))
        ops = {o["tipo"]: o for o in c["operaciones"]}
        self.assertEqual((ops["compra"]["a"]["n"], ops["compra"]["b"]["n"], ops["venta"]["b"]["monto"]), (1, 1, 2000.0))
        cart = c["cartera"]
        self.assertEqual(([p["simbolo"] for p in cart["agregadas"]], [p["simbolo"] for p in cart["eliminadas"]], cart["cambiadas"][0]["dif_valor"]), (["PEP"], ["KO"], 200.0))

    def test_los_periodos_son_abiertos_al_inicio_el_flujo_del_dia_inicial_no_se_cuenta_dos_veces(self):
        # el periodo B empieza el 31 de enero: un deposito de ese dia pertenece a A, no a B
        self.dueno.execute("INSERT INTO movimientos_efectivo (usuario_id, fecha_hora, tipo, monto_mxn) VALUES (%s, '2026-01-31 20:00+00', 'deposito', 700)", (self.ids["beto"],))
        c = self.comparar().get_json()
        self.assertEqual((c["a"]["aportaciones"], c["b"]["aportaciones"]), (5700.0, 10000.0))

    def test_sin_corte_en_un_lado_la_cartera_no_se_compara_y_lo_demas_si(self):
        c = self.comparar(consulta="from_a=2025-01-01&to_a=2025-01-31&from_b=2026-01-31&to_b=2026-02-28").get_json()
        self.assertFalse(c["cartera"]["comparable"])
        self.assertIsNone(c["cartera"]["fecha_corte_a"])
        self.assertEqual(c["b"]["valor_final"], 140000.0)

    def test_periodos_invalidos(self):
        for consulta in ("from_a=2026-01-01&to_a=2026-01-31", "from_a=x&to_a=2026-01-31&from_b=2026-01-31&to_b=2026-02-28",
                         "from_a=2026-02-01&to_a=2026-01-01&from_b=2026-01-31&to_b=2026-02-28"):
            self.assertEqual(self.comparar(consulta=consulta).status_code, 400, consulta)

    def test_quien_puede_comparar(self):
        self.assertEqual(self.comparar("ana", CONSULTA + "&client=beto").status_code, 200)
        self.assertEqual(self.comparar("ana", CONSULTA + "&client=carla").status_code, 403)
        self.assertEqual(self.comparar("root", CONSULTA).status_code, 403)
        self.assertEqual(self.comparar("root", CONSULTA + "&client=beto").status_code, 200)
        self.assertEqual(self.cliente.get(f"/api/valuation/compare?{CONSULTA}").status_code, 401)
        propia = self.comparar("carla").get_json()       # carla no tiene nada: no ve lo de beto
        self.assertEqual((propia["a"]["valor_final"], propia["cartera"]["comparable"]), (0.0, False))


if __name__ == "__main__":
    unittest.main()
