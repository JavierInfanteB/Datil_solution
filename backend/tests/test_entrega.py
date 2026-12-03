"""Entrega de notificaciones (RF-11): a que canales se manda un aviso segun las preferencias del usuario y como se registra el
resultado de cada envio. Logica pura, sin base de datos.

Desde backend/:  python -I tests/test_entrega.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import entrega  # noqa: E402


class Canales(unittest.TestCase):
    def test_la_bandeja_web_siempre_va_y_telegram_solo_si_esta_enlazado(self):
        self.assertEqual(entrega.canales({}, tiene_telegram=False), ["web"])
        self.assertEqual(entrega.canales({}, tiene_telegram=True), ["web", "telegram"])

    def test_sin_preferencia_guardada_telegram_esta_activo(self):
        self.assertEqual(entrega.canales({"telegram": None}, tiene_telegram=True), ["web", "telegram"])

    def test_si_el_usuario_apago_telegram_no_se_manda(self):
        self.assertEqual(entrega.canales({"telegram": False}, tiene_telegram=True), ["web"])

    def test_la_bandeja_no_se_puede_apagar(self):
        self.assertEqual(entrega.canales({"web": False, "telegram": False}, tiene_telegram=True), ["web"])


class Resultado(unittest.TestCase):
    def test_enviado_lleva_fecha_y_sin_error(self):
        self.assertEqual(entrega.resultado(True), ("enviado", None))

    def test_fallido_lleva_el_error_recortado(self):
        estado, error = entrega.resultado(False, "x" * 500)
        self.assertEqual((estado, len(error)), ("fallido", 300))
        self.assertEqual(entrega.resultado(False), ("fallido", "Sin detalle del canal"))


class Preferencias(unittest.TestCase):
    def test_solo_se_aceptan_canales_y_booleanos_conocidos(self):
        self.assertEqual(entrega.validar_preferencias({"telegram": False}), {"telegram": False})
        for malo in ({}, {"sms": True}, {"telegram": "si"}, {"telegram": True, "web": False}, [], None):
            with self.assertRaises(ValueError, msg=str(malo)):
                entrega.validar_preferencias(malo)


if __name__ == "__main__":
    unittest.main()
