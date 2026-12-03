"""Incidentes de integraciones contra PostgreSQL real (criterio 8): apertura, escalada y cierre con aviso a los administradores,
sin repetir avisos, expuestos en /api/integrations/status y en el tablero del administrador; evidencia de solo insercion.

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_incidentes_api.py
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


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class IncidentesApiTest(unittest.TestCase):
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
        for usuario, rol, puesto, estado in (("root", "admin", None, "activo"), ("zeta", "admin", None, "suspendido"),
                                             ("ana", "consultor", "Consultor", "activo"), ("beto", "usuario", "Inversionista", "activo")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id, estado)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s), %s) RETURNING id",
                (usuario, usuario.title(), rol, puesto, estado)).fetchone()["id"]

        import app as aplicacion
        from auth.jwt_handler import create_token
        cls.aplicacion = aplicacion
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
        self.dueno.execute("TRUNCATE integraciones_incidentes, integraciones_eventos RESTART IDENTITY")
        self.dueno.execute("SET session_replication_role = origin")
        self.mensajes = []
        parches = (mock.patch("modules.vigilancia.telegram.enabled", return_value=True),
                   mock.patch("modules.vigilancia.telegram.send", side_effect=lambda chat, texto: self.mensajes.append((chat, texto))),
                   mock.patch("modules.vigilancia.telegram_chat", side_effect=lambda admin: {"root": "111", "zeta": "999"}.get(admin)))
        for p in parches:
            p.start()
            self.addCleanup(p.stop)

    # --- ayudas: se usa el mismo camino que en produccion (reintentos.ejecutar -> registrador conectado por el arranque)
    def llamar(self, fuente="yahoo", falla=False):
        from utils import reintentos

        def llamada():
            if falla:
                raise ValueError("respuesta mal formada")   # no se reintenta: una sola llamada registrada
            return "ok"

        with self.aplicacion.app.app_context():
            try:
                reintentos.ejecutar(fuente, "chart", llamada)
            except ValueError:
                pass

    def incidentes(self, fuente="yahoo"):
        return [(f["tipo"], f["gravedad"]) for f in self.dueno.execute(
            "SELECT tipo, gravedad FROM integraciones_incidentes WHERE fuente = %s ORDER BY id", (fuente,)).fetchall()]

    def estado(self, quien="root"):
        return self.cliente.get("/api/integrations/status", headers={"Authorization": f"Bearer {self.tokens[quien]}"})

    # --- apertura
    def test_una_fuente_que_cae_abre_un_incidente_y_avisa_al_administrador_activo(self):
        self.llamar(falla=True)
        self.assertEqual(self.incidentes(), [("apertura", "caida")])
        self.assertEqual([chat for chat, _ in self.mensajes], ["111"])            # el administrador suspendido no recibe aviso
        self.assertIn("Yahoo Finance", self.mensajes[0][1])
        self.assertIn("caída", self.mensajes[0][1])
        fila = self.dueno.execute("SELECT llamadas, fallidas, tasa_fallas_pct, notificados FROM integraciones_incidentes").fetchone()
        self.assertEqual((fila["llamadas"], fila["fallidas"], float(fila["tasa_fallas_pct"]), fila["notificados"]), (1, 1, 100.0, 1))

    def test_el_administrador_con_correo_registrado_recibe_el_incidente_tambien_por_correo(self):
        correos = []
        with mock.patch("modules.vigilancia.avisos_correo.enabled", return_value=True),                 mock.patch("modules.vigilancia.avisos_correo.send", side_effect=lambda destino, titulo, texto, al_terminar=None: correos.append((destino, titulo, texto))),                 mock.patch("modules.vigilancia.correo_de", side_effect=lambda admin: {"root": "root@datil.mx", "zeta": "zeta@datil.mx"}.get(admin)):
            self.llamar(falla=True)
        self.assertEqual([c[0] for c in correos], ["root@datil.mx"])               # el suspendido no recibe nada
        self.assertIn("Yahoo Finance", correos[0][2])
        self.assertIn("Integraciones", correos[0][1])
        self.assertEqual(self.dueno.execute("SELECT notificados FROM integraciones_incidentes").fetchone()["notificados"], 1)

    def test_un_administrador_con_telegram_y_correo_cuenta_una_sola_vez(self):
        with mock.patch("modules.vigilancia.avisos_correo.enabled", return_value=True),                 mock.patch("modules.vigilancia.avisos_correo.send"),                 mock.patch("modules.vigilancia.correo_de", return_value="root@datil.mx"):
            self.llamar(falla=True)
        self.assertEqual(self.dueno.execute("SELECT notificados FROM integraciones_incidentes").fetchone()["notificados"], 1)
        self.assertEqual(len(self.mensajes), 1)

    def test_si_el_administrador_apago_un_canal_no_se_le_manda_por_ese_canal(self):
        self.dueno.execute("INSERT INTO preferencias_alerta (usuario_id, canal, activa) VALUES (%s, 'telegram', FALSE)", (self.ids["root"],))
        self.addCleanup(lambda: self.dueno.execute("DELETE FROM preferencias_alerta"))
        correos = []
        with mock.patch("modules.vigilancia.avisos_correo.enabled", return_value=True),                 mock.patch("modules.vigilancia.avisos_correo.send", side_effect=lambda *a, **k: correos.append(a)),                 mock.patch("modules.vigilancia.correo_de", return_value="root@datil.mx"):
            self.llamar(falla=True)
        self.assertEqual((self.mensajes, len(correos)), ([], 1))

    def test_si_nadie_enlazo_telegram_el_incidente_igual_queda_registrado(self):
        with mock.patch("modules.vigilancia.telegram_chat", return_value=None):
            self.llamar(falla=True)
        self.assertEqual(self.incidentes(), [("apertura", "caida")])
        self.assertEqual((self.mensajes, self.dueno.execute("SELECT notificados FROM integraciones_incidentes").fetchone()["notificados"]), ([], 0))

    def test_mas_fallas_con_el_incidente_abierto_no_repiten_el_aviso(self):
        for _ in range(4):
            self.llamar(falla=True)
        self.assertEqual(self.incidentes(), [("apertura", "caida")])
        self.assertEqual(len(self.mensajes), 1)

    def test_una_fuente_no_afecta_a_la_otra(self):
        self.llamar("banxico", falla=True)
        self.llamar("yahoo")
        self.assertEqual((self.incidentes("banxico"), self.incidentes("yahoo")), ([("apertura", "caida")], []))

    # --- escalada y cierre
    def test_degradada_primero_y_si_empeora_se_escala(self):
        for _ in range(9):
            self.llamar()
        self.llamar(falla=True)                                                    # 1 de 10 = 10%: degradada
        self.assertEqual(self.incidentes(), [("apertura", "degradada")])
        for _ in range(9):
            self.llamar(falla=True)                                                # 10 de 19 = 52.6%: caida
        self.assertEqual(self.incidentes(), [("apertura", "degradada"), ("escalada", "caida")])
        self.assertEqual(len(self.mensajes), 2)
        self.assertIn("empeoró", self.mensajes[1][1])

    def test_al_recuperarse_se_cierra_una_sola_vez_y_se_avisa(self):
        self.llamar(falla=True)
        for _ in range(10):
            self.llamar()                                                          # 1 de 11 = 9.09%: operativa
        self.assertEqual(self.incidentes(), [("apertura", "caida"), ("cierre", None)])
        self.assertIn("volvió a operar", self.mensajes[-1][1])
        self.llamar()
        self.assertEqual(len(self.incidentes()), 2)

    def test_una_mejora_parcial_no_cierra_ni_avisa_de_nuevo(self):
        self.llamar(falla=True)
        self.llamar()
        self.llamar()                                                              # 1 de 3 = 33%: degradada, sigue el incidente
        self.assertEqual(self.incidentes(), [("apertura", "caida")])
        self.assertEqual(len(self.mensajes), 1)

    def test_si_vuelve_a_caer_despues_de_cerrar_se_abre_otro_incidente(self):
        self.llamar(falla=True)
        for _ in range(10):
            self.llamar()
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE integraciones_eventos RESTART IDENTITY")        # la ventana ya no recuerda las llamadas anteriores
        self.dueno.execute("SET session_replication_role = origin")
        self.llamar(falla=True)
        self.assertEqual(self.incidentes(), [("apertura", "caida"), ("cierre", None), ("apertura", "caida")])

    # --- lo que ve el administrador
    def test_el_estado_de_integraciones_trae_los_incidentes_abiertos_y_el_historial(self):
        self.llamar("banxico", falla=True)
        cuerpo = self.estado().get_json()
        (abierto,) = cuerpo["incidentes_abiertos"]
        self.assertEqual((abierto["fuente"], abierto["gravedad"]), ("banxico", "caida"))
        self.assertIsNotNone(abierto["desde"])
        self.assertEqual([(i["fuente"], i["tipo"]) for i in cuerpo["incidentes"]], [("banxico", "apertura")])
        for _ in range(10):
            self.llamar("banxico")
        cuerpo = self.estado().get_json()
        self.assertEqual(cuerpo["incidentes_abiertos"], [])
        self.assertEqual([i["tipo"] for i in cuerpo["incidentes"]], ["cierre", "apertura"])

    def test_solo_el_administrador_los_ve(self):
        self.assertEqual(self.estado("ana").status_code, 403)
        self.assertEqual(self.estado("beto").status_code, 403)

    def test_el_tablero_del_administrador_muestra_los_incidentes_abiertos(self):
        self.llamar("yahoo", falla=True)
        encabezado = {"Authorization": f"Bearer {self.tokens['root']}"}
        with mock.patch("modules.tablero.build_portfolio_view", return_value={}):
            operacion = self.cliente.get("/api/tablero", headers=encabezado).get_json()["operacion"]
        self.assertEqual([(i["fuente"], i["gravedad"]) for i in operacion["incidentes_abiertos"]], [("yahoo", "caida")])

    # --- evidencia
    def test_los_incidentes_son_de_solo_insercion_y_el_cierre_no_lleva_gravedad(self):
        self.llamar(falla=True)
        for sql in ("UPDATE integraciones_incidentes SET tipo = 'cierre'", "DELETE FROM integraciones_incidentes", "TRUNCATE integraciones_incidentes"):
            with self.assertRaises(psycopg.Error, msg=sql):
                self.dueno.execute(sql)
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.dueno.execute("INSERT INTO integraciones_incidentes (fuente, tipo, gravedad, llamadas, fallidas) VALUES ('yahoo', 'cierre', 'caida', 1, 1)")
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.dueno.execute("INSERT INTO integraciones_incidentes (fuente, tipo, llamadas, fallidas) VALUES ('yahoo', 'apertura', 1, 1)")


if __name__ == "__main__":
    unittest.main()
