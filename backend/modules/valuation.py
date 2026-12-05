"""Valoracion por fecha de corte y rendimiento de la cartera (RF-04 y RF-05).

Cada corte guarda con que metodologia (version) y con que insumos se valuo la cartera, de solo insercion; el
rendimiento (TWR y MWR) sale de esa serie diaria y de los depositos y retiros. Las formulas viven en utils/cortes
y utils/rendimiento (sin I/O); aqui solo se lee, se guarda y se responde.

Quien mira: el cliente su cartera; el consultor la de sus clientes asignados; el admin la del cliente que indique
(`client`), igual que en el resto de la API. Cada corte se desglosa por portafolio, y el rendimiento y la comparacion
de periodos se pueden pedir de un portafolio (`account`) ademas del cliente completo.
"""
from datetime import date, datetime, timezone

from flask import Blueprint, g, jsonify, request

from db import conciliacion as conciliaciones
from db import valoracion as repo
from modules.portafolios import cuenta_de_la_peticion
from modules.portfolio import portfolio_views
from utils import audit, comparacion, cortes, rendimiento
from utils.serializacion import plano
from utils.decorators import require_auth, viewed_username

valuation_bp = Blueprint("valuation", __name__, url_prefix="/api/valuation")


def _metodologia(fila):
    return {"clave": fila["clave"], "version": fila["version"]}


def _corte_json(corte):
    corte = dict(corte)
    corte["metodologia"] = {"clave": corte.pop("metodologia_clave"), "version": corte.pop("metodologia_version")}
    return plano(corte)


@valuation_bp.route("/cut", methods=["POST"])
@require_auth
def generate_cut():
    username, error = viewed_username()
    if error:
        return error
    metodologia = repo.metodologia_vigente("valoracion")
    if metodologia is None:
        return jsonify({"error": "No hay una metodología de valoración vigente"}), 409

    # Solo lectura: valuar no debe cobrar cupones ni ejecutar ordenes (ver build_portfolio_view). Un corte por portafolio.
    _, partes = portfolio_views(username, settle=False)
    corte = cortes.armar_corte_cliente([(k["id"], vista) for k, vista in partes], datetime.now(timezone.utc).date())
    corte = cortes.marcar_conciliacion(corte, conciliaciones.estado_cliente(username))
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
    cuenta, error = cuenta_de_la_peticion(username)
    if error:
        return error
    cuenta_id = cuenta["id"] if cuenta else None
    try:
        desde, hasta = date.fromisoformat(request.args.get("from", "")), date.fromisoformat(request.args.get("to", ""))
        resumen = rendimiento.resumen_periodo(repo.serie_patrimonio(username, cuenta_id), repo.flujos_externos(username, cuenta_id),
                                              desde, hasta)
    except ValueError:
        return jsonify({"error": "Indica un periodo válido: from y to en formato AAAA-MM-DD, con from no posterior a to"}), 400
    metodologia = repo.metodologia_vigente("rendimiento")
    resumen["metodologia"] = _metodologia(metodologia) if metodologia else None
    return jsonify(plano(resumen))


def _periodo(username, desde, hasta, cuenta_id=None):
    """Todo lo que se compara de un periodo: rendimiento, movimientos, operaciones y la cartera del ultimo corte."""
    serie, flujos = repo.serie_patrimonio(username, cuenta_id), repo.flujos_externos(username, cuenta_id)
    return {"rendimiento": rendimiento.resumen_periodo(serie, flujos, desde, hasta),
            "movimientos": repo.movimientos_periodo(username, desde, hasta, cuenta_id),
            "operaciones": repo.operaciones_periodo(username, desde, hasta, cuenta_id),
            "cartera": repo.cartera_a_fecha(username, hasta, cuenta_id)}


@valuation_bp.route("/compare", methods=["GET"])
@require_auth
def compare_periods():
    """Compara dos periodos (from_a/to_a contra from_b/to_b): rendimiento, movimientos, operaciones y cartera."""
    username, error = viewed_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username)
    if error:
        return error
    cuenta_id = cuenta["id"] if cuenta else None
    try:
        a = comparacion.periodo(request.args.get("from_a"), request.args.get("to_a"))
        b = comparacion.periodo(request.args.get("from_b"), request.args.get("to_b"))
    except ValueError as exc:
        return jsonify({"error": f"Define los dos periodos (from_a, to_a, from_b, to_b): {exc}"}), 400
    return jsonify(plano(comparacion.comparar(_periodo(username, *a, cuenta_id), _periodo(username, *b, cuenta_id))))
