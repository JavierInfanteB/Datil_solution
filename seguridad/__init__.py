"""Seguridad de acceso de Datil: verificacion en dos pasos (TOTP / correo) y bloqueo temporal
por intentos fallidos. Vive fuera de backend/ para mantenerla separada; el backend la importa (backend/app.py agrega
la raiz del proyecto al path) y registra `seguridad_bp` en backend/routes.py.

  politica.py     umbrales y configuracion (SMTP, tiempos, topes)
  contrasenas.py  politica de contrasenas robustas (la misma esta en frontend/src/utils/passwordPolicy.js)
  bloqueo.py      bloqueo por cuenta e IP a partir de intentos_login
  totp.py         TOTP (RFC 6238) sin dependencias
  correo.py       envio del codigo por correo
  repositorio.py  SQL
  dos_pasos.py    activar/comprobar/desactivar la verificacion
  acceso.py       flujo de inicio de sesion en dos pasos
  rutas.py        endpoints Flask
Tablas: database/schema/090_seguridad_2fa.sql.
"""
from .rutas import seguridad_bp

__all__ = ["seguridad_bp"]
