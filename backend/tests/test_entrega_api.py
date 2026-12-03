"""Entrega de avisos contra PostgreSQL real (RF-11): cada envio deja constancia por canal, Telegram respeta la preferencia del
usuario y su resultado (entregado o fallido) queda asentado; las preferencias se consultan y cambian con auditoria.

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_entrega_api.py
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


class HiloInmediato:
    """Sustituye al hilo de envio para que la prueba vea el resultado sin esperar."""

    def __init__(self, target, args=(), kwargs=None, daemon=None):
        self.target, self.args, self.kwargs = target, args, kwargs or {}

    def start(self):
        self.target(*self.args, **self.kwargs)


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class EntregaApiTest(unittest.TestCase):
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
        cls.dueno.execute("INSERT INTO asignaciones_consultor (cliente_id, consultor_id, desde) VALUES (%s, %s, '2026-01-01')",
                          (cls.ids["beto"], cls.ids["ana"]))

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
        self.dueno.execute("TRUNCATE envios_aviso, avisos, preferencias_alerta, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")
        self.llamadas_telegram = []
        self.correos_enviados = []
        self.dueno.execute("UPDATE usuarios SET correo = NULL")

    def telegram(self, enlazado=True, entrega_ok=True):
        """Simula el bot: enlazado o no, y si Telegram acepta o rechaza el mensaje."""
        def llamada(metodo, **params):
            self.llamadas_telegram.append((metodo, params))
            return {} if entrega_ok else None

        parches = (mock.patch("utils.telegram.enabled", return_value=True),
                   mock.patch("utils.notifications.telegram_chat", return_value="123" if enlazado else None),
                   mock.patch("utils.telegram._call", side_effect=llamada),
                   mock.patch("utils.telegram.threading.Thread", HiloInmediato))
        for p in parches:
            p.start()
            self.addCleanup(p.stop)

    def correo(self, registrado=True, entrega_ok=True):
        """Simula el SMTP: con o sin correo registrado, y si el servidor acepta o rechaza el mensaje."""
        import smtplib
        from seguridad import politica
        enviados = self.correos_enviados
        ok = entrega_ok

        class Servidor:
            def __init__(self, *a, **k):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def starttls(self, context=None):
                pass

            def login(self, *a):
                pass

            def send_message(self, mensaje):
                if not ok:
                    raise smtplib.SMTPRecipientsRefused({})
                enviados.append(mensaje)

        self.dueno.execute("UPDATE usuarios SET correo = %s WHERE usuario = 'beto'", ("beto@dominio.com" if registrado else None,))
        parches = (mock.patch.object(politica, "SMTP_HOST", "smtp.prueba.mx"), mock.patch.object(politica, "SMTP_FROM", "avisos@datil.mx"),
                   mock.patch.object(politica, "SMTP_USER", ""), mock.patch("smtplib.SMTP", Servidor),
                   mock.patch("utils.avisos_correo.threading.Thread", HiloInmediato))
        for p in parches:
            p.start()
            self.addCleanup(p.stop)

    def autorizacion(self, quien):
        return {"Authorization": f"Bearer {self.tokens[quien]}"}

    def avisar(self):
        return self.cliente.post("/api/consultant/clients/beto/notifications", headers=self.autorizacion("ana"),
                                 json={"title": "Revisa tu cartera", "message": "Tu cartera se concentra en un emisor"})

    def envios(self):
        return [(f["canal"], f["estado"]) for f in self.dueno.execute("SELECT canal, estado FROM envios_aviso ORDER BY id").fetchall()]

    # --- constancia de entrega
    def test_sin_telegram_el_aviso_queda_en_la_bandeja_con_su_constancia(self):
        r = self.avisar()
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()["delivery"], [{"canal": "web", "estado": "enviado"}])
        self.assertEqual(self.envios(), [("web", "enviado")])
        self.assertIsNotNone(self.dueno.execute("SELECT enviado_en FROM envios_aviso").fetchone()["enviado_en"])

    def test_con_telegram_enlazado_se_manda_y_se_asienta_que_se_entrego(self):
        self.telegram()
        r = self.avisar()
        self.assertEqual(self.envios(), [("web", "enviado"), ("telegram", "enviado")])
        self.assertEqual([m for m, _ in self.llamadas_telegram], ["sendMessage"])
        self.assertIn("Revisa tu cartera", self.llamadas_telegram[0][1]["text"])
        self.assertEqual(r.status_code, 201)

    def test_si_telegram_rechaza_el_mensaje_queda_como_fallido_con_su_motivo_y_el_aviso_sigue_en_la_bandeja(self):
        self.telegram(entrega_ok=False)
        self.avisar()
        self.assertEqual(self.envios(), [("web", "enviado"), ("telegram", "fallido")])
        fila = self.dueno.execute("SELECT enviado_en, error FROM envios_aviso WHERE canal = 'telegram'").fetchone()
        self.assertEqual((fila["enviado_en"], fila["error"]), (None, "Telegram no entregó el mensaje"))
        bandeja = self.cliente.get("/api/notifications", headers=self.autorizacion("beto")).get_json()
        self.assertEqual(bandeja["unread"], 1)

    def test_sin_telegram_enlazado_no_se_intenta_enviar(self):
        self.telegram(enlazado=False)
        self.avisar()
        self.assertEqual((self.envios(), self.llamadas_telegram), ([("web", "enviado")], []))

    def test_la_bandeja_del_cliente_y_la_lista_del_consultor_muestran_la_entrega(self):
        self.telegram()
        self.avisar()
        mio = self.cliente.get("/api/notifications", headers=self.autorizacion("beto")).get_json()["items"][0]
        self.assertEqual([e["canal"] for e in mio["delivery"]], ["web", "telegram"])
        enviados = self.cliente.get("/api/consultant/clients/beto/notifications", headers=self.autorizacion("ana")).get_json()
        self.assertEqual([e["estado"] for e in enviados[0]["delivery"]], ["enviado", "enviado"])

    # --- preferencias
    def test_si_el_usuario_apago_telegram_no_se_le_manda(self):
        self.telegram()
        r = self.cliente.put("/api/notifications/preferences", headers=self.autorizacion("beto"), json={"telegram": False})
        self.assertEqual((r.status_code, r.get_json()["telegram"]), (200, False))
        self.avisar()
        self.assertEqual((self.envios(), self.llamadas_telegram), ([("web", "enviado")], []))
        self.cliente.put("/api/notifications/preferences", headers=self.autorizacion("beto"), json={"telegram": True})
        self.avisar()
        self.assertEqual(self.envios()[1:], [("web", "enviado"), ("telegram", "enviado")])

    def test_las_preferencias_por_defecto_y_el_cambio_queda_auditado(self):
        self.telegram()
        r = self.cliente.get("/api/notifications/preferences", headers=self.autorizacion("beto")).get_json()
        self.assertEqual((r["web"], r["telegram"], r["telegram_linked"], r["correo"], r["correo_registrado"]), (True, True, True, True, False))
        self.cliente.put("/api/notifications/preferences", headers=self.autorizacion("beto"), json={"telegram": False})
        registro = self.dueno.execute("SELECT usuario_id, despues FROM auditoria_general WHERE accion = 'preferencias_notificacion'").fetchone()
        self.assertEqual((registro["usuario_id"], registro["despues"]), (self.ids["beto"], {"telegram": False}))

    def test_preferencias_invalidas_se_rechazan_y_solo_el_cliente_las_usa(self):
        for cuerpo in ({}, {"sms": True}, {"telegram": "si"}, {"correo": "si"}, {"web": False}):
            r = self.cliente.put("/api/notifications/preferences", headers=self.autorizacion("beto"), json=cuerpo)
            self.assertEqual(r.status_code, 400, cuerpo)
        self.assertEqual(self.cliente.get("/api/notifications/preferences", headers=self.autorizacion("ana")).status_code, 403)
        self.assertEqual(self.cliente.put("/api/notifications/preferences", headers=self.autorizacion("root"), json={"telegram": False}).status_code, 403)
        self.assertEqual(self.cliente.get("/api/notifications/preferences").status_code, 401)


    # --- correo
    def test_con_correo_registrado_el_aviso_se_manda_y_se_asienta(self):
        self.correo()
        self.avisar()
        self.assertEqual(self.envios(), [("web", "enviado"), ("correo", "enviado")])
        (m,) = self.correos_enviados
        self.assertEqual(m["To"], "beto@dominio.com")
        self.assertIn("Revisa tu cartera", m["Subject"])
        self.assertIn("Tu cartera se concentra en un emisor", m.get_content())

    def test_telegram_y_correo_van_juntos_y_cada_uno_deja_su_constancia(self):
        self.telegram()
        self.correo()
        self.avisar()
        self.assertEqual(self.envios(), [("web", "enviado"), ("telegram", "enviado"), ("correo", "enviado")])
        mio = self.cliente.get("/api/notifications", headers=self.autorizacion("beto")).get_json()["items"][0]
        self.assertEqual([e["canal"] for e in mio["delivery"]], ["web", "telegram", "correo"])

    def test_si_el_servidor_de_correo_rechaza_queda_fallido_y_el_aviso_sigue_en_la_bandeja(self):
        self.correo(entrega_ok=False)
        r = self.avisar()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.envios(), [("web", "enviado"), ("correo", "fallido")])
        fila = self.dueno.execute("SELECT enviado_en, error FROM envios_aviso WHERE canal = 'correo'").fetchone()
        self.assertIsNone(fila["enviado_en"])
        self.assertTrue(fila["error"])
        self.assertNotIn("smtp", fila["error"].lower())

    def test_sin_correo_registrado_o_sin_smtp_no_se_intenta(self):
        self.correo(registrado=False)
        self.avisar()
        self.assertEqual((self.envios(), self.correos_enviados), ([("web", "enviado")], []))

    def test_sin_servidor_de_correo_configurado_no_se_intenta(self):
        self.dueno.execute("UPDATE usuarios SET correo = 'beto@dominio.com' WHERE usuario = 'beto'")
        self.avisar()
        self.assertEqual(self.envios(), [("web", "enviado")])

    def test_si_el_usuario_apago_el_correo_no_se_le_manda_y_telegram_sigue(self):
        self.telegram()
        self.correo()
        r = self.cliente.put("/api/notifications/preferences", headers=self.autorizacion("beto"), json={"correo": False})
        self.assertEqual((r.status_code, r.get_json()["correo"], r.get_json()["telegram"]), (200, False, True))
        self.avisar()
        self.assertEqual((self.envios(), self.correos_enviados), ([("web", "enviado"), ("telegram", "enviado")], []))

    def test_las_preferencias_dicen_si_hay_correo_registrado_sin_mostrarlo_completo(self):
        self.correo()
        r = self.cliente.get("/api/notifications/preferences", headers=self.autorizacion("beto")).get_json()
        self.assertEqual((r["correo"], r["correo_registrado"], r["correo_disponible"], r["correo_enmascarado"]), (True, True, True, "b***@d***.com"))
        self.assertNotIn("beto@dominio.com", str(r))
        self.dueno.execute("UPDATE usuarios SET correo = NULL")
        r = self.cliente.get("/api/notifications/preferences", headers=self.autorizacion("beto")).get_json()
        self.assertEqual((r["correo_registrado"], r["correo_enmascarado"]), (False, None))


if __name__ == "__main__":
    unittest.main()
