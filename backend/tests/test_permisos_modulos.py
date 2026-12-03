"""Los modulos nuevos llegan a cada rol por /api/permissions/me (migracion 180 y catalogo de modulos)."""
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
class PermisosModulosTest(unittest.TestCase):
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

    def permisos(self, quien):
        r = self.cliente.get("/api/permissions/me", headers={"Authorization": f"Bearer {self.tokens[quien]}"})
        self.assertEqual(r.status_code, 200)
        return set(r.get_json()["modules"])

    def test_el_cliente_ve_perfil_rendimiento_y_monitoreo_pero_no_operaciones(self):
        p = self.permisos("beto")
        self.assertTrue({"perfil", "rendimiento", "monitoreo"} <= p)
        self.assertNotIn("operaciones", p)

    def test_el_consultor_ve_monitoreo_y_no_los_modulos_del_cliente_ni_operaciones(self):
        p = self.permisos("ana")
        self.assertIn("monitoreo", p)
        self.assertFalse({"perfil", "rendimiento", "operaciones"} & p)

    def test_el_admin_ve_operaciones_y_monitoreo_y_no_los_modulos_personales_del_cliente(self):
        p = self.permisos("root")
        self.assertTrue({"operaciones", "monitoreo"} <= p)
        self.assertFalse({"perfil", "rendimiento"} & p)

    def test_las_secciones_de_los_modulos_nuevos_son_concedibles(self):
        from modules.permissions import AVAILABLE_PERMISSIONS
        self.assertTrue({"operaciones.auditoria", "operaciones.cargas", "rendimiento.comparar"} <= AVAILABLE_PERMISSIONS)

    def test_aplicar_dos_veces_la_migracion_no_duplica_permisos(self):
        self.dueno.execute(Path(ROOT / "database" / "schema" / "180_permisos_modulos_nuevos.sql").read_text(encoding="utf-8"))
        permisos = self.dueno.execute("SELECT permisos FROM puestos WHERE nombre = 'Inversionista'").fetchone()["permisos"]
        self.assertEqual(len(permisos), len(set(permisos)))


if __name__ == "__main__":
    unittest.main()
