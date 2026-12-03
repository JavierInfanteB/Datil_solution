"""Administracion de metodologias y calendario (RF-12). Solo el administrador.

Cambiar una metodologia abre una version nueva (la anterior se cierra hoy) con quien la hizo y su justificacion en la
auditoria; los parametros se fusionan sobre los vigentes y se validan enteros (utils/catalogos). Las versiones con fecha
futura no existen: un cambio rige desde hoy. El calendario de dias inhabiles solo agrega.
"""
from datetime import date

from flask import Blueprint, g, jsonify, request

from db import catalogos as repo
from utils import audit, catalogos, monedas
from utils.decorators import require_auth, require_role
from utils.serializacion import plano

catalogs_bp = Blueprint("catalogs", __name__, url_prefix="/api/catalogs")

MAX_DESCRIPCION = 1000


@catalogs_bp.route("/methodologies", methods=["GET"])
@require_auth
@require_role("admin")
def list_methodologies():
    return jsonify({"methodologies": plano(repo.vigentes())})


@catalogs_bp.route("/methodologies/<clave>", methods=["GET"])
@require_auth
@require_role("admin")
def methodology_history(clave):
    if clave not in catalogos.CLAVES:
        return jsonify({"error": "Metodología no encontrada"}), 404
    return jsonify({"versions": plano(repo.historial(clave))})


@catalogs_bp.route("/methodologies/<clave>", methods=["POST"])
@require_auth
@require_role("admin")
def new_version(clave):
    if clave not in catalogos.CLAVES:
        return jsonify({"error": "Metodología no encontrada"}), 404
    actual = repo.vigente(clave)
    if actual is None:
        return jsonify({"error": "No hay una versión vigente de la que partir"}), 409
    cuerpo = request.get_json(silent=True) or {}
    cambios = cuerpo.get("parameters")
    descripcion = (cuerpo.get("description") or actual["descripcion"]).strip()
    try:
        if not isinstance(cambios, dict) or not cambios:
            raise ValueError("Indica los parámetros que cambian (parameters)")
        if len(descripcion) > MAX_DESCRIPCION:
            raise ValueError(f"La descripción excede {MAX_DESCRIPCION} caracteres")
        catalogos.validar_justificacion(cuerpo.get("justification"))
        parametros = catalogos.fusionar(actual["parametros"], cambios)
        catalogos.validar_parametros(clave, parametros)
        version = catalogos.siguiente_version(actual["version"], cuerpo.get("change"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    nueva = repo.abrir_version(clave, version, descripcion, parametros, g.current_user["id"])
    audit.record_action("metodologia_version", "metodologias", nueva["id"], None,
                        {"clave": clave, "de": actual["version"], "a": version, "cambios": cambios,
                         "justificacion": cuerpo["justification"].strip()})
    return jsonify(plano(nueva)), 201


@catalogs_bp.route("/calendar", methods=["GET"])
@require_auth
@require_role("admin")
def list_calendar():
    try:
        anio = int(request.args.get("year", date.today().year))
    except ValueError:
        return jsonify({"error": "year debe ser un año"}), 400
    return jsonify({"year": anio, "holidays": plano(repo.dias_inhabiles(anio))})


@catalogs_bp.route("/calendar", methods=["POST"])
@require_auth
@require_role("admin")
def add_holiday():
    cuerpo = request.get_json(silent=True) or {}
    try:
        dia = date.fromisoformat(str(cuerpo.get("date", "")))
    except ValueError:
        return jsonify({"error": "date debe ser AAAA-MM-DD"}), 400
    descripcion = (cuerpo.get("description") or "").strip()
    if not 1 <= len(descripcion) <= 100:
        return jsonify({"error": "description es obligatoria y de hasta 100 caracteres"}), 400
    if not repo.agregar_dia_inhabil(dia, descripcion):
        return jsonify({"error": "Ese día ya está en el calendario"}), 409
    audit.record_action("calendario_dia_inhabil", "dias_inhabiles", dia.isoformat(), None, {"descripcion": descripcion})
    return jsonify({"date": dia.isoformat(), "description": descripcion}), 201


# ------------------------------------------------------------------------------------------ monedas


@catalogs_bp.route("/currencies", methods=["GET"])
@require_auth
@require_role("admin")
def list_currencies():
    return jsonify({"currencies": plano(repo.monedas_vigentes())})


@catalogs_bp.route("/currencies/<codigo>", methods=["GET"])
@require_auth
@require_role("admin")
def currency_history(codigo):
    versiones = repo.historial_moneda(codigo.upper())
    if not versiones:
        return jsonify({"error": "Moneda no encontrada"}), 404
    return jsonify({"versions": plano(versiones)})


@catalogs_bp.route("/currencies", methods=["POST"])
@require_auth
@require_role("admin")
def change_currency():
    """Alta de una moneda o cambio de la vigente: abre una version nueva con su justificacion y responsable."""
    cuerpo = request.get_json(silent=True) or {}
    codigo = str(cuerpo.get("code") or "").strip().upper()
    actual = repo.moneda_vigente(codigo)
    try:
        datos = monedas.validar(cuerpo, actual, en_uso=repo.instrumentos_en_moneda(codigo) if actual else 0)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    nueva = repo.abrir_version_moneda(datos, cuerpo["justification"], g.current_user["id"])
    audit.record_action("moneda_catalogo", "monedas", datos["codigo"], None,
                        {"antes": actual and {k: actual[k] for k in ("nombre", "decimales", "activa")},
                         "despues": {k: datos[k] for k in ("nombre", "decimales", "activa")}, "justificacion": cuerpo["justification"].strip()})
    return jsonify(plano(nueva)), 201
