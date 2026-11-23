"""TOTP (RFC 6238) con solo la biblioteca estandar: HMAC-SHA1, 6 digitos, pasos de 30 s. Compatible con Google
Authenticator, Microsoft Authenticator, Authy, 1Password, etc.

Este modulo no toca la base de datos: la proteccion contra repeticion (no aceptar dos veces el mismo codigo) vive en
dos_pasos.py, que guarda el ultimo paso aceptado.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from . import politica


def nuevo_secreto() -> str:
    """Secreto aleatorio en base32 (sin relleno), el formato que esperan las apps autenticadoras."""
    return base64.b32encode(secrets.token_bytes(politica.TOTP_BYTES_SECRETO)).decode().rstrip("=")


def _clave(secreto: str) -> bytes:
    return base64.b32decode(secreto.upper() + "=" * (-len(secreto) % 8))


def paso_actual(ahora: float | None = None) -> int:
    return int((time.time() if ahora is None else ahora) // politica.TOTP_PERIODO_S)


def codigo(secreto: str, paso: int) -> str:
    """Codigo de `paso` (RFC 4226, truncamiento dinamico)."""
    digest = hmac.new(_clave(secreto), struct.pack(">Q", paso), hashlib.sha1).digest()
    desplazamiento = digest[-1] & 0x0F
    numero = struct.unpack(">I", digest[desplazamiento:desplazamiento + 4])[0] & 0x7FFFFFFF
    return str(numero % 10 ** politica.TOTP_DIGITOS).zfill(politica.TOTP_DIGITOS)


def verificar(secreto: str, texto: str, ultimo_paso: int | None = None, ahora: float | None = None) -> int | None:
    """Paso al que pertenece `texto`, o None si no es valido. Solo acepta pasos mayores a `ultimo_paso` (anti-repeticion).

    Se compara en tiempo constante con todos los pasos de la ventana, sin cortar en el primer acierto.
    """
    texto = (texto or "").strip().replace(" ", "")
    if len(texto) != politica.TOTP_DIGITOS or not texto.isdigit():
        return None
    centro, encontrado = paso_actual(ahora), None
    for paso in range(centro - politica.TOTP_VENTANA, centro + politica.TOTP_VENTANA + 1):
        if hmac.compare_digest(codigo(secreto, paso), texto) and (ultimo_paso is None or paso > ultimo_paso):
            encontrado = paso
    return encontrado


def uri_aprovisionamiento(secreto: str, cuenta: str) -> str:
    """otpauth:// que las apps leen del QR (o del enlace)."""
    emisor = quote(politica.EMISOR_TOTP)
    return (f"otpauth://totp/{emisor}:{quote(cuenta)}?secret={secreto}&issuer={emisor}"
            f"&algorithm=SHA1&digits={politica.TOTP_DIGITOS}&period={politica.TOTP_PERIODO_S}")
