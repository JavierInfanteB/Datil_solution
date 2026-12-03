"""API de consulta y exportacion de la bitacora (/api/audit) contra PostgreSQL real (RF-11).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_auditoria_api.py
"""
import csv
import hashlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class AuditoriaApiTest(unittest.TestCase):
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
        cls.app_conn = psycopg.connect(host=host, port=port, dbname=os.environ["TEST_DB_NAME"], user="datil_app", password=APP_PASSWORD,
                                       options="-c search_path=datil,public", autocommit=True, row_factory=dict_row)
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
        cls.app_conn.close()
        cls.dueno.close()

    def setUp(self):
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE auditoria_general, intentos_login RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")
        for fecha, actor, cliente, accion, resultado, motivo in (
                ("2026-11-01 10:00+00", "root", "beto", "compra", "exito", None),
                ("2026-11-15 10:00+00", "ana", "beto", "corte_valoracion", "exito", None),
                ("2026-11-30 23:30+00", "root", None, "carga_datos", "exito", None),
                ("2026-12-01 09:00+00", "beto", None, "acceso_denegado", "error", "falta el permiso x"),
                ("2026-12-02 09:00+00", "root", "beto", "=cmd()", "exito", "=HYPERLINK(\"http://malo\")")):
            self.dueno.execute(
                "INSERT INTO auditoria_general (fecha_hora, usuario_id, cliente_id, accion, objeto_tipo, resultado, motivo, despues)"
                " VALUES (%s, %s, %s, %s, 'prueba', %s, %s, %s)",
                (fecha, self.ids[actor], self.ids[cliente] if cliente else None, accion, resultado, motivo, Jsonb({"n": 1})))
        self.dueno.execute("INSERT INTO intentos_login (usuario_escrito, usuario_id, fecha_hora, exitoso, ip) VALUES ('beto', %s, '2026-12-01 08:00+00', TRUE, '1.1.1.1')", (self.ids["beto"],))
        self.dueno.execute("INSERT INTO intentos_login (usuario_escrito, fecha_hora, exitoso, ip, motivo_fallo) VALUES ('intruso', '2026-12-01 08:05+00', FALSE, '2.2.2.2', 'clave incorrecta')")

    def get(self, ruta, quien="root"):
        return self.cliente.get(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    # --- consulta
    def test_lista_lo_mas_reciente_primero_con_el_total(self):
        cuerpo = self.get("/api/audit/events").get_json()
        self.assertEqual((cuerpo["total"], cuerpo["source"], len(cuerpo["events"])), (5, "changes", 5))
        self.assertEqual([e["accion"] for e in cuerpo["events"]][:2], ["=cmd()", "acceso_denegado"])
        self.assertEqual((cuerpo["events"][-1]["usuario"], cuerpo["events"][-1]["cliente"]), ("root", "beto"))

    def test_filtros_por_accion_usuario_cliente_resultado_y_fechas_inclusivas(self):
        def acciones(consulta):
            return sorted(e["accion"] for e in self.get(f"/api/audit/events?{consulta}").get_json()["events"])
        self.assertEqual(acciones("action=compra"), ["compra"])
        self.assertEqual(acciones("user=ana"), ["corte_valoracion"])
        self.assertEqual(acciones("client=beto"), ["=cmd()", "compra", "corte_valoracion"])
        self.assertEqual(acciones("result=error"), ["acceso_denegado"])
        self.assertEqual(acciones("from=2026-11-30&to=2026-11-30"), ["carga_datos"])        # el dia final entra completo (23:30)
        self.assertEqual(acciones("from=2026-12-01&user=root"), ["=cmd()"])

    def test_paginacion(self):
        pagina = self.get("/api/audit/events?limit=2&offset=2").get_json()
        self.assertEqual((pagina["total"], len(pagina["events"]), pagina["offset"]), (5, 2, 2))
        self.assertEqual([e["accion"] for e in pagina["events"]], ["carga_datos", "corte_valoracion"])

    def test_parametros_invalidos(self):
        for consulta in ("from=ayer", "to=2026-13-01", "from=2026-12-02&to=2026-12-01", "result=otro", "limit=0", "limit=501", "limit=x", "offset=-1",
                         "source=otro", "action=" + "x" * 51):
            self.assertEqual(self.get(f"/api/audit/events?{consulta}").status_code, 400, consulta)

    def test_los_accesos_salen_con_la_misma_forma(self):
        cuerpo = self.get("/api/audit/events?source=access").get_json()
        self.assertEqual(cuerpo["total"], 2)
        fallido = next(e for e in cuerpo["events"] if e["accion"] == "login_fallido")
        self.assertEqual((fallido["usuario"], fallido["resultado"], fallido["motivo"], fallido["ip"]), ("intruso", "error", "clave incorrecta", "2.2.2.2"))
        self.assertEqual([e["accion"] for e in self.get("/api/audit/events?source=access&result=exito").get_json()["events"]], ["login_exitoso"])
        self.assertEqual(self.get("/api/audit/events?source=access&client=beto").get_json()["total"], 0)

    # --- exportacion
    def test_la_exportacion_csv_trae_la_huella_neutraliza_formulas_y_queda_registrada(self):
        r = self.get("/api/audit/export?format=csv&from=2026-11-01&to=2026-12-31")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/csv"))
        self.assertIn("attachment; filename=\"auditoria-", r.headers["Content-Disposition"])
        self.assertEqual(r.headers["X-Content-SHA256"], hashlib.sha256(r.data).hexdigest())
        filas = list(csv.DictReader(io.StringIO(r.data.decode("utf-8"), newline="")))
        self.assertEqual((r.headers["X-Row-Count"], len(filas), [f["id"] for f in filas]), ("5", 5, ["1", "2", "3", "4", "5"]))   # cronologico
        peligrosa = filas[-1]
        self.assertEqual((peligrosa["accion"], peligrosa["motivo"]), ("'=cmd()", "'=HYPERLINK(\"http://malo\")"))
        self.assertEqual(json.loads(filas[0]["despues"]), {"n": 1})
        registro = self.dueno.execute("SELECT usuario_id, despues FROM auditoria_general WHERE accion = 'exportacion_auditoria'").fetchone()
        self.assertEqual((registro["usuario_id"], registro["despues"]["sha256"], registro["despues"]["filas"], registro["despues"]["filtros"]["desde"]),
                         (self.ids["root"], r.headers["X-Content-SHA256"], 5, "2026-11-01"))

    def test_la_exportacion_no_incluye_su_propio_registro_pero_la_siguiente_si(self):
        self.get("/api/audit/export")
        segunda = self.get("/api/audit/export?format=json")
        datos = json.loads(segunda.data)
        self.assertEqual((len(datos), datos[-1]["accion"]), (6, "exportacion_auditoria"))
        self.assertEqual(segunda.headers["Content-Type"], "application/json")

    def test_exportar_los_accesos_y_con_filtros(self):
        r = self.get("/api/audit/export?source=access")
        self.assertIn("accesos-", r.headers["Content-Disposition"])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(r.data.decode("utf-8"), newline="")))), 2)
        self.assertEqual(self.get("/api/audit/export?action=compra").headers["X-Row-Count"], "1")

    def test_exportaciones_invalidas_o_demasiado_grandes(self):
        self.assertEqual(self.get("/api/audit/export?format=xml").status_code, 400)
        self.assertEqual(self.get("/api/audit/export?from=mal").status_code, 400)
        with mock.patch("modules.audit_log.MAX_EXPORTACION", 3):
            r = self.get("/api/audit/export")
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM auditoria_general WHERE accion = 'exportacion_auditoria'").fetchone()["n"], 0)

    # --- proteccion y permisos
    def test_la_bitacora_no_se_puede_editar_ni_borrar_ni_con_la_cuenta_de_la_aplicacion_ni_como_dueno(self):
        for conexion, tipo in ((self.app_conn, errors.InsufficientPrivilege), (self.dueno, errors.InsufficientPrivilege)):
            for sql in ("UPDATE auditoria_general SET accion = 'x'", "DELETE FROM auditoria_general", "TRUNCATE auditoria_general"):
                with self.assertRaises(tipo, msg=sql):
                    conexion.execute(sql)

    def test_ninguna_tabla_de_evidencia_se_puede_vaciar_con_truncate(self):
        tablas = ("auditoria_general", "transacciones", "movimientos_efectivo", "cortes_valoracion", "cortes_valoracion_posiciones", "perfiles_riesgo",
                  "excepciones_idoneidad", "cargas", "posiciones_externas", "conciliaciones", "conciliacion_excepciones", "alertas_monitoreo_eventos")
        for tabla in tablas:
            with self.assertRaises(errors.InsufficientPrivilege, msg=tabla):
                self.dueno.execute(f"TRUNCATE {tabla} CASCADE")

    def test_solo_el_admin_consulta_y_exporta(self):
        for quien in ("ana", "beto"):
            self.assertEqual(self.get("/api/audit/events", quien).status_code, 403, quien)
            self.assertEqual(self.get("/api/audit/export", quien).status_code, 403, quien)
        self.assertEqual(self.cliente.get("/api/audit/events").status_code, 401)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM auditoria_general WHERE accion = 'exportacion_auditoria'").fetchone()["n"], 0)


if __name__ == "__main__":
    unittest.main()
