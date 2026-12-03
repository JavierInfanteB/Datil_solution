"""Esquema de cargas, posiciones del custodio y conciliaciones (migracion 150, RF-02 y RF-03).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`). Variables: TEST_DB_HOST, TEST_DB_PORT,
POSTGRES_USER y POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_cargas_db.py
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
HASH_A, HASH_B = "a" * 64, "b" * 64


def conectar(usuario, clave):
    return psycopg.connect(
        host=os.environ.get("TEST_DB_HOST", "localhost"), port=os.environ.get("TEST_DB_PORT", "5432"),
        dbname=os.environ["TEST_DB_NAME"], user=usuario, password=clave,
        options="-c search_path=datil,public -c timezone=UTC", autocommit=True, row_factory=dict_row)


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class CargasDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATIL_APP_PASSWORD"], os.environ["DATIL_READONLY_PASSWORD"] = APP_PASSWORD, RO_PASSWORD
        cls.dueno = conectar(os.environ.get("POSTGRES_USER", "datil_owner"), os.environ.get("POSTGRES_PASSWORD", ""))
        cls.dueno.execute("DROP SCHEMA IF EXISTS datil CASCADE")
        run_migrations.apply_schema(cls.dueno)
        cls.app = conectar("datil_app", APP_PASSWORD)
        ids = {}
        for usuario, rol in (("beto", "usuario"), ("ana", "consultor"), ("root", "admin")):
            ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol) VALUES (%s, %s, 'x', %s) RETURNING id",
                (usuario, usuario, rol)).fetchone()["id"]
        cls.ids = ids

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls.dueno.close()

    def setUp(self):
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE conciliacion_excepciones, conciliaciones, posiciones_externas, cargas RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = DEFAULT")

    def carga(self, conexion=None, tipo="precios", hash_=HASH_A, estado="procesada", errores_total=0, enviado_por=None):
        return (conexion or self.app).execute(
            "INSERT INTO cargas (tipo, formato, nombre_archivo, hash_contenido, estado, filas_total, filas_aceptadas, filas_duplicadas,"
            " errores_total, errores, enviado_por) VALUES (%s, 'csv', 'a.csv', %s, %s, 3, 3, 0, %s, '[]', %s) RETURNING id",
            (tipo, hash_, estado, errores_total, enviado_por or self.ids["root"])).fetchone()["id"]

    def test_la_aplicacion_inserta_una_carga_pero_no_la_edita_ni_la_borra(self):
        carga_id = self.carga()
        with self.assertRaises(errors.InsufficientPrivilege):
            self.app.execute("UPDATE cargas SET estado = 'rechazada' WHERE id = %s", (carga_id,))
        with self.assertRaises(errors.InsufficientPrivilege):
            self.app.execute("DELETE FROM cargas WHERE id = %s", (carga_id,))

    def test_el_dueno_tampoco_puede_editarla_por_el_trigger(self):
        carga_id = self.carga()
        with self.assertRaises(errors.InsufficientPrivilege):
            self.dueno.execute("UPDATE cargas SET filas_total = 9 WHERE id = %s", (carga_id,))

    def test_el_mismo_archivo_procesado_no_se_acepta_dos_veces(self):
        self.carga()
        with self.assertRaises(errors.UniqueViolation):
            self.carga()

    def test_el_mismo_contenido_en_otro_tipo_o_otro_contenido_si_se_acepta(self):
        self.carga(tipo="precios", hash_=HASH_A)
        self.carga(tipo="movimientos", hash_=HASH_A)
        self.carga(tipo="precios", hash_=HASH_B)

    def test_un_archivo_rechazado_se_puede_reenviar_ya_corregido_y_luego_procesar(self):
        self.carga(estado="rechazada", errores_total=2)
        self.carga(estado="rechazada", errores_total=1)
        self.carga(estado="procesada")

    def test_el_estado_debe_decir_la_verdad_sobre_los_errores(self):
        with self.assertRaises(errors.CheckViolation):
            self.carga(estado="procesada", errores_total=1)
        with self.assertRaises(errors.CheckViolation):
            self.carga(hash_=HASH_B, estado="rechazada", errores_total=0)

    def test_tipo_invalido(self):
        with self.assertRaises(errors.CheckViolation):
            self.carga(tipo="pedidos")

    def posicion_externa(self, usuario, carga_id, cantidad=5):
        return self.app.execute(
            "INSERT INTO posiciones_externas (carga_id, usuario_id, simbolo, tipo, cantidad, fecha_corte, costo_mxn)"
            " VALUES (%s, %s, 'AAPL', 'accion', %s, DATE '2026-12-01', 100) RETURNING id",
            (carga_id, self.ids[usuario], cantidad)).fetchone()["id"]

    def test_las_posiciones_del_custodio_son_solo_de_clientes_y_de_solo_insercion(self):
        carga_id = self.carga(tipo="posiciones")
        pos_id = self.posicion_externa("beto", carga_id)
        for otro in ("ana", "root"):
            with self.assertRaises(errors.CheckViolation, msg=otro):
                self.posicion_externa(otro, carga_id)
        with self.assertRaises(errors.InsufficientPrivilege):
            self.app.execute("UPDATE posiciones_externas SET cantidad = 1 WHERE id = %s", (pos_id,))
        with self.assertRaises(errors.CheckViolation):
            self.posicion_externa("beto", carga_id, cantidad=-1)

    def conciliacion(self):
        return self.app.execute(
            "INSERT INTO conciliaciones (ejecutada_por, revisadas, coinciden, criticas) VALUES (%s, 3, 2, 1) RETURNING id",
            (self.ids["root"],)).fetchone()["id"]

    def test_la_conciliacion_y_sus_excepciones_quedan_como_evidencia(self):
        conc_id = self.conciliacion()
        exc_id = self.app.execute(
            "INSERT INTO conciliacion_excepciones (conciliacion_id, origen, usuario_id, simbolo, clase, tipo, severidad, esperado,"
            " encontrado, mensaje) VALUES (%s, 'libro', %s, 'AAPL', NULL, 'DESCUADRE_CANTIDAD', 'critica', 10, 9, 'x') RETURNING id",
            (conc_id, self.ids["beto"])).fetchone()["id"]
        for tabla, ident in (("conciliaciones", conc_id), ("conciliacion_excepciones", exc_id)):
            with self.assertRaises(errors.InsufficientPrivilege, msg=tabla):
                self.app.execute(f"DELETE FROM {tabla} WHERE id = %s", (ident,))
        with self.assertRaises(errors.CheckViolation):
            self.app.execute(
                "INSERT INTO conciliacion_excepciones (conciliacion_id, origen, usuario_id, simbolo, tipo, severidad, mensaje)"
                " VALUES (%s, 'otro', %s, 'X', 'T', 'critica', 'm')", (conc_id, self.ids["beto"]))

    def test_el_solo_lectura_ve_las_tablas_nuevas_y_no_escribe(self):
        ro = conectar("datil_readonly", RO_PASSWORD)
        try:
            for tabla in ("cargas", "posiciones_externas", "conciliaciones", "conciliacion_excepciones"):
                ro.execute(f"SELECT count(*) FROM {tabla}")
            with self.assertRaises(errors.InsufficientPrivilege):
                ro.execute("INSERT INTO conciliaciones (revisadas, coinciden, criticas) VALUES (0, 0, 0)")
        finally:
            ro.close()


if __name__ == "__main__":
    unittest.main()
