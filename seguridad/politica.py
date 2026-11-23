"""Politica de seguridad de acceso: todos los umbrales en un solo lugar, ajustables por variable de entorno.

Valores por defecto pensados para una app financiera de uso interno:
  * 5 fallos seguidos bloquean la cuenta 15 min; sigue fallando y el bloqueo crece (1 h con 8 fallos, 24 h con 12).
  * Un fallo cuenta hasta que el usuario entra bien o pasan 24 h (lo que ocurra primero).
  * Una misma IP con 30 fallos en 15 min queda bloqueada hasta que pasen 15 min sin fallar (frena el rociado de
    contrasenas sobre muchas cuentas).
"""
import os

import config  # noqa: F401  (al importarlo se carga backend/.env antes de leer las variables de abajo)


def _entero(nombre, defecto):
    try:
        valor = int(os.environ.get(nombre, defecto))
    except ValueError:
        return defecto
    return valor if valor > 0 else defecto


# --- Bloqueo por intentos fallidos -------------------------------------------------------------------------------------
# (fallos desde el ultimo acceso correcto, minutos de bloqueo): se aplica el escalon mas alto alcanzado.
ESCALONES_BLOQUEO = (
    (_entero("SEGURIDAD_FALLOS_BLOQUEO", 5), _entero("SEGURIDAD_MINUTOS_BLOQUEO", 15)),
    (8, 60),
    (12, 24 * 60),
)
VENTANA_FALLOS_HORAS = 24
IP_MAX_FALLOS = _entero("SEGURIDAD_IP_MAX_FALLOS", 30)
IP_VENTANA_MINUTOS = 15

# --- Verificacion en dos pasos -----------------------------------------------------------------------------------------
EMISOR_TOTP = "Datil Solution"
TOTP_DIGITOS = 6
TOTP_PERIODO_S = 30
TOTP_VENTANA = 1                  # se aceptan el paso anterior y el siguiente (reloj desfasado hasta 30 s)
TOTP_BYTES_SECRETO = 20           # 160 bits, el tamano que recomienda el RFC 4226

DESAFIO_VIGENCIA_MIN = 10         # minutos que dura el reto desde que se pide
DESAFIO_MAX_INTENTOS = 5          # codigos distintos que se pueden probar contra un mismo reto
CORREO_MAX_ENVIOS = 3             # envios por reto (con "reenviar")
CORREO_ESPERA_REENVIO_S = 30
CORREO_MAX_ENVIOS_15MIN = 6       # tope por usuario en 15 min (evita usar el sistema para llenar un buzon)

# --- Correo ------------------------------------------------------------------------------------------------------------
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = _entero("SMTP_PORT", 587)
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "") or SMTP_USER
SMTP_SSL = os.environ.get("SMTP_SSL", "") == "1"          # 1 = SSL directo (puerto 465); si no, STARTTLS
# SOLO para desarrollo: sin SMTP, el codigo se imprime en la consola del servidor. Nunca activarlo en produccion.
CODIGO_EN_CONSOLA = os.environ.get("SEGURIDAD_CODIGO_EN_CONSOLA", "") == "1"
