"""API del tablero por rol (/api/tablero) contra PostgreSQL real (RF-08, criterio 7).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_tablero_api.py
"""
import csv
import hashlib
import io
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
VISTA = {"portfolio_total": 150000.0, "invested_total": 100000.0, "cash": 50000.0, "holdings_count": 2, "incomplete": False,
         "holdings": [], "bonds": [], "stocks": []}
HOY = date.today().isoformat()


class TableroApi(unittest.TestCase):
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
                                     ("carla", "usuario", "Inversionista"), ("dora", "usuario", "Inversionista")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]
        for cliente in ("beto", "carla"):   # dora es de otro consultor: ana no debe verla
            cls.dueno.execute("INSERT INTO asignaciones_consultor (cliente_id, consultor_id, desde) VALUES (%s, %s, '2026-01-01')",
                              (cls.ids[cliente], cls.ids["ana"]))
        cls.metodologia = cls.dueno.execute("SELECT id FROM metodologias WHERE clave = 'valoracion' AND vigente_hasta IS NULL").fetchone()["id"]

        import app as aplicacion
        from auth.jwt_handler import create_token
        cls.cliente = aplicacion.app.test_client()
        cls.tokens = {}
        for usuario, rol in (("root", "admin"), ("ana", "consultor"), ("beto", "usuario"), ("carla", "usuario"), ("dora", "usuario")):
            with aplicacion.app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
                cls.tokens[usuario] = create_token(cls.ids[usuario], usuario, rol)

    @classmethod
    def tearDownClass(cls):
        cls.dueno.close()

    def setUp(self):
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE alertas_monitoreo, perfiles_riesgo, cortes_valoracion, conciliacion_excepciones, conciliaciones,"
                           " cargas, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")

    # --- datos
    def corte(self, usuario, dia="2026-12-01", patrimonio=100000, calidad="completa"):
        self.dueno.execute(
            "INSERT INTO cortes_valoracion (usuario_id, fecha_corte, metodologia_id, patrimonio_mxn, efectivo_mxn, invertido_mxn, calidad)"
            " VALUES (%s, %s, %s, %s, 0, %s, %s)", (self.ids[usuario], dia, self.metodologia, patrimonio, patrimonio, calidad))

    def perfil(self, usuario, dias=200):
        self.dueno.execute(
            "INSERT INTO perfiles_riesgo (usuario_id, categoria, categoria_por_puntaje, puntaje, respuestas, horizonte_anios, necesidad_liquidez,"
            " conocimiento, fuente, consentimiento_en, metodologia_id, creado_en, vigente_hasta)"
            " VALUES (%s, 'moderado', 'moderado', 50, '{}', 5, 'media', 'intermedio', 'cliente', now() - interval '10 days', %s,"
            " now() - interval '10 days', now() + make_interval(days => %s))", (self.ids[usuario], self.metodologia, dias))

    def alerta(self, usuario, prioridad="media", vencida=False, regla="SIN_PERFIL"):
        creada, vence = ("48 hours", "-24 hours") if vencida else ("1 hour", "24 hours")
        self.dueno.execute(
            "INSERT INTO alertas_monitoreo (usuario_id, regla, clave, prioridad, mensaje, metodologia_id, creada_en, vence_sla_en)"
            " VALUES (%s, %s, 'k', %s, 'mensaje', %s, now() - %s::interval, now() + %s::interval)",
            (self.ids[usuario], regla, prioridad, self.metodologia, creada, vence))

    def conciliar(self, con_diferencia_de=None):
        corrida = self.dueno.execute("INSERT INTO conciliaciones (revisadas, coinciden, criticas) VALUES (1, 0, %s) RETURNING id",
                                     (1 if con_diferencia_de else 0,)).fetchone()["id"]
        if con_diferencia_de:
            self.dueno.execute(
                "INSERT INTO conciliacion_excepciones (conciliacion_id, origen, usuario_id, simbolo, tipo, severidad, mensaje)"
                " VALUES (%s, 'custodio', %s, 'AAPL', 'DIFERENCIA', 'critica', 'no coincide')", (corrida, self.ids[con_diferencia_de]))

    def sano(self, usuario, **corte):
        self.corte(usuario, **corte)
        self.perfil(usuario)

    def ver(self, quien, ruta="/api/tablero"):
        with mock.patch("modules.tablero.build_portfolio_view", return_value=VISTA):
            return self.cliente.get(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    def filas(self, cuerpo):
        return {f["usuario"]: f for f in cuerpo["clientes"]}

    # --- cliente
    def test_el_cliente_ve_su_patrimonio_y_lo_que_le_toca_hacer(self):
        self.alerta("beto", "critica")
        r = self.ver("beto")
        self.assertEqual(r.status_code, 200, r.get_json())
        t = r.get_json()
        self.assertEqual((t["rol"], t["fecha_corte"]), ("usuario", HOY))
        self.assertEqual((t["patrimonio"]["total"], t["patrimonio"]["efectivo"], t["patrimonio"]["posiciones"]), (150000.0, 50000.0, 2))
        self.assertEqual(t["perfil"]["estado"], "sin_perfil")
        self.assertEqual(t["alertas"]["abiertas"], 1)
        self.assertEqual([p["codigo"] for p in t["pendientes"]], ["SIN_PERFIL", "ALERTAS_ABIERTAS", "SIN_CORTE"])
        self.assertEqual([p["destino"] for p in t["pendientes"]], ["perfil", "monitoreo", "rendimiento"])

    def test_el_cliente_al_dia_no_tiene_pendientes_y_ve_la_fecha_de_su_ultimo_corte(self):
        self.sano("beto", dia="2026-12-02")
        t = self.ver("beto").get_json()
        self.assertEqual((t["pendientes"], t["perfil"]["estado"], t["conciliacion"]["estado"]), ([], "vigente", "sin_conciliar"))
        self.assertEqual(t["ultimo_corte"]["fecha_corte"], "2026-12-02")

    def test_el_cliente_solo_ve_lo_suyo_y_no_exporta_el_tablero_de_supervision(self):
        self.alerta("carla", "critica")
        self.assertEqual(self.ver("beto").get_json()["alertas"]["abiertas"], 0)
        r = self.ver("beto", "/api/tablero/export")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM auditoria_general WHERE accion = 'exportacion_tablero'").fetchone()["n"], 0)

    def test_sin_sesion_no_hay_tablero(self):
        self.assertEqual(self.cliente.get("/api/tablero").status_code, 401)

    # --- consultor y administrador
    def test_el_consultor_ve_solo_a_sus_clientes_con_la_fecha_de_corte_de_cada_uno(self):
        self.sano("beto", dia="2026-12-02", patrimonio=900)
        self.sano("dora")
        cuerpo = self.ver("ana").get_json()
        self.assertEqual((cuerpo["rol"], cuerpo["fecha_corte"], cuerpo["mostrando"]), ("consultor", HOY, 2))
        filas = self.filas(cuerpo)
        self.assertEqual(sorted(filas), ["beto", "carla"])
        self.assertEqual((filas["beto"]["fecha_corte"], filas["beto"]["patrimonio_mxn"], filas["beto"]["semaforo"]), ("2026-12-02", 900.0, "verde"))
        self.assertEqual((filas["carla"]["fecha_corte"], filas["carla"]["semaforo"], filas["carla"]["motivos"]), (None, "amarillo", ["SIN_PERFIL", "SIN_CORTE"]))
        self.assertNotIn("operacion", cuerpo)
        self.assertEqual(cuerpo["totales"]["clientes"], 2)

    def test_el_administrador_ve_todos_los_clientes_y_la_salud_de_la_operacion(self):
        self.sano("beto")
        self.conciliar()
        self.dueno.execute("INSERT INTO cargas (tipo, formato, hash_contenido, estado, filas_total, filas_aceptadas, filas_duplicadas, errores_total)"
                           " VALUES ('posiciones', 'csv', %s, 'procesada', 1, 1, 0, 0)", ("b" * 64,))
        cuerpo = self.ver("root").get_json()
        self.assertEqual((cuerpo["rol"], sorted(self.filas(cuerpo))), ("admin", ["beto", "carla", "dora"]))
        op = cuerpo["operacion"]
        self.assertEqual(op["ultima_conciliacion"]["revisadas"], 1)
        self.assertEqual((op["ultima_carga"]["tipo"], op["ultima_carga"]["estado"]), ("posiciones", "procesada"))
        self.assertTrue({"valoracion", "rendimiento", "idoneidad", "limites"} <= {m["clave"] for m in op["metodologias"]})
        self.assertEqual(op["sla"]["total"], 0)
        self.assertEqual(sorted(op["integraciones"]), ["fuentes", "ventana_horas"])

    def test_el_semaforo_pone_primero_al_cliente_con_algo_urgente(self):
        for u in ("beto", "carla", "dora"):
            self.sano(u)
        self.alerta("carla", "critica")
        self.alerta("dora", "baja", vencida=True)
        filas = self.ver("root").get_json()["clientes"]
        self.assertEqual([(f["usuario"], f["semaforo"]) for f in filas][2:], [("beto", "verde")])
        self.assertEqual({f["usuario"]: f["motivos"] for f in filas}["dora"], ["PLAZO_VENCIDO", "ALERTAS_ABIERTAS"])
        self.assertEqual({f["semaforo"] for f in filas[:2]}, {"rojo"})

    def test_una_diferencia_de_conciliacion_pone_al_cliente_en_rojo(self):
        for u in ("beto", "carla"):
            self.sano(u)
        self.conciliar(con_diferencia_de="carla")
        filas = self.filas(self.ver("ana").get_json())
        self.assertEqual((filas["carla"]["semaforo"], filas["carla"]["conciliacion"], filas["carla"]["motivos"]),
                         ("rojo", "con_diferencias", ["DIFERENCIA_DE_CONCILIACION"]))
        self.assertEqual((filas["beto"]["semaforo"], filas["beto"]["conciliacion"]), ("verde", "conciliada"))

    def test_perfil_vencido_o_por_vencer_se_marca_y_un_corte_parcial_tambien(self):
        self.corte("beto", calidad="parcial")
        self.dueno.execute(
            "INSERT INTO perfiles_riesgo (usuario_id, categoria, categoria_por_puntaje, puntaje, respuestas, horizonte_anios, necesidad_liquidez,"
            " conocimiento, fuente, consentimiento_en, metodologia_id, creado_en, vigente_hasta)"
            " VALUES (%s, 'moderado', 'moderado', 50, '{}', 5, 'media', 'intermedio', 'cliente', now() - interval '400 days', %s,"
            " now() - interval '400 days', now() - interval '35 days')", (self.ids["beto"], self.metodologia))
        self.corte("carla")
        self.perfil("carla", dias=10)   # la tabla es de solo insercion: la renovacion cercana se registra como un perfil nuevo
        filas = self.filas(self.ver("ana").get_json())
        self.assertEqual(filas["beto"]["motivos"], ["PERFIL_VENCIDO", "CORTE_PARCIAL"])
        self.assertEqual((filas["carla"]["perfil"]["estado"], filas["carla"]["motivos"]), ("por_vencer", ["PERFIL_POR_VENCER"]))

    def test_filtros_por_semaforo_perfil_y_cliente(self):
        self.sano("beto")
        self.alerta("carla", "critica")
        cuerpo = self.ver("ana", "/api/tablero?state=rojo").get_json()
        self.assertEqual((sorted(self.filas(cuerpo)), cuerpo["mostrando"], cuerpo["totales"]["clientes"]), (["carla"], 1, 2))
        self.assertEqual(sorted(self.filas(self.ver("ana", "/api/tablero?profile=vigente").get_json())), ["beto"])
        self.assertEqual(sorted(self.filas(self.ver("ana", "/api/tablero?client=beto").get_json())), ["beto"])
        self.assertEqual(sorted(self.filas(self.ver("root", "/api/tablero?consultant=ana").get_json())), ["beto", "carla"])

    def test_filtros_invalidos_se_rechazan(self):
        for ruta in ("/api/tablero?state=azul", "/api/tablero?profile=raro"):
            r = self.ver("ana", ruta)
            self.assertEqual(r.status_code, 400)
            self.assertIn("debe ser uno de", r.get_json()["error"])

    # --- exportacion
    def test_la_exportacion_csv_lleva_huella_igual_a_la_del_archivo_y_queda_auditada(self):
        self.sano("beto", dia="2026-12-02")
        r = self.ver("ana", "/api/tablero/export?format=csv")
        self.assertEqual(r.status_code, 200)
        cuerpo = r.data
        self.assertEqual(r.headers["X-Content-SHA256"], hashlib.sha256(cuerpo).hexdigest())
        self.assertEqual(r.headers["X-Row-Count"], "2")
        self.assertIn("tablero", r.headers["Content-Disposition"])
        filas = list(csv.DictReader(io.StringIO(cuerpo.decode("utf-8"))))
        self.assertEqual({f["usuario"] for f in filas}, {"beto", "carla"})
        beto = next(f for f in filas if f["usuario"] == "beto")
        self.assertEqual((beto["fecha_corte_tablero"], beto["fecha_corte_cliente"], beto["semaforo"]), (HOY, "2026-12-02", "verde"))
        registro = self.dueno.execute("SELECT usuario_id, despues FROM auditoria_general WHERE accion = 'exportacion_tablero'").fetchone()
        self.assertEqual((registro["usuario_id"], registro["despues"]["sha256"], registro["despues"]["filas"], registro["despues"]["formato"]),
                         (self.ids["ana"], r.headers["X-Content-SHA256"], 2, "csv"))

    def test_la_exportacion_json_respeta_los_filtros(self):
        self.sano("beto")
        r = self.ver("root", "/api/tablero/export?format=json&client=beto")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["X-Content-SHA256"], hashlib.sha256(r.data).hexdigest())
        (fila,) = r.get_json()
        self.assertEqual((fila["usuario"], fila["fecha_corte_tablero"]), ("beto", HOY))

    def test_formato_desconocido_es_400_y_no_se_audita(self):
        self.assertEqual(self.ver("ana", "/api/tablero/export?format=xml").status_code, 400)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM auditoria_general WHERE accion = 'exportacion_tablero'").fetchone()["n"], 0)

    # --- permisos y fecha de corte en los demas reportes
    def test_los_puestos_existentes_reciben_el_permiso_tablero_sin_repetirlo(self):
        sql = (ROOT / "database" / "schema" / "200_permiso_tablero.sql").read_text(encoding="utf-8")
        self.dueno.execute(sql)   # segunda aplicacion: no cambia nada
        for puesto in ("Inversionista", "Consultor"):
            permisos = self.dueno.execute("SELECT permisos FROM puestos WHERE nombre = %s", (puesto,)).fetchone()["permisos"]
            self.assertEqual(permisos.count("tablero"), 1, puesto)

    def test_el_reporte_del_cliente_y_los_del_administrador_y_consultor_dicen_su_fecha_de_corte(self):
        for quien, ruta in (("beto", "/api/plan/report"), ("root", "/api/admin/clients"), ("root", "/api/admin/insights"),
                            ("root", "/api/admin/consultants"), ("ana", "/api/consultant/dashboard"), ("ana", "/api/consultant/insights")):
            with mock.patch("modules.portfolio.build_portfolio_view", return_value=VISTA), \
                    mock.patch("modules.admin.build_portfolio_view", return_value=VISTA), \
                    mock.patch("modules.consultant.build_portfolio_view", return_value=VISTA), \
                    mock.patch("modules.plan.build_portfolio_view", return_value=VISTA, create=True):
                r = self.cliente.get(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"})
            self.assertEqual(r.status_code, 200, f"{ruta}: {r.get_json()}")
            self.assertEqual(r.get_json()["fecha_corte"], HOY, ruta)


if __name__ == "__main__":
    unittest.main()
