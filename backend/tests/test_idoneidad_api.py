"""API de perfil de riesgo e idoneidad (/api/suitability) y su aplicacion en la compra (/api/trading/buy), contra PostgreSQL real.

Precios y cartera valuada simulados (sin Yahoo ni Banxico). Requiere TEST_DB_NAME (base desechable: se BORRA su esquema
`datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_idoneidad_api.py
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
VISTA = {"holdings": [], "cash": 100000.0, "invested_total": 0.0, "portfolio_total": 100000.0, "fx_rates": {}, "incomplete": False}
PRECIO = {"price": 100.0, "currency": "MXN", "change_percent": 0.0, "change_period": "1d"}


def respuestas(valor, **otras):
    q = {"objetivo": valor, "tolerancia_perdida": valor, "reaccion_caida": valor, "estabilidad_ingresos": valor, "experiencia": valor,
         "horizonte_anios": 10, "necesidad_liquidez": "baja", "conocimiento": "avanzado"}
    q.update(otras)
    return {"questionnaire": q, "consent": True}


ACEPTA = {"justification": "El cliente conoce y acepta el riesgo de esta posición", "client_acknowledged": True}


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class IdoneidadApiTest(unittest.TestCase):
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
        cls.dueno.execute("INSERT INTO acciones_catalogo (simbolo, nombre, moneda, riesgo_nivel) VALUES ('KO', 'Coca-Cola', 'MXN', 'medio')")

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
        # Cada prueba parte sin perfiles, excepciones, movimientos ni transacciones; los clientes con 100,000 pesos de efectivo.
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE perfiles_riesgo, excepciones_idoneidad, transacciones, movimientos_efectivo, posiciones_accion,"
                           " auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("UPDATE usuarios SET efectivo_mxn = 0")
        self.dueno.execute("SET session_replication_role = origin")
        for cliente in ("beto", "carla"):
            self.dueno.execute("INSERT INTO movimientos_efectivo (usuario_id, fecha_hora, tipo, monto_mxn) VALUES (%s, now(), 'deposito', 100000)",
                               (self.ids[cliente],))

    def llamar(self, quien, metodo, ruta, **kw):
        with mock.patch("modules.suitability.build_portfolio_view", return_value=VISTA), \
                mock.patch("modules.trading.get_current_price", return_value=PRECIO), \
                mock.patch("modules.trading.get_fx_to_mxn", return_value=1.0):
            return getattr(self.cliente, metodo)(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"}, **kw)

    def comprar(self, quien, ack=None, cantidad=10):
        cuerpo = {"symbol": "KO", "quantity": cantidad, "asset_type": "accion", "name": "Coca-Cola"}
        if ack is not None:
            cuerpo["suitability_ack"] = ack
        return self.llamar(quien, "post", "/api/trading/buy", json=cuerpo)

    def n(self, tabla, donde="TRUE", *args):
        return self.dueno.execute(f"SELECT count(*) AS n FROM {tabla} WHERE {donde}", args).fetchone()["n"]

    # --- perfil de riesgo (RF-06)
    def test_sin_perfil_la_consulta_devuelve_nulo(self):
        r = self.llamar("beto", "get", "/api/suitability/profile")
        self.assertEqual((r.status_code, r.get_json()["profile"]), (200, None))

    def test_el_cliente_contesta_el_cuestionario_y_queda_su_perfil(self):
        r = self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(3))
        self.assertEqual(r.status_code, 201, r.get_json())
        p = r.get_json()["profile"]
        self.assertEqual((p["categoria"], p["puntaje"], p["fuente"], p["metodologia"]["clave"]), ("balanceado", 50.0, "cliente", "idoneidad"))
        actual = self.llamar("beto", "get", "/api/suitability/profile").get_json()
        self.assertEqual((actual["profile"]["id"], actual["vencido"], actual["por_renovar"]), (p["id"], False, False))
        self.assertEqual(actual["dias_para_vencer"], 364)

    def test_un_perfil_nuevo_no_borra_el_anterior(self):
        self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(3))
        nuevo = self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(5)).get_json()["profile"]
        historial = self.llamar("beto", "get", "/api/suitability/profile/history").get_json()["profiles"]
        self.assertEqual([h["categoria"] for h in historial], ["agresivo", "balanceado"])
        self.assertEqual(self.llamar("beto", "get", "/api/suitability/profile").get_json()["profile"]["id"], nuevo["id"])

    def test_cuestionario_consentimiento_y_clases_se_validan(self):
        malo = respuestas(3)
        malo["questionnaire"]["objetivo"] = 9
        self.assertEqual(self.llamar("beto", "post", "/api/suitability/profile", json=malo).status_code, 400)
        sin_consentimiento = {**respuestas(3), "consent": False}
        self.assertEqual(self.llamar("beto", "post", "/api/suitability/profile", json=sin_consentimiento).status_code, 400)
        clase_rara = {**respuestas(3), "restricted_classes": ["criptomonedas"]}
        self.assertEqual(self.llamar("beto", "post", "/api/suitability/profile", json=clase_rara).status_code, 400)
        self.assertEqual(self.n("perfiles_riesgo"), 0)

    def test_el_consultor_registra_el_perfil_de_su_cliente_y_queda_la_fuente(self):
        r = self.llamar("ana", "post", "/api/suitability/profile?client=beto", json=respuestas(4))
        self.assertEqual((r.status_code, r.get_json()["profile"]["fuente"]), (201, "consultor"))
        self.assertEqual(self.llamar("ana", "post", "/api/suitability/profile?client=carla", json=respuestas(4)).status_code, 403)

    # --- idoneidad de la compra (RF-07)
    def test_la_consulta_de_idoneidad_sin_perfil_dice_bloqueado(self):
        r = self.llamar("carla", "post", "/api/trading/suitability", json={"symbol": "KO", "asset_type": "accion", "quantity": 10})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json()["bloqueado"])
        self.assertEqual(r.get_json()["bloqueos"][0]["codigo"], "SIN_PERFIL_RIESGO")

    def test_sin_perfil_la_compra_se_bloquea_y_no_mueve_el_dinero(self):
        r = self.comprar("carla")
        self.assertEqual(r.status_code, 403, r.get_json())
        self.assertEqual(r.get_json()["suitability"]["bloqueos"][0]["codigo"], "SIN_PERFIL_RIESGO")
        self.assertEqual(self.n("transacciones"), 0)
        self.assertEqual(self.n("auditoria_general", "accion = 'idoneidad_bloqueo'"), 1)

    def test_una_compra_dentro_del_perfil_pasa_sin_excepcion(self):
        self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(5))
        r = self.comprar("beto")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual((self.n("transacciones"), self.n("excepciones_idoneidad")), (1, 0))

    def test_una_compra_con_advertencia_pide_confirmacion_y_no_se_ejecuta(self):
        self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(3))   # balanceado: hasta nivel 3; KO es medio (4)
        r = self.comprar("beto")
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertTrue(r.get_json()["requires_ack"])
        self.assertEqual(r.get_json()["suitability"]["advertencias"][0]["codigo"], "NIVEL_DE_RIESGO_EXCEDIDO")
        self.assertEqual(self.n("transacciones"), 0)

    def test_con_justificacion_y_aceptacion_la_compra_sigue_y_queda_la_excepcion(self):
        self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(3))
        r = self.comprar("beto", ack=ACEPTA)
        self.assertEqual(r.status_code, 200, r.get_json())
        fila = self.dueno.execute("SELECT hallazgos, justificacion, monto_mxn, autorizado_por FROM excepciones_idoneidad").fetchone()
        self.assertEqual((fila["hallazgos"], fila["monto_mxn"], fila["autorizado_por"]),
                         (["NIVEL_DE_RIESGO_EXCEDIDO"], 1000, self.ids["beto"]))
        self.assertEqual(self.n("transacciones"), 1)

    def test_una_aceptacion_incompleta_no_basta(self):
        self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(3))
        for ack in ({"justification": "corta", "client_acknowledged": True},
                    {"justification": "El cliente conoce y acepta el riesgo", "client_acknowledged": False},
                    {"client_acknowledged": True}, "si"):
            self.assertEqual(self.comprar("beto", ack=ack).status_code, 409, ack)
        self.assertEqual((self.n("transacciones"), self.n("excepciones_idoneidad")), (0, 0))

    def test_un_bloqueo_no_se_salta_ni_con_justificacion(self):
        self.llamar("beto", "post", "/api/suitability/profile", json=respuestas(1))   # conservador: solo nivel 1
        r = self.comprar("beto", ack=ACEPTA)
        self.assertEqual(r.status_code, 403, r.get_json())
        self.assertEqual(r.get_json()["suitability"]["bloqueos"][0]["codigo"], "NIVEL_DE_RIESGO_EXCEDIDO")
        self.assertEqual(self.n("transacciones"), 0)

    def test_una_clase_restringida_bloquea(self):
        self.llamar("beto", "post", "/api/suitability/profile", json={**respuestas(5), "restricted_classes": ["accion"]})
        self.assertEqual(self.comprar("beto", ack=ACEPTA).status_code, 403)

    def test_sin_sesion_no_se_puede(self):
        self.assertEqual(self.cliente.get("/api/suitability/profile").status_code, 401)


if __name__ == "__main__":
    unittest.main()
