"""API de monitoreo y alertas con ciclo de atencion (/api/monitoring) contra PostgreSQL real, con la cartera valuada simulada (RF-08).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_monitoreo_api.py
"""
import os
import sys
import unittest
from datetime import date, timedelta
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


def vista(*holdings, efectivo=0):
    invertido = sum(h["value"] for h in holdings)
    return {"holdings": list(holdings), "cash": efectivo, "portfolio_total": invertido + efectivo}


CONCENTRADA = vista({"symbol": "AAPL", "type": "accion", "currency": "USD", "value": 80000.0}, efectivo=20000.0)
CON_BONO = vista({"symbol": "CETES28", "type": "bono", "lot_id": 9, "value": 5000.0,
                  "maturity_date": date.today() + timedelta(days=20)}, efectivo=5000.0)


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class MonitoreoApiTest(unittest.TestCase):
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
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor"), ("beto", "usuario", "Inversionista"),
                                     ("carla", "usuario", "Inversionista")):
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
        cls.app_conn.close()
        cls.dueno.close()

    def setUp(self):
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE alertas_monitoreo_eventos, alertas_monitoreo, avisos, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")

    def llamar(self, quien, metodo, ruta, vista_cartera=CONCENTRADA, **kw):
        with mock.patch("modules.monitoring.build_portfolio_view", return_value=vista_cartera):
            return getattr(self.cliente, metodo)(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"}, **kw)

    def escanear(self, cliente="beto", quien="ana", vista_cartera=CONCENTRADA):
        return self.llamar(quien, "post", f"/api/monitoring/scan?client={cliente}", vista_cartera)

    def contar(self, tabla, donde="TRUE"):
        return self.dueno.execute(f"SELECT count(*) AS n FROM {tabla} WHERE {donde}").fetchone()["n"]

    # --- escaneo
    def test_el_escaneo_genera_las_alertas_que_corresponden_con_prioridad_y_plazo(self):
        r = self.escanear()
        self.assertEqual(r.status_code, 200, r.get_json())
        nuevas = r.get_json()["nuevas"]
        self.assertEqual(sorted((a["regla"], a["prioridad"]) for a in nuevas),
                         [("CONCENTRACION_EMISOR", "critica"), ("LIMITE_DIVISA", "alta"), ("SIN_PERFIL", "media")])
        horas = {a["prioridad"]: (a["vence_sla_en"], a["creada_en"]) for a in nuevas}
        self.assertTrue(all(a["estado"] == "abierta" and a["sla"] == "en_plazo" and a["metodologia_version"] == "v1.0.0" for a in nuevas))
        self.assertEqual(len(horas), 3)

    def test_escanear_dos_veces_no_duplica_lo_que_sigue_abierto(self):
        self.escanear()
        r = self.escanear()
        self.assertEqual((r.get_json()["evaluadas"], r.get_json()["nuevas"]), (3, []))
        self.assertEqual(self.contar("alertas_monitoreo"), 3)

    def test_cada_alerta_nueva_deja_su_evento_inicial(self):
        self.escanear()
        self.assertEqual(self.contar("alertas_monitoreo_eventos", "estado_anterior IS NULL AND estado_nuevo = 'abierta'"), 3)

    def test_solo_se_avisa_al_cliente_de_las_prioridades_configuradas(self):
        self.escanear()
        self.assertEqual(self.contar("avisos", "tipo = 'alerta'"), 3)
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE alertas_monitoreo_eventos, alertas_monitoreo, avisos RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")
        r = self.escanear(vista_cartera=CON_BONO)
        self.assertEqual(sorted(a["prioridad"] for a in r.get_json()["nuevas"]), ["baja", "media"])   # vencimiento (baja) y sin perfil (media)
        self.assertEqual(self.contar("avisos", "tipo = 'alerta'"), 1)   # la baja no se notifica

    def test_una_alerta_cerrada_puede_volver_a_generarse_si_la_condicion_sigue(self):
        alerta_id = self.escanear().get_json()["nuevas"][0]["id"]
        self.llamar("ana", "post", f"/api/monitoring/alerts/{alerta_id}/status", json={"status": "descartada", "note": "Falso positivo confirmado"})
        r = self.escanear()
        self.assertEqual(len(r.get_json()["nuevas"]), 1)

    def test_quien_puede_escanear(self):
        self.assertEqual(self.llamar("beto", "post", "/api/monitoring/scan").status_code, 200)
        self.assertEqual(self.escanear(cliente="carla", quien="ana").status_code, 403)      # no es su cliente
        self.assertEqual(self.llamar("root", "post", "/api/monitoring/scan").status_code, 403)   # admin debe indicar cliente
        self.assertEqual(self.escanear(cliente="carla", quien="root").status_code, 200)
        self.assertEqual(self.cliente.post("/api/monitoring/scan").status_code, 401)

    # --- consulta
    def test_el_cliente_ve_sus_alertas_y_el_consultor_las_de_sus_clientes(self):
        self.escanear()
        self.escanear(cliente="carla", quien="root")
        self.assertEqual(len(self.llamar("beto", "get", "/api/monitoring/alerts").get_json()["alerts"]), 3)
        self.assertEqual(len(self.llamar("ana", "get", "/api/monitoring/alerts?client=beto").get_json()["alerts"]), 3)
        self.assertEqual(self.llamar("ana", "get", "/api/monitoring/alerts?client=carla").status_code, 403)
        self.assertEqual(self.llamar("beto", "get", "/api/monitoring/alerts?state=otra").status_code, 400)

    def test_el_detalle_trae_el_historial_y_no_se_filtra_a_otros(self):
        alerta_id = self.escanear().get_json()["nuevas"][0]["id"]
        detalle = self.llamar("beto", "get", f"/api/monitoring/alerts/{alerta_id}").get_json()
        self.assertEqual([e["estado_nuevo"] for e in detalle["eventos"]], ["abierta"])
        self.assertEqual(self.llamar("carla", "get", f"/api/monitoring/alerts/{alerta_id}").status_code, 404)
        self.assertEqual(self.llamar("beto", "get", "/api/monitoring/alerts/9999").status_code, 404)

    def test_la_bandeja_del_consultor_trae_solo_sus_clientes_y_ordenada_por_prioridad(self):
        self.escanear()
        self.escanear(cliente="carla", quien="root")
        bandeja = self.llamar("ana", "get", "/api/monitoring/inbox").get_json()["alerts"]
        self.assertEqual({a["cliente"] for a in bandeja}, {"beto"})
        self.assertEqual([a["prioridad"] for a in bandeja], ["critica", "alta", "media"])
        self.assertEqual({a["cliente"] for a in self.llamar("root", "get", "/api/monitoring/inbox").get_json()["alerts"]}, {"beto", "carla"})
        self.assertEqual(self.llamar("beto", "get", "/api/monitoring/inbox").status_code, 403)

    # --- atencion
    def cambiar(self, alerta_id, estado, nota=None, quien="ana"):
        return self.llamar(quien, "post", f"/api/monitoring/alerts/{alerta_id}/status", json={"status": estado, "note": nota})

    def test_atender_y_cerrar_con_evidencia_deja_cada_evento_y_la_auditoria(self):
        alerta_id = self.escanear().get_json()["nuevas"][0]["id"]
        r = self.cambiar(alerta_id, "en_atencion")
        self.assertEqual((r.status_code, r.get_json()["estado"]), (200, "en_atencion"))
        self.assertIsNotNone(r.get_json()["atendida_en"])
        self.assertEqual(self.cambiar(alerta_id, "resuelta", "ok").status_code, 400)          # sin evidencia suficiente
        r = self.cambiar(alerta_id, "resuelta", "Se contactó al cliente y rebalanceó la posición")
        self.assertEqual((r.status_code, r.get_json()["estado"], r.get_json()["sla"]), (200, "resuelta", "cumplida"))
        eventos = r.get_json()["eventos"]
        self.assertEqual([(e["estado_anterior"], e["estado_nuevo"], e["por"]) for e in eventos],
                         [(None, "abierta", "ana"), ("abierta", "en_atencion", "ana"), ("en_atencion", "resuelta", "ana")])
        self.assertIn("rebalanceó", eventos[-1]["nota"])
        self.assertEqual(self.contar("auditoria_general", "accion = 'alerta_estado'"), 2)
        self.assertEqual(self.contar("auditoria_general", "accion = 'monitoreo_escaneo'"), 1)

    def test_lo_cerrado_no_se_reabre(self):
        alerta_id = self.escanear().get_json()["nuevas"][0]["id"]
        self.cambiar(alerta_id, "descartada", "No aplica al cliente por convenio")
        self.assertEqual(self.cambiar(alerta_id, "abierta").status_code, 400)
        self.assertEqual(self.cambiar(alerta_id, "en_atencion").status_code, 400)
        self.assertEqual(self.cambiar(alerta_id, "borrada").status_code, 400)

    def test_quien_puede_atender(self):
        alerta_id = self.escanear().get_json()["nuevas"][0]["id"]
        self.escanear(cliente="carla", quien="root")
        ajena = self.dueno.execute("SELECT a.id FROM alertas_monitoreo a JOIN usuarios u ON u.id = a.usuario_id WHERE u.usuario = 'carla' LIMIT 1").fetchone()["id"]
        self.assertEqual(self.cambiar(alerta_id, "en_atencion", quien="beto").status_code, 403)   # el cliente solo mira
        self.assertEqual(self.cambiar(ajena, "en_atencion", quien="ana").status_code, 404)        # no es su cliente
        self.assertEqual(self.cambiar(ajena, "en_atencion", quien="root").status_code, 200)

    def test_los_datos_de_la_alerta_no_se_pueden_editar_ni_borrar_con_la_cuenta_de_la_aplicacion(self):
        alerta_id = self.escanear().get_json()["nuevas"][0]["id"]
        for sql in ("UPDATE alertas_monitoreo SET prioridad = 'baja' WHERE id = %s", "UPDATE alertas_monitoreo SET mensaje = 'x' WHERE id = %s",
                    "UPDATE alertas_monitoreo SET vence_sla_en = now() + interval '1 year' WHERE id = %s", "DELETE FROM alertas_monitoreo WHERE id = %s",
                    "DELETE FROM alertas_monitoreo_eventos WHERE alerta_id = %s", "UPDATE alertas_monitoreo_eventos SET nota = 'x' WHERE alerta_id = %s"):
            with self.assertRaises(errors.InsufficientPrivilege, msg=sql):
                self.app_conn.execute(sql, (alerta_id,))

    # --- plazo
    def test_el_resumen_del_plazo_cuenta_vencidas_y_atendidas_a_tiempo(self):
        ids = [a["id"] for a in self.escanear().get_json()["nuevas"]]
        self.cambiar(ids[0], "en_atencion")                                           # atendida dentro de plazo
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("UPDATE alertas_monitoreo SET creada_en = now() - interval '300 hours', vence_sla_en = now() - interval '200 hours' WHERE id = %s", (ids[1],))
        self.dueno.execute("SET session_replication_role = origin")
        r = self.llamar("ana", "get", "/api/monitoring/sla").get_json()
        self.assertEqual((r["total"], r["cumplidas"], r["vencidas"], r["en_plazo"]), (3, 1, 1, 1))
        self.assertEqual(r["porcentaje_oportuno"], 50.0)
        self.assertEqual(self.llamar("beto", "get", "/api/monitoring/sla").status_code, 403)
        alerta = self.llamar("ana", "get", f"/api/monitoring/alerts/{ids[1]}").get_json()
        self.assertEqual(alerta["sla"], "vencida")


if __name__ == "__main__":
    unittest.main()
