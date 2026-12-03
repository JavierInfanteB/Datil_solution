"""API de conciliacion (/api/reconciliation) contra PostgreSQL real: libro, custodio y efectivo (RF-03).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_reconciliation_api.py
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
class ReconciliationApiTest(unittest.TestCase):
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
            "TRUNCATE conciliacion_excepciones, conciliaciones, posiciones_externas, cargas, lotes_bono, posiciones_accion,"
            " transacciones, movimientos_efectivo, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("UPDATE usuarios SET efectivo_mxn = 0")
        self.dueno.execute("SET session_replication_role = origin")

    # --- datos de prueba
    def compra(self, usuario, simbolo, cantidad, lado="compra", dia="2026-12-01"):
        self.dueno.execute(
            "INSERT INTO transacciones (usuario_id, fecha_hora, tipo_activo, lado, simbolo_accion, cantidad, precio, total_mxn,"
            " rol_de_quien_la_hizo, origen) VALUES (%s, %s, 'accion', %s, %s, %s, 10, 100, 'usuario', 'cliente')",
            (self.ids[usuario], f"{dia} 12:00+00", lado, simbolo, cantidad))

    def posicion(self, usuario, simbolo, cantidad):
        self.dueno.execute(
            "INSERT INTO posiciones_accion (usuario_id, simbolo, cantidad, costo_promedio, costo_base_mxn) VALUES (%s, %s, %s, 10, 100)",
            (self.ids[usuario], simbolo, cantidad))

    def lote(self, usuario, cantidad):
        self.dueno.execute(
            "INSERT INTO lotes_bono (usuario_id, emision_id, cantidad, fecha_compra, precio_compra, tasa_compra, proximo_cupon)"
            " VALUES (%s, %s, %s, '2026-12-01', 9.9, 7, NULL)", (self.ids[usuario], self.emision_id, cantidad))

    def custodio(self, filas, hash_="a" * 64):
        """filas: [(usuario, simbolo, tipo, cantidad, fecha_corte)] en una misma carga."""
        carga_id = self.dueno.execute(
            "INSERT INTO cargas (tipo, formato, hash_contenido, estado, filas_total, filas_aceptadas, filas_duplicadas, errores_total)"
            " VALUES ('posiciones', 'csv', %s, 'procesada', %s, %s, 0, 0) RETURNING id", (hash_, len(filas), len(filas))).fetchone()["id"]
        for usuario, simbolo, tipo, cantidad, corte in filas:
            self.dueno.execute(
                "INSERT INTO posiciones_externas (carga_id, usuario_id, simbolo, tipo, cantidad, fecha_corte) VALUES (%s, %s, %s, %s, %s, %s)",
                (carga_id, self.ids[usuario], simbolo, tipo, cantidad, corte))

    def deposito(self, usuario, monto):
        self.dueno.execute("INSERT INTO movimientos_efectivo (usuario_id, fecha_hora, tipo, monto_mxn) VALUES (%s, now(), 'deposito', %s)",
                           (self.ids[usuario], monto))

    def correr(self, quien="root"):
        return self.cliente.post("/api/reconciliation/runs", headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    def consultar(self, ruta, quien="root"):
        return self.cliente.get(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    def tipos(self, cuerpo):
        return sorted((e["origen"], e["usuario"], e["simbolo"], e["tipo"]) for e in cuerpo["excepciones"])

    # --- libro y efectivo
    def test_si_todo_cuadra_no_hay_excepciones(self):
        self.compra("beto", "AAPL", 10)
        self.posicion("beto", "AAPL", 10)
        self.deposito("beto", 1000)
        r = self.correr()
        self.assertEqual(r.status_code, 201, r.get_json())
        cuerpo = r.get_json()
        self.assertEqual((cuerpo["excepciones"], cuerpo["criticas"], cuerpo["fecha_corte_custodio"]), ([], 0, None))
        self.assertEqual((cuerpo["revisadas"], cuerpo["coinciden"]), (3, 3))   # 1 posicion + 2 clientes en efectivo

    def test_una_posicion_distinta_a_lo_que_dice_el_historial(self):
        self.compra("beto", "AAPL", 10)
        self.posicion("beto", "AAPL", 9)
        cuerpo = self.correr().get_json()
        self.assertEqual(self.tipos(cuerpo), [("libro", "beto", "AAPL", "DESCUADRE_CANTIDAD")])
        exc = cuerpo["excepciones"][0]
        self.assertEqual((exc["esperado"], exc["encontrado"], exc["severidad"]), (10.0, 9.0, "critica"))
        self.assertEqual(cuerpo["criticas"], 1)

    def test_posicion_faltante_y_huerfana(self):
        self.compra("beto", "AAPL", 10)
        self.posicion("carla", "KO", 2)
        cuerpo = self.correr().get_json()
        self.assertEqual(self.tipos(cuerpo), [("libro", "beto", "AAPL", "POSICION_FALTANTE"), ("libro", "carla", "KO", "POSICION_HUERFANA")])

    def test_el_efectivo_que_no_cuadra_con_sus_movimientos(self):
        self.deposito("carla", 1000)
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("UPDATE usuarios SET efectivo_mxn = 900 WHERE usuario = 'carla'")
        self.dueno.execute("SET session_replication_role = origin")
        cuerpo = self.correr().get_json()
        self.assertEqual(self.tipos(cuerpo), [("efectivo", "carla", "MXN", "DESCUADRE_EFECTIVO")])
        self.assertEqual((cuerpo["excepciones"][0]["esperado"], cuerpo["excepciones"][0]["encontrado"]), (1000.0, 900.0))

    # --- custodio
    def test_sin_estado_del_custodio_solo_se_concilia_lo_propio(self):
        self.assertIsNone(self.correr().get_json()["fecha_corte_custodio"])

    def test_el_custodio_dice_otra_cantidad_de_acciones(self):
        self.compra("beto", "AAPL", 10)
        self.posicion("beto", "AAPL", 10)
        self.custodio([("beto", "AAPL", "accion", 12, "2026-12-01")])
        cuerpo = self.correr().get_json()
        self.assertEqual(self.tipos(cuerpo), [("custodio", "beto", "AAPL", "CUSTODIO_DIFIERE")])
        self.assertEqual((cuerpo["fecha_corte_custodio"], cuerpo["excepciones"][0]["clase"]), ("2026-12-01", "accion"))

    def test_los_bonos_vigentes_se_concilian_por_instrumento(self):
        self.lote("beto", 3)
        self.lote("beto", 2)
        self.custodio([("beto", "CETES28", "bono", 5, "2026-12-01")])
        self.assertEqual(self.correr().get_json()["excepciones"], [])
        self.custodio([("beto", "CETES28", "bono", 4, "2026-12-02")], hash_="b" * 64)
        cuerpo = self.correr().get_json()
        self.assertEqual((self.tipos(cuerpo), cuerpo["excepciones"][0]["clase"]), ([("custodio", "beto", "CETES28", "CUSTODIO_DIFIERE")], "bono"))

    def test_manda_el_estado_mas_reciente_del_custodio_y_solo_de_los_clientes_que_reporta(self):
        self.compra("beto", "AAPL", 10)
        self.posicion("beto", "AAPL", 10)
        self.compra("carla", "KO", 1)
        self.posicion("carla", "KO", 1)
        self.custodio([("beto", "AAPL", "accion", 12, "2026-11-30")], hash_="a" * 64)
        self.custodio([("beto", "AAPL", "accion", 10, "2026-12-01")], hash_="b" * 64)
        cuerpo = self.correr().get_json()
        self.assertEqual((cuerpo["excepciones"], cuerpo["fecha_corte_custodio"]), ([], "2026-12-01"))   # carla no esta en el estado: no se juzga

    def test_lo_que_solo_tiene_uno_de_los_dos(self):
        self.compra("beto", "AAPL", 10)
        self.posicion("beto", "AAPL", 10)
        self.custodio([("beto", "KO", "accion", 3, "2026-12-01")])
        self.assertEqual(self.tipos(self.correr().get_json()),
                         [("custodio", "beto", "AAPL", "SOLO_EN_DATIL"), ("custodio", "beto", "KO", "SOLO_EN_CUSTODIO")])

    # --- evidencia
    def test_cada_corrida_queda_guardada_con_sus_excepciones_y_en_la_auditoria(self):
        self.compra("beto", "AAPL", 10)
        corrida = self.correr().get_json()
        self.correr()
        lista = self.consultar("/api/reconciliation/runs").get_json()["runs"]
        self.assertEqual(len(lista), 2)
        self.assertEqual((lista[0]["id"] > lista[1]["id"], lista[1]["criticas"], "excepciones" in lista[0]), (True, 1, False))
        detalle = self.consultar(f"/api/reconciliation/runs/{corrida['id']}").get_json()
        self.assertEqual(self.tipos(detalle), self.tipos(corrida))
        self.assertEqual(self.consultar("/api/reconciliation/runs/9999").status_code, 404)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM auditoria_general WHERE accion = 'conciliacion'").fetchone()["n"], 2)
        self.assertEqual(corrida["ejecutada_por"], "root")

    # --- permisos
    def test_solo_el_admin_concilia_y_consulta(self):
        for quien in ("beto", "ana"):
            self.assertEqual(self.correr(quien).status_code, 403, quien)
            self.assertEqual(self.consultar("/api/reconciliation/runs", quien).status_code, 403, quien)
        self.assertEqual(self.cliente.post("/api/reconciliation/runs").status_code, 401)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM conciliaciones").fetchone()["n"], 0)


if __name__ == "__main__":
    unittest.main()
