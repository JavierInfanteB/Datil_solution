"""Valoracion por fecha de corte y rendimiento de la cartera (RF-04 y RF-05).

Cada corte guarda con que metodologia (version) y con que insumos se valuo la cartera, de solo insercion; el
rendimiento (TWR y MWR) sale de esa serie diaria y de los depositos y retiros. Las formulas viven en utils/cortes
y utils/rendimiento (sin I/O); aqui solo se lee, se guarda y se responde.

Quien mira: el cliente su cartera; el consultor la de sus clientes asignados; el admin la del cliente que indique
(`client`), igual que en el resto de la API.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from flask import Blueprint, g, jsonify, request

from db import valoracion as repo
from modules.portfolio import build_portfolio_view
from utils import audit, cortes, rendimiento
from utils.decorators import require_auth, viewed_username

valuation_bp = Blueprint("valuation", __name__, url_prefix="/api/valuation")


def _plano(valor):
    """Decimal -> float y fechas -> texto ISO, para que el JSON de la API sea el que espera el frontend."""
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {k: _plano(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_plano(v) for v in valor]
    return valor


def _metodologia(fila):
    return {"clave": fila["clave"], "version": fila["version"]}


def _corte_json(corte):
    corte = dict(corte)
    corte["metodologia"] = {"clave": corte.pop("metodologia_clave"), "version": corte.pop("metodologia_version")}
    return _plano(corte)


@valuation_bp.route("/cut", methods=["POST"])
@require_auth
def generate_cut():
    username, error = viewed_username()
    if error:
        return error
    metodologia = repo.metodologia_vigente("valoracion")
    if metodologia is None:
        return jsonify({"error": "No hay una metodología de valoración vigente"}), 409

    # Solo lectura: valuar no debe cobrar cupones ni ejecutar ordenes (ver build_portfolio_view).
    corte = cortes.armar_corte(build_portfolio_view(username, settle=False), datetime.now(timezone.utc).date())
    corte_id = repo.guardar_corte(username, corte, metodologia["id"], g.current_user["id"])
    if corte_id is None:
        return jsonify({"error": "Ya existe el corte de hoy con la metodología vigente"}), 409
    audit.record_action("corte_valoracion", "cortes_valoracion", corte_id, username,
                        {"fecha_corte": corte["fecha_corte"].isoformat(), "metodologia": metodologia["version"],
                         "patrimonio_mxn": float(corte["patrimonio_mxn"]), "calidad": corte["calidad"]})
    return jsonify(_corte_json(repo.leer_corte(username, corte_id))), 201


@valuation_bp.route("/cuts", methods=["GET"])
@require_auth
def list_cuts():
    username, error = viewed_username()
    if error:
        return error
    return jsonify({"cuts": [_corte_json(k) for k in repo.listar_cortes(username)]})


@valuation_bp.route("/cuts/<int:cut_id>", methods=["GET"])
@require_auth
def get_cut(cut_id):
    username, error = viewed_username()
    if error:
        return error
    corte = repo.leer_corte(username, cut_id)
    if corte is None:
        return jsonify({"error": "Corte no encontrado"}), 404
    return jsonify(_corte_json(corte))


@valuation_bp.route("/performance", methods=["GET"])
@require_auth
def performance():
    username, error = viewed_username()
    if error:
        return error
    try:
        desde, hasta = date.fromisoformat(request.args.get("from", "")), date.fromisoformat(request.args.get("to", ""))
        resumen = rendimiento.resumen_periodo(repo.serie_patrimonio(username), repo.flujos_externos(username), desde, hasta)
    except ValueError:
        return jsonify({"error": "Indica un periodo válido: from y to en formato AAAA-MM-DD, con from no posterior a to"}), 400
    metodologia = repo.metodologia_vigente("rendimiento")
    resumen["metodologia"] = _metodologia(metodologia) if metodologia else None
    return jsonify(_plano(resumen))
