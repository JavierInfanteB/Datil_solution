"""Consulta y exportacion de la bitacora de auditoria (RF-11). Solo el administrador.

La bitacora es de solo insercion; aqui se consulta con filtros y se exporta a CSV o JSON. Cada exportacion queda anotada en la
propia bitacora con sus filtros, el numero de filas y la huella SHA-256 del archivo entregado (tambien en el encabezado
X-Content-SHA256), para poder comprobar despues que no cambio. El CSV neutraliza las celdas que una hoja de calculo
ejecutaria. `source=access` trae los intentos de acceso en lugar de los cambios y acciones.
"""
from datetime import date, datetime, timezone

from flask import Blueprint, Response, jsonify, request

from db import auditoria as repo
from utils import audit, exportacion
from utils.decorators import require_auth, require_role
from utils.serializacion import plano

audit_log_bp = Blueprint("audit_log", __name__, url_prefix="/api/audit")

LIMITE_MAXIMO = 500
MAX_EXPORTACION = 50000
FORMATOS = {"csv": "text/csv; charset=utf-8", "json": "application/json"}


def _filtros_de_fecha():
    filtros = {}
    for parametro, campo in (("from", "desde"), ("to", "hasta")):
        if request.args.get(parametro):
            try:
                filtros[campo] = date.fromisoformat(request.args[parametro])
            except ValueError:
                raise ValueError(f"{parametro} debe ser AAAA-MM-DD") from None
    if filtros.get("desde") and filtros.get("hasta") and filtros["hasta"] < filtros["desde"]:
        raise ValueError("to no puede ser anterior a from")
    return filtros


def _filtros_de_texto():
    filtros = {}
    for parametro, campo in (("action", "accion"), ("user", "usuario"), ("client", "cliente")):
        if request.args.get(parametro):
            if len(request.args[parametro]) > 50:
                raise ValueError(f"{parametro} es demasiado largo")
            filtros[campo] = request.args[parametro]
    if request.args.get("result"):
        if request.args["result"] not in ("exito", "error"):
            raise ValueError("result debe ser exito o error")
        filtros["resultado"] = request.args["result"]
    return filtros


def _filtros():
    """(origen, filtros): ValueError con el mensaje si algo no es valido."""
    origen = request.args.get("source", "changes")
    if origen not in repo.ORIGENES:
        raise ValueError(f"source debe ser uno de: {', '.join(repo.ORIGENES)}")
    return origen, {**_filtros_de_fecha(), **_filtros_de_texto()}


def _entero(nombre, defecto, minimo, maximo):
    try:
        valor = int(request.args.get(nombre, defecto))
    except ValueError:
        raise ValueError(f"{nombre} debe ser un entero") from None
    if not minimo <= valor <= maximo:
        raise ValueError(f"{nombre} debe estar entre {minimo} y {maximo}")
    return valor


@audit_log_bp.route("/events", methods=["GET"])
@require_auth
@require_role("admin")
def events():
    try:
        origen, filtros = _filtros()
        limite, offset = _entero("limit", 100, 1, LIMITE_MAXIMO), _entero("offset", 0, 0, 10 ** 9)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    filas, total = repo.consultar(origen, filtros, limite, offset)
    return jsonify(plano({"source": origen, "total": total, "limit": limite, "offset": offset, "events": filas}))


@audit_log_bp.route("/export", methods=["GET"])
@require_auth
@require_role("admin")
def export():
    formato = request.args.get("format", "csv")
    if formato not in FORMATOS:
        return jsonify({"error": f"format debe ser uno de: {', '.join(FORMATOS)}"}), 400
    try:
        origen, filtros = _filtros()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    filas, total = repo.consultar(origen, filtros, MAX_EXPORTACION, 0, ascendente=True)
    if total > MAX_EXPORTACION:
        return jsonify({"error": f"La exportación excede {MAX_EXPORTACION} filas ({total}); acota el periodo o los filtros"}), 413

    contenido = (exportacion.a_csv(filas, repo.COLUMNAS) if formato == "csv" else exportacion.a_json(plano(filas))).encode("utf-8")
    huella = exportacion.huella(contenido)
    audit.record_action("exportacion_auditoria", "auditoria_general", origen, None,
                        {"formato": formato, "origen": origen, "filtros": {k: v.isoformat() if isinstance(v, date) else v for k, v in filtros.items()},
                         "filas": len(filas), "sha256": huella})
    nombre = exportacion.nombre_archivo("auditoria" if origen == "changes" else "accesos", datetime.now(timezone.utc), formato)
    return Response(contenido, mimetype=FORMATOS[formato], headers={
        "Content-Disposition": f'attachment; filename="{nombre}"', "X-Content-SHA256": huella, "X-Row-Count": str(len(filas)),
        "Cache-Control": "no-store"})
