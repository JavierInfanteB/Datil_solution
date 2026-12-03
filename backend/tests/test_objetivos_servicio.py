"""Objetivos de servicio (criterio de aceptacion 9): tiempos objetivo con el volumen esperado y comportamiento ante la caida de la base.

Los objetivos son los de docs/objetivos-de-servicio.md; aqui se comprueban contra PostgreSQL real con el volumen de referencia
(500 clientes, 200 de ellos de un consultor, 1,000 alertas abiertas y una carga del maximo de filas). Los tiempos son del
servidor de pruebas, sin red: miden la aplicacion y su SQL, no el navegador ni la red del cliente.

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_objetivos_servicio.py
"""
import io
import os
import sys
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"

# Objetivos (segundos) con el volumen de referencia. Mismos valores que docs/objetivos-de-servicio.md.
CLIENTES, CLIENTES_DEL_CONSULTOR, ALERTAS = 500, 200, 1000
FILAS_DE_CARGA = 5000                 # el maximo que acepta una carga
OBJETIVO_TABLERO_ADMIN_S = 2.0
OBJETIVO_TABLERO_CONSULTOR_S = 2.0
OBJETIVO_EXPORTACION_S = 3.0
OBJETIVO_CARGA_MASIVA_S = 10.0
OBJETIVO_CARGA_REPETIDA_S = 3.0
OBJETIVO_SALUD_S = 0.5
OBJETIVO_SALUD_CON_BASE_CAIDA_S = 5.0


def medir(funcion):
    inicio = time.perf_counter()
    resultado = funcion()
    return resultado, time.perf_counter() - inicio


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class ObjetivosDeServicioTest(unittest.TestCase):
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
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]
        cls._sembrar_clientes()

        import app as aplicacion
        from auth.jwt_handler import create_token
        cls.cliente = aplicacion.app.test_client()
        cls.tokens = {}
        for usuario, rol in (("root", "admin"), ("ana", "consultor")):
            with aplicacion.app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
                cls.tokens[usuario] = create_token(cls.ids[usuario], usuario, rol)

    @classmethod
    def _sembrar_clientes(cls):
        q = cls.dueno.execute
        q("INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
          " SELECT 'cliente' || n, 'Cliente ' || n, 'x', 'usuario', (SELECT id FROM puestos WHERE nombre = 'Inversionista')"
          " FROM generate_series(1, %s) n", (CLIENTES,))
        q("INSERT INTO asignaciones_consultor (cliente_id, consultor_id, desde)"
          " SELECT id, %s, '2026-01-01' FROM usuarios WHERE usuario LIKE 'cliente%%' ORDER BY id LIMIT %s", (cls.ids["ana"], CLIENTES_DEL_CONSULTOR))
        q("INSERT INTO cortes_valoracion (usuario_id, fecha_corte, metodologia_id, patrimonio_mxn, efectivo_mxn, invertido_mxn, calidad)"
          " SELECT u.id, CURRENT_DATE, (SELECT id FROM metodologias WHERE clave = 'valoracion' AND vigente_hasta IS NULL),"
          " 100000 + u.id, 1000, 99000 + u.id, 'completa' FROM usuarios u WHERE u.usuario LIKE 'cliente%'")
        q("INSERT INTO perfiles_riesgo (usuario_id, categoria, categoria_por_puntaje, puntaje, respuestas, horizonte_anios, necesidad_liquidez,"
          " conocimiento, fuente, consentimiento_en, metodologia_id, vigente_hasta)"
          " SELECT u.id, 'moderado', 'moderado', 50, '{}', 5, 'media', 'intermedio', 'cliente', now(),"
          " (SELECT id FROM metodologias WHERE clave = 'idoneidad' AND vigente_hasta IS NULL), now() + interval '1 year'"
          " FROM usuarios u WHERE u.usuario LIKE 'cliente%'")
        q("INSERT INTO alertas_monitoreo (usuario_id, regla, clave, prioridad, mensaje, metodologia_id, vence_sla_en)"
          " SELECT u.id, 'CONCENTRACION_EMISOR', 'e' || k, CASE k WHEN 1 THEN 'critica' ELSE 'media' END, 'Alerta de volumen',"
          " (SELECT id FROM metodologias WHERE clave = 'limites' AND vigente_hasta IS NULL), now() + interval '3 days'"
          " FROM usuarios u, generate_series(1, %s) k WHERE u.usuario LIKE 'cliente%%'", (ALERTAS // CLIENTES,))
        q("INSERT INTO series_mercado (fuente, codigo, nombre, frecuencia, moneda) VALUES ('banxico', 'SFVOL', 'Serie de volumen', 'diaria', 'MXN')")

    @classmethod
    def tearDownClass(cls):
        cls.dueno.close()

    def pedir(self, quien, ruta):
        return self.cliente.get(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    def subir(self, contenido):
        return self.cliente.post("/api/ingestion/uploads", headers={"Authorization": f"Bearer {self.tokens['root']}"},
                                 content_type="multipart/form-data", data={"type": "precios", "file": (io.BytesIO(contenido), "precios.csv")})

    def dentro_del_objetivo(self, segundos, objetivo, que):
        print(f"\n  {que}: {segundos:.2f} s (objetivo {objetivo:.1f} s)", end="")
        self.assertLessEqual(segundos, objetivo, f"{que} tardo {segundos:.2f} s y el objetivo es {objetivo:.1f} s")

    # ------------------------------------------------------------------ consultas y tableros
    def test_el_volumen_de_referencia_esta_sembrado(self):
        self.assertEqual(CLIENTES, self.dueno.execute("SELECT count(*) AS n FROM usuarios WHERE rol = 'usuario'").fetchone()["n"])
        self.assertEqual(ALERTAS, self.dueno.execute("SELECT count(*) AS n FROM alertas_monitoreo").fetchone()["n"])

    def test_tablero_del_administrador_con_todos_los_clientes(self):
        respuesta, segundos = medir(lambda: self.pedir("root", "/api/tablero"))
        self.assertEqual(200, respuesta.status_code)
        self.assertEqual(CLIENTES, len(respuesta.get_json()["clientes"]))
        self.dentro_del_objetivo(segundos, OBJETIVO_TABLERO_ADMIN_S, f"Tablero del administrador ({CLIENTES} clientes)")

    def test_tablero_del_consultor_solo_con_sus_clientes(self):
        respuesta, segundos = medir(lambda: self.pedir("ana", "/api/tablero"))
        self.assertEqual(200, respuesta.status_code)
        self.assertEqual(CLIENTES_DEL_CONSULTOR, len(respuesta.get_json()["clientes"]))
        self.dentro_del_objetivo(segundos, OBJETIVO_TABLERO_CONSULTOR_S, f"Tablero del consultor ({CLIENTES_DEL_CONSULTOR} clientes)")

    def test_exportacion_del_tablero(self):
        respuesta, segundos = medir(lambda: self.pedir("root", "/api/tablero/export"))
        self.assertEqual(200, respuesta.status_code)
        self.assertGreater(len(respuesta.data), CLIENTES * 20)
        self.dentro_del_objetivo(segundos, OBJETIVO_EXPORTACION_S, f"Exportacion del tablero ({CLIENTES} clientes)")

    # ------------------------------------------------------------------ cargas masivas
    def test_carga_masiva_del_maximo_de_filas_y_su_repeticion(self):
        inicio = date(2012, 1, 1)
        contenido = "\n".join(["fuente,codigo,fecha,valor", *(f"banxico,SFVOL,{inicio + timedelta(days=i)},{10 + i / 1000:.3f}" for i in range(FILAS_DE_CARGA))]).encode()
        respuesta, segundos = medir(lambda: self.subir(contenido))
        self.assertEqual(201, respuesta.status_code, respuesta.get_data(as_text=True)[:300])
        self.assertEqual(FILAS_DE_CARGA, self.dueno.execute("SELECT count(*) AS n FROM datos_mercado").fetchone()["n"])
        self.dentro_del_objetivo(segundos, OBJETIVO_CARGA_MASIVA_S, f"Carga de {FILAS_DE_CARGA} filas")
        repetida, segundos = medir(lambda: self.subir(contenido))
        self.assertEqual(FILAS_DE_CARGA, self.dueno.execute("SELECT count(*) AS n FROM datos_mercado").fetchone()["n"])
        self.assertLess(repetida.status_code, 300)
        self.dentro_del_objetivo(segundos, OBJETIVO_CARGA_REPETIDA_S, "Misma carga repetida (idempotente)")

    # ------------------------------------------------------------------ disponibilidad
    def test_salud_responde_rapido_con_la_base_arriba(self):
        respuesta, segundos = medir(lambda: self.cliente.get("/api/health"))
        self.assertEqual((200, "ok", "up"), (respuesta.status_code, respuesta.get_json()["status"], respuesta.get_json()["database"]))
        self.dentro_del_objetivo(segundos, OBJETIVO_SALUD_S, "Salud con la base arriba")

    def test_salud_avisa_degradado_y_no_se_cuelga_si_la_base_cae(self):
        from db import connection
        with mock.patch.object(connection, "fetch_one", side_effect=connection.DatabaseUnavailable("sin base")):
            respuesta, segundos = medir(lambda: self.cliente.get("/api/health"))
        self.assertEqual((503, "degraded", "down"), (respuesta.status_code, respuesta.get_json()["status"], respuesta.get_json()["database"]))
        self.dentro_del_objetivo(segundos, OBJETIVO_SALUD_CON_BASE_CAIDA_S, "Salud con la base caida")

    def test_una_consulta_con_la_base_caida_responde_error_controlado(self):
        from db import connection
        with mock.patch.object(connection, "fetch_all", side_effect=connection.DatabaseUnavailable("sin base")), \
                mock.patch.object(connection, "fetch_one", side_effect=connection.DatabaseUnavailable("sin base")):
            respuesta = self.pedir("root", "/api/tablero")
        self.assertIn(respuesta.status_code, (500, 503))
        self.assertNotIn("Traceback", respuesta.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
