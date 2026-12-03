"""Monitoreo de la cartera y alertas con ciclo de atencion y plazo (RF-08).

Las reglas viven en utils/monitoreo y el ciclo en utils/ciclo_alerta (sin I/O); los umbrales, los plazos por prioridad y
las prioridades que se notifican salen de la metodologia `limites` vigente. Escanear genera las alertas que hoy
corresponden sin repetir las ya abiertas y avisa al cliente segun la prioridad. El consultor atiende las de sus clientes y el
admin las de todos; el cliente solo las ve.
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request

from db import eventos
from db import idoneidad as perfiles
from db import monitoreo as repo
from db import valoracion as metodologias
from modules.portfolio import build_portfolio_view
from utils import audit, ciclo_alerta, monitoreo, notifications
from utils.accounts import clients_of
from utils.decorators import has_permission, require_auth, require_role, viewed_username
from utils.serializacion import plano

monitoring_bp = Blueprint("monitoring", __name__, url_prefix="/api/monitoring")

SISTEMA = {"username": "sistema", "name": "Monitoreo Datil"}


def _ahora():
    return datetime.now(timezone.utc)


def _con_plazo(alerta, ahora):
    alerta = dict(alerta)
    alerta["sla"] = ciclo_alerta.estado_sla(alerta, ahora)
    return alerta


def _alcance():
    """(usuarios del alcance o None si es todo, error): lo que el consultor atiende son sus clientes; el admin, todo."""
    user = g.current_user
    if user["role"] == "admin":
        return None, None
    if user["role"] != "consultor" or not has_permission(user, "consultor"):
        audit.record_denied(f"sin permiso para {request.path}")
        return None, (jsonify({"error": "Permiso denegado"}), 403)
    return [cl["username"] for cl in clients_of(user["username"])], None


def _puede_ver(cliente):
    user = g.current_user
    if user["role"] == "admin":
        return True
    if user["role"] == "usuario":
        return cliente == user["username"] and has_permission(user, "portfolio")
    return has_permission(user, "consultor") and any(cl["username"] == cliente for cl in clients_of(user["username"]))


# ------------------------------------------------------------------------------- escaneo


@monitoring_bp.route("/scan", methods=["POST"])
@require_auth
def scan():
    username, error = viewed_username()
    if error:
        return error
    limites, idoneidad = metodologias.metodologia_vigente("limites"), metodologias.metodologia_vigente("idoneidad")
    if limites is None or idoneidad is None:
        return jsonify({"error": "No hay metodologías vigentes de límites e idoneidad"}), 409
    ahora = _ahora()
    perfil = perfiles.perfil_actual(username)
    vista = build_portfolio_view(username, settle=False)
    ventana = limites["parametros"].get("eventos_dias", monitoreo.EVENTOS_DIAS)
    proximos = eventos.proximos({h["symbol"] for h in vista["holdings"]}, ahora.date(), ahora.date() + timedelta(days=ventana))
    candidatas = monitoreo.evaluar(
        vista, perfil and {"categoria": perfil["categoria"], "vigente_hasta": perfil["vigente_hasta"]},
        limites["parametros"], idoneidad["parametros"]["matriz"], metodologias.serie_patrimonio(username), ahora.date(), ahora,
        eventos=proximos)
    nuevas = repo.crear(username, candidatas, limites["id"], limites["parametros"]["sla_horas"], g.current_user["id"])
    avisar = set(limites["parametros"].get("notificar_prioridades", []))
    for a in nuevas:
        if a["prioridad"] in avisar:
            notifications.add(username, SISTEMA, "alerta", f"Alerta {a['prioridad']}: {a['regla'].replace('_', ' ').lower()}", a["mensaje"])
    audit.record_action("monitoreo_escaneo", "alertas_monitoreo", username, username,
                        {"evaluadas": len(candidatas), "nuevas": len(nuevas), "metodologia": limites["version"]})
    return jsonify(plano({"evaluadas": len(candidatas), "nuevas": [_con_plazo(a, ahora) for a in nuevas]}))


# ------------------------------------------------------------------------------- consulta


@monitoring_bp.route("/alerts", methods=["GET"])
@require_auth
def list_alerts():
    username, error = viewed_username()
    if error:
        return error
    estado = request.args.get("state", "abiertas")
    if estado not in repo.FILTRO_ESTADO:
        return jsonify({"error": f"state debe ser uno de: {', '.join(repo.FILTRO_ESTADO)}"}), 400
    ahora = _ahora()
    return jsonify({"alerts": plano([_con_plazo(a, ahora) for a in repo.listar(estado, cliente=username)])})


@monitoring_bp.route("/alerts/<int:alert_id>", methods=["GET"])
@require_auth
def get_alert(alert_id):
    alerta = repo.leer(alert_id)
    if alerta is None or not _puede_ver(alerta["cliente"]):
        return jsonify({"error": "Alerta no encontrada"}), 404
    return jsonify(plano(_con_plazo(alerta, _ahora())))


@monitoring_bp.route("/inbox", methods=["GET"])
@require_auth
@require_role("consultor", "admin")
def inbox():
    alcance, error = _alcance()
    if error:
        return error
    ahora = _ahora()
    alertas = [_con_plazo(a, ahora) for a in repo.listar("abiertas", clientes=alcance)]
    alertas.sort(key=lambda a: (monitoreo.PRIORIDADES.index(a["prioridad"]), a["vence_sla_en"]))
    return jsonify({"alerts": plano(alertas)})


@monitoring_bp.route("/sla", methods=["GET"])
@require_auth
@require_role("consultor", "admin")
def sla():
    alcance, error = _alcance()
    if error:
        return error
    return jsonify(plano(ciclo_alerta.resumen_sla(repo.listar("todas", clientes=alcance), _ahora())))


# ------------------------------------------------------------------------------- atencion


@monitoring_bp.route("/alerts/<int:alert_id>/status", methods=["POST"])
@require_auth
@require_role("consultor", "admin")
def change_status(alert_id):
    alerta = repo.leer(alert_id)
    alcance, error = _alcance()
    if error:
        return error
    if alerta is None or (alcance is not None and alerta["cliente"] not in alcance):
        return jsonify({"error": "Alerta no encontrada"}), 404
    cuerpo = request.get_json(silent=True) or {}
    try:
        actualizada = repo.cambiar_estado(alert_id, cuerpo.get("status"), cuerpo.get("note"), g.current_user["id"])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    audit.record_action("alerta_estado", "alertas_monitoreo", alert_id, alerta["cliente"],
                        {"de": alerta["estado"], "a": actualizada["estado"], "regla": alerta["regla"]})
    return jsonify(plano(_con_plazo(actualizada, _ahora())))
