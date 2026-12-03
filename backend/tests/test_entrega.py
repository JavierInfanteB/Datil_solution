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


class CanalCorreo(unittest.TestCase):
    def test_el_correo_va_si_el_usuario_lo_tiene_registrado_y_no_lo_apago(self):
        self.assertEqual(entrega.canales({}, tiene_telegram=False, tiene_correo=True), ["web", "correo"])
        self.assertEqual(entrega.canales({"correo": None}, tiene_telegram=False, tiene_correo=True), ["web", "correo"])
        self.assertEqual(entrega.canales({"correo": False}, tiene_telegram=False, tiene_correo=True), ["web"])

    def test_sin_correo_registrado_no_se_manda_aunque_la_preferencia_este_activa(self):
        self.assertEqual(entrega.canales({"correo": True}, tiene_telegram=False, tiene_correo=False), ["web"])

    def test_los_dos_canales_externos_son_independientes_y_el_orden_es_estable(self):
        self.assertEqual(entrega.canales({}, tiene_telegram=True, tiene_correo=True), ["web", "telegram", "correo"])
        self.assertEqual(entrega.canales({"telegram": False}, tiene_telegram=True, tiene_correo=True), ["web", "correo"])
        self.assertEqual(entrega.canales({"correo": False}, tiene_telegram=True, tiene_correo=True), ["web", "telegram"])

    def test_sin_indicar_correo_el_comportamiento_anterior_no_cambia(self):
        self.assertEqual(entrega.canales({}, tiene_telegram=True), ["web", "telegram"])

    def test_la_preferencia_de_correo_se_acepta(self):
        self.assertEqual(entrega.validar_preferencias({"correo": False, "telegram": True}), {"correo": False, "telegram": True})
        with self.assertRaises(ValueError):
            entrega.validar_preferencias({"correo": "si"})


if __name__ == "__main__":
    unittest.main()
