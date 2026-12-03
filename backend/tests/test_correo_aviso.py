"""Avisos por correo (RF-11): el mismo SMTP que usa la verificacion en dos pasos, con el SMTP simulado.

Desde backend/:  python -I tests/test_correo_aviso.py
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "backend"))

from seguridad import correo, politica  # noqa: E402


def configurado(**cambios):
    valores = {"SMTP_HOST": "smtp.prueba.mx", "SMTP_FROM": "avisos@datil.mx", "SMTP_USER": "u", "SMTP_PASSWORD": "p", "SMTP_SSL": False,
               "SMTP_PORT": 587, "CODIGO_EN_CONSOLA": False, **cambios}
    return [mock.patch.object(politica, k, v) for k, v in valores.items()]


class Servidor:
    """SMTP de mentira: guarda lo que se le pide."""
    instancias = []

    def __init__(self, *args, **kwargs):
        self.args, self.acciones, self.mensajes = args, [], []
        Servidor.instancias.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        self.acciones.append("starttls")

    def login(self, usuario, clave):
        self.acciones.append(("login", usuario))

    def send_message(self, mensaje):
        self.mensajes.append(mensaje)


class AvisoPorCorreo(unittest.TestCase):
    def setUp(self):
        Servidor.instancias = []
        self.parches = configurado()
        for p in self.parches:
            p.start()
            self.addCleanup(p.stop)

    def enviar(self, destino="beto@dominio.com", titulo="Alerta alta: concentracion", texto="KO es el 30% de tu patrimonio"):
        with mock.patch("smtplib.SMTP", Servidor):
            correo.enviar_aviso(destino, titulo, texto)
        return Servidor.instancias[0]

    def test_manda_el_aviso_con_tls_y_credenciales_al_destino(self):
        servidor = self.enviar()
        self.assertEqual(servidor.acciones, ["starttls", ("login", "u")])
        (m,) = servidor.mensajes
        self.assertEqual((m["To"], m["From"]), ("beto@dominio.com", "avisos@datil.mx"))
        self.assertIn("Alerta alta: concentracion", m["Subject"])
        self.assertIn("KO es el 30% de tu patrimonio", m.get_content())

    def test_el_correo_dice_por_que_llega_y_como_apagarlo(self):
        (m,) = self.enviar().mensajes
        self.assertIn("avisos por correo", m.get_content())

    def test_un_titulo_con_saltos_de_linea_no_inyecta_cabeceras(self):
        (m,) = self.enviar(titulo="Hola\r\nBcc: otro@malo.com").mensajes
        self.assertNotIn("\n", m["Subject"])
        self.assertIsNone(m["Bcc"])

    def test_el_asunto_se_recorta(self):
        (m,) = self.enviar(titulo="x" * 500).mensajes
        self.assertLessEqual(len(m["Subject"]), 150)

    def test_un_destino_invalido_no_se_intenta(self):
        for malo in ("", "sin-arroba", "a@b", "a@b.com\nBcc: x@y.com", None):
            with self.subTest(destino=malo), mock.patch("smtplib.SMTP", Servidor):
                with self.assertRaises(correo.CorreoNoDisponible):
                    correo.enviar_aviso(malo, "t", "x")
        self.assertEqual(Servidor.instancias, [])

    def test_sin_smtp_no_hay_aviso_ni_siquiera_con_el_modo_de_consola(self):
        for p in configurado(SMTP_HOST="", SMTP_FROM="", CODIGO_EN_CONSOLA=True):
            p.start()
            self.addCleanup(p.stop)
        self.assertFalse(correo.avisos_disponibles())
        with self.assertRaises(correo.CorreoNoDisponible):
            correo.enviar_aviso("beto@dominio.com", "t", "x")

    def test_si_el_servidor_falla_se_avisa_sin_detalles_internos(self):
        import smtplib

        class Roto(Servidor):
            def send_message(self, mensaje):
                raise smtplib.SMTPRecipientsRefused({})

        with mock.patch("smtplib.SMTP", Roto):
            with self.assertRaises(correo.CorreoNoDisponible) as e:
                correo.enviar_aviso("beto@dominio.com", "t", "x")
        self.assertEqual(str(e.exception), "No se pudo enviar el correo")

    def test_avisos_disponibles_pide_servidor_y_remitente(self):
        self.assertTrue(correo.avisos_disponibles())
        for p in configurado(SMTP_FROM=""):
            p.start()
            self.addCleanup(p.stop)
        self.assertFalse(correo.avisos_disponibles())

    def test_el_envio_del_codigo_sigue_funcionando_con_el_mismo_transporte(self):
        with mock.patch("smtplib.SMTP", Servidor):
            correo.enviar_codigo("beto@dominio.com", "123456", "iniciar sesion")
        (m,) = Servidor.instancias[0].mensajes
        self.assertIn("123456", m["Subject"])
        self.assertIn("iniciar sesion", m.get_content())


if __name__ == "__main__":
    unittest.main()
