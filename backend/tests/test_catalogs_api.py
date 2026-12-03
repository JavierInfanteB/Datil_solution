"""API de catalogos (/api/catalogs) contra PostgreSQL real: versionado, vigencia, responsable y calendario (RF-12).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_catalogs_api.py
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
CONCENTRADA = {"holdings": [{"symbol": "AAPL", "type": "accion", "currency": "USD", "value": 80000.0}], "cash": 20000.0, "portfolio_total": 100000.0}


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class CatalogosApiTest(unittest.TestCase):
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
        cls.app_conn = psycopg.connect(
            host=host, port=port, dbname=os.environ["TEST_DB_NAME"], user="datil_app", password=APP_PASSWORD,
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
        # Cada prueba parte de las versiones sembradas (v1.0.0 vigentes) y sin calendario ni auditoria.
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("DELETE FROM metodologias WHERE version <> 'v1.0.0'")
        self.dueno.execute("UPDATE metodologias SET vigente_hasta = NULL")
        self.dueno.execute("TRUNCATE dias_inhabiles, alertas_monitoreo_eventos, alertas_monitoreo, avisos, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")

    def llamar(self, quien, metodo, ruta, **kw):
        return getattr(self.cliente, metodo)(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"}, **kw)

    def nueva_version(self, clave="limites", cambios=None, cambio="minor", justificacion="Ajuste aprobado por el comité de riesgos", quien="root", **extra):
        cuerpo = {"parameters": cambios if cambios is not None else {"emisor_pct": 12}, "change": cambio, "justification": justificacion, **extra}
        return self.llamar(quien, "post", f"/api/catalogs/methodologies/{clave}", json=cuerpo)

    def vigentes(self, clave):
        return self.dueno.execute("SELECT version, vigente_desde, vigente_hasta FROM metodologias WHERE clave = %s AND vigente_hasta IS NULL", (clave,)).fetchall()

    # --- consulta
    def test_se_listan_las_vigentes_y_el_historial_de_una_clave(self):
        lista = self.llamar("root", "get", "/api/catalogs/methodologies").get_json()["methodologies"]
        self.assertEqual({m["clave"] for m in lista}, {"valoracion", "rendimiento", "idoneidad", "limites"})
        self.nueva_version()
        historial = self.llamar("root", "get", "/api/catalogs/methodologies/limites").get_json()["versions"]
        self.assertEqual([(v["version"], v["vigente_hasta"] is None) for v in historial], [("v1.1.0", True), ("v1.0.0", False)])
        self.assertEqual(self.llamar("root", "get", "/api/catalogs/methodologies/inventada").status_code, 404)

    # --- nueva version
    def test_una_version_nueva_cierra_la_anterior_registra_responsable_y_fusiona_los_parametros(self):
        r = self.nueva_version(cambios={"emisor_pct": 12, "sla_horas": {"critica": 2}})
        self.assertEqual(r.status_code, 201, r.get_json())
        nueva = r.get_json()
        self.assertEqual((nueva["version"], nueva["creada_por"], nueva["aprobada_por"], nueva["vigente_hasta"]), ("v1.1.0", "root", "root", None))
        self.assertEqual((nueva["parametros"]["emisor_pct"], nueva["parametros"]["sector_pct"], nueva["parametros"]["sla_horas"]["alta"]), (12, 35, 24))
        self.assertEqual(nueva["parametros"]["sla_horas"]["critica"], 2)
        self.assertEqual([v["version"] for v in self.vigentes("limites")], ["v1.1.0"])
        anterior = self.dueno.execute("SELECT parametros, vigente_hasta FROM metodologias WHERE version = 'v1.0.0' AND clave = 'limites'").fetchone()
        self.assertEqual((anterior["parametros"]["emisor_pct"], anterior["vigente_hasta"]), (15, date.today()))   # lo anterior queda intacto

    def test_el_tipo_de_cambio_numera_la_version(self):
        self.assertEqual(self.nueva_version(cambio="patch").get_json()["version"], "v1.0.1")
        self.assertEqual(self.nueva_version(cambio="major", cambios={"emisor_pct": 10}).get_json()["version"], "v2.0.0")

    def test_sin_justificacion_con_parametros_invalidos_o_sin_cambios_no_se_crea_nada(self):
        casos = [dict(justificacion="corta"), dict(cambios={"emisor_pct": 500}), dict(cambios={"sla_horas": {"critica": 999}}),
                 dict(cambios={}), dict(cambio="enorme"), dict(cambio=None)]
        for caso in casos:
            self.assertEqual(self.nueva_version(**caso).status_code, 400, caso)
        self.assertEqual([v["version"] for v in self.vigentes("limites")], ["v1.0.0"])
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM metodologias WHERE clave = 'limites'").fetchone()["n"], 1)

    def test_la_idoneidad_valida_que_la_matriz_siga_coherente(self):
        malo = {"matriz": {"conservador": {"nivel_maximo": 5}}}
        self.assertEqual(self.nueva_version("idoneidad", malo).status_code, 400)
        bueno = {"matriz": {"balanceado": {"renta_variable_max_pct": 45}}}
        r = self.nueva_version("idoneidad", bueno)
        self.assertEqual((r.status_code, r.get_json()["parametros"]["matriz"]["balanceado"]["nivel_maximo"]), (201, 3))

    def test_cada_cambio_queda_en_la_auditoria_con_su_justificacion(self):
        self.nueva_version(justificacion="Ajuste aprobado por el comité de riesgos")
        fila = self.dueno.execute("SELECT despues FROM auditoria_general WHERE accion = 'metodologia_version'").fetchone()
        self.assertEqual((fila["despues"]["de"], fila["despues"]["a"], fila["despues"]["cambios"]), ("v1.0.0", "v1.1.0", {"emisor_pct": 12}))
        self.assertIn("comité", fila["despues"]["justificacion"])

    def test_la_cuenta_de_la_aplicacion_no_puede_reescribir_una_version_ya_publicada(self):
        for sql in ("UPDATE metodologias SET parametros = '{}' WHERE clave = 'limites'", "DELETE FROM metodologias WHERE clave = 'limites'"):
            with self.assertRaises(errors.InsufficientPrivilege, msg=sql):
                self.app_conn.execute(sql)

    def test_el_resto_del_sistema_usa_la_version_nueva_de_inmediato(self):
        with mock.patch("modules.monitoring.build_portfolio_view", return_value=CONCENTRADA):
            antes = self.llamar("root", "post", "/api/monitoring/scan?client=beto").get_json()["nuevas"]
        self.assertIn("CONCENTRACION_EMISOR", {a["regla"] for a in antes})
        self.assertEqual(self.nueva_version(cambios={"emisor_pct": 90}).status_code, 201)
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE alertas_monitoreo_eventos, alertas_monitoreo RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")
        with mock.patch("modules.monitoring.build_portfolio_view", return_value=CONCENTRADA):
            despues = self.llamar("root", "post", "/api/monitoring/scan?client=beto").get_json()["nuevas"]
        self.assertNotIn("CONCENTRACION_EMISOR", {a["regla"] for a in despues})
        self.assertEqual({a["metodologia_version"] for a in despues}, {"v1.1.0"})

    # --- permisos
    def test_solo_el_admin_administra_catalogos(self):
        for quien in ("ana", "beto"):
            self.assertEqual(self.llamar(quien, "get", "/api/catalogs/methodologies").status_code, 403, quien)
            self.assertEqual(self.nueva_version(quien=quien).status_code, 403, quien)
            self.assertEqual(self.llamar(quien, "post", "/api/catalogs/calendar", json={"date": "2026-12-25", "description": "Navidad"}).status_code, 403)
        self.assertEqual(self.cliente.get("/api/catalogs/methodologies").status_code, 401)
        self.assertEqual([v["version"] for v in self.vigentes("limites")], ["v1.0.0"])

    # --- calendario
    def test_agregar_y_consultar_dias_inhabiles(self):
        r = self.llamar("root", "post", "/api/catalogs/calendar", json={"date": "2026-12-25", "description": "Navidad"})
        self.assertEqual((r.status_code, r.get_json()["date"]), (201, "2026-12-25"))
        self.assertEqual(self.llamar("root", "post", "/api/catalogs/calendar", json={"date": "2026-12-25", "description": "Navidad"}).status_code, 409)
        lista = self.llamar("root", "get", "/api/catalogs/calendar?year=2026").get_json()
        self.assertEqual((lista["year"], lista["holidays"]), (2026, [{"fecha": "2026-12-25", "descripcion": "Navidad"}]))
        self.assertEqual(self.llamar("root", "get", "/api/catalogs/calendar?year=2027").get_json()["holidays"], [])
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM auditoria_general WHERE accion = 'calendario_dia_inhabil'").fetchone()["n"], 1)

    def test_datos_invalidos_del_calendario(self):
        for cuerpo in ({"date": "ayer", "description": "x"}, {"date": "2026-12-25"}, {"date": "2026-12-25", "description": "x" * 101}, {}):
            self.assertEqual(self.llamar("root", "post", "/api/catalogs/calendar", json=cuerpo).status_code, 400, cuerpo)
        self.assertEqual(self.llamar("root", "get", "/api/catalogs/calendar?year=abc").status_code, 400)


if __name__ == "__main__":
    unittest.main()
