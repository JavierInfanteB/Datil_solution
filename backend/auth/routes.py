"""Rutas de autenticacion: logout y verificacion de sesion. El inicio de sesion (usuario + contrasena, 2FA y bloqueo
por intentos fallidos) esta en seguridad/rutas.py."""
from flask import Blueprint, g, jsonify

from auth.jwt_handler import end_session, seconds_until_timeout
from config import Config
from utils.decorators import require_auth

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.route("/logout", methods=["POST"])
@require_auth
def logout():
    end_session(g.current_user["jti"])
    return jsonify({"message": "Sesión cerrada"})


@auth_bp.route("/verify", methods=["GET"])
@require_auth
def verify():
    return jsonify({
        "user": g.current_user,
        "seconds_until_timeout": seconds_until_timeout(g.current_user["jti"]),
        "session_timeout": int(Config.SESSION_TIMEOUT.total_seconds()),
    })
