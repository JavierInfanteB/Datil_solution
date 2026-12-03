"""Perfil de riesgo del cliente y idoneidad de sus compras (RF-06 y RF-07).

Las reglas viven en utils/perfil_riesgo y utils/idoneidad (sin I/O) y sus numeros en las metodologias `idoneidad` y
`limites`; aqui se leen y se guardan los perfiles, se arma lo que la idoneidad necesita (perfil, instrumento, cartera,
parametros) y se registran las excepciones. La compra (modules/trading) llama a `evaluate_purchase`.

Quien mira: el cliente su perfil; el consultor el de sus clientes asignados; el admin el del cliente que indique.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import Blueprint, g, jsonify, request

from db import idoneidad as repo
from db import valoracion as metodologias
from modules.portfolio import build_portfolio_view
from utils import audit, idoneidad, perfil_riesgo
from utils.decorators import require_auth, viewed_username
from utils.serializacion import plano

suitability_bp = Blueprint("suitability", __name__, url_prefix="/api/suitability")

FUENTE_POR_ROL = {"usuario": "cliente", "consultor": "consultor", "admin": "admin"}
MIN_JUSTIFICACION = 10


def _ahora():
    return datetime.now(timezone.utc)


def _perfil_json(fila):
    fila = dict(fila)
    fila["metodologia"] = {"clave": fila.pop("metodologia_clave"), "version": fila.pop("metodologia_version")}
    return plano(fila)


# --------------------------------------------------------------------------------- perfil


@suitability_bp.route("/profile", methods=["GET"])
@require_auth
def get_profile():
    username, error = viewed_username()
    if error:
        return error
    perfil, ahora = repo.perfil_actual(username), _ahora()
    vigente_hasta = perfil["vigente_hasta"] if perfil else None
    return jsonify({
        "profile": _perfil_json(perfil) if perfil else None,
        "vencido": perfil_riesgo.vencido(vigente_hasta, ahora),
        "dias_para_vencer": perfil_riesgo.dias_para_vencer(vigente_hasta, ahora),
        "por_renovar": perfil_riesgo.por_renovar(vigente_hasta, ahora),
    })


@suitability_bp.route("/profile/history", methods=["GET"])
@require_auth
def profile_history():
    username, error = viewed_username()
    if error:
        return error
    return jsonify({"profiles": [_perfil_json(p) for p in repo.historial_perfiles(username)]})


@suitability_bp.route("/profile", methods=["POST"])
@require_auth
def create_profile():
    username, error = viewed_username()
    if error:
        return error
    body = request.get_json(silent=True) or {}
    try:
        cuestionario = perfil_riesgo.validar_cuestionario(body.get("questionnaire"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if body.get("consent") is not True:
        return jsonify({"error": "Se requiere el consentimiento firmado del cliente para registrar su perfil"}), 400
    clases = body.get("restricted_classes", [])
    if not isinstance(clases, list) or any(c not in idoneidad.CLASES for c in clases):
        return jsonify({"error": f"restricted_classes debe ser una lista con valores de: {', '.join(idoneidad.CLASES)}"}), 400
    esg = body.get("esg_preference", False)
    if not isinstance(esg, bool):
        return jsonify({"error": "esg_preference debe ser verdadero o falso"}), 400
    metodologia = metodologias.metodologia_vigente("idoneidad")
    if metodologia is None:
        return jsonify({"error": "No hay una metodología de idoneidad vigente"}), 409

    resultado, ahora = perfil_riesgo.puntuar(cuestionario), _ahora()
    perfil_id = repo.guardar_perfil(
        username, cuestionario, resultado, esg, list(dict.fromkeys(clases)), FUENTE_POR_ROL[g.current_user["role"]], ahora,
        perfil_riesgo.vigente_hasta(ahora), metodologia["id"], g.current_user["id"])
    audit.record_action("perfil_riesgo", "perfiles_riesgo", perfil_id, username,
                        {"categoria": resultado["categoria"], "puntaje": float(resultado["puntaje"]), "topes": resultado["topes"],
                         "metodologia": metodologia["version"]})
    perfil = next(p for p in repo.historial_perfiles(username) if p["id"] == perfil_id)
    return jsonify({"profile": _perfil_json(perfil), "scoring": plano(resultado)}), 201


# ------------------------------------------------------------------------------ idoneidad


def _parametros():
    """(parametros para el motor, id de la metodologia de idoneidad): matriz y niveles de `idoneidad`, limites de `limites`."""
    reglas, limites = metodologias.metodologia_vigente("idoneidad"), metodologias.metodologia_vigente("limites")
    if reglas is None or limites is None:
        raise RuntimeError("Faltan las metodologías vigentes de idoneidad y límites")
    parametros = {**reglas["parametros"], "limite_emisor_pct": limites["parametros"]["emisor_pct"],
                  "limite_divisa_pct": limites["parametros"]["divisa_extranjera_pct"]}
    return parametros, reglas["id"]


def _instrumento(order, parametros, price_data, bond, hoy):
    niveles = parametros["nivel_riesgo"]
    if order["asset_type"] == "bono":
        return {"simbolo": order["symbol"], "tipo": bond["kind"], "nivel_riesgo": niveles.get(bond["kind"], niveles["bono_m"]),
                "liquidez": "media", "vencimiento": hoy + timedelta(days=bond["term_days"]), "moneda": "MXN", "activo": True}
    nivel = repo.nivel_accion(order["symbol"])
    return {"simbolo": order["symbol"], "tipo": idoneidad.TIPO_ACCION, "liquidez": "alta", "vencimiento": None,
            "nivel_riesgo": niveles.get(f"accion_{nivel}", niveles["accion_sin_calificar"]),
            "moneda": price_data["currency"], "activo": True}


def _cartera(username):
    vista = build_portfolio_view(username, settle=False)  # solo lectura: evaluar no cobra cupones ni ejecuta ordenes
    posiciones = [{"simbolo": h["symbol"], "tipo": h["kind"] if h["type"] == "bono" else idoneidad.TIPO_ACCION,
                   "valor_mxn": Decimal(str(h["value"])), "moneda": "MXN" if h["type"] == "bono" else h["currency"]}
                  for h in vista["holdings"] if h.get("value") is not None]
    return {"patrimonio": Decimal(str(vista["portfolio_total"])), "posiciones": posiciones}


def evaluate_purchase(username, order, price_data=None, fx_rate=None, bond=None):
    """(resultado de idoneidad, id de la metodologia con que se evaluo) para la compra `order` del cliente."""
    parametros, metodologia_id = _parametros()
    ahora = _ahora()
    if order["asset_type"] == "bono":
        monto = Decimal(str(order["amount_mxn"]))
    else:
        monto = Decimal(str(order["quantity"])) * Decimal(str(price_data["price"])) * Decimal(str(fx_rate))
    perfil = repo.perfil_actual(username)
    resultado = idoneidad.evaluar(
        perfil, _instrumento(order, parametros, price_data, bond, ahora.date()), parametros, ahora, _cartera(username), monto)
    resultado["monto_mxn"] = monto.quantize(Decimal("0.01"))
    return plano(resultado), metodologia_id


def valid_ack(ack):
    """La aceptacion de una advertencia: justificacion escrita y que el cliente la reconoce."""
    return (isinstance(ack, dict) and isinstance(ack.get("justification"), str)
            and len(ack["justification"].strip()) >= MIN_JUSTIFICACION and ack.get("client_acknowledged") is True)


def record_exception(username, order, resultado, metodologia_id, ack):
    """Deja la excepcion aceptada (se llama dentro de la misma transaccion que la compra)."""
    repo.guardar_excepcion(
        username, order["symbol"], resultado["detalle"]["instrumento"]["tipo"], resultado["monto_mxn"],
        [h["codigo"] for h in resultado["advertencias"]], ack["justification"].strip(), g.current_user["id"], resultado, metodologia_id)
