"""Salud de las integraciones externas (Banxico, Yahoo Finance) (criterio 8). Solo el administrador.

Cada llamada saliente se registra (utils/reintentos); aqui se resume la ventana que define la metodologia `limites`.
"""
from flask import Blueprint, jsonify

from db import integraciones as repo
from db import valoracion as metodologias
from utils import integraciones
from utils.decorators import require_auth, require_role
from utils.serializacion import plano

integrations_bp = Blueprint("integrations", __name__, url_prefix="/api/integrations")


@integrations_bp.route("/status", methods=["GET"])
@require_auth
@require_role("admin")
def status():
    limites = metodologias.metodologia_vigente("limites")
    if limites is None:
        return jsonify({"error": "No hay una metodología de límites vigente"}), 409
    parametros = limites["parametros"]["integraciones"]
    horas = parametros["ventana_horas"]
    return jsonify(plano({"ventana_horas": horas, "metodologia": limites["version"],
                          "fuentes": integraciones.estado_fuentes(repo.resumen(horas), parametros),
                          "fallas": repo.ultimas_fallas(horas), "incidentes_abiertos": repo.incidentes_abiertos(),
                          "incidentes": repo.incidentes()}))
