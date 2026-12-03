"""Tablero por rol (RF-08, criterio 7): el cliente ve su estado y lo que le toca hacer; el consultor, sus clientes con semaforo;
el administrador, todos los clientes y la salud de la operacion. Todo lleva la fecha de corte de la que sale.

La logica (semaforo, filtros, totales, pendientes) vive en utils/tablero sin I/O; aqui se leen los datos por lote y se responde.
Los clientes se juzgan por su ultimo corte de valoracion guardado, no por precios en vivo, para que el tablero sea rapido y
reproducible. El cliente si ve su cartera valuada hoy. La exportacion lleva la huella SHA-256 del archivo, como la de auditoria.
"""
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, Response, g, jsonify, request

from db import conciliacion as conciliaciones
from db import eventos as eventos_repo
from db import idoneidad as perfiles
from db import integraciones as integraciones_repo
from db import monitoreo as alertas_repo
from db import tablero as repo
from db import valoracion as valoracion_repo
from modules.portfolio import build_portfolio_view
from utils import audit, ciclo_alerta, exportacion, integraciones, rendimiento, tablero
from utils.accounts import clients_of, load_users
from utils.decorators import has_permission, require_auth, require_permission
from utils.serializacion import plano

tablero_bp = Blueprint("tablero", __name__, url_prefix="/api/tablero")

EVENTOS_DIAS_TABLERO = 90   # el cliente ve con anticipacion los eventos de lo que tiene
FORMATOS = {"csv": "text/csv; charset=utf-8", "json": "application/json"}


def _ahora():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------------------- cliente


def _tablero_cliente(usuario, ahora):
    hoy = ahora.date()
    vista = build_portfolio_view(usuario, settle=False)
    try:
        resumen = rendimiento.resumen_periodo(valoracion_repo.serie_patrimonio(usuario), valoracion_repo.flujos_externos(usuario),
                                              hoy - timedelta(days=30), hoy)
        resultado = {k: resumen[k] for k in ("desde", "hasta", "valor_inicial", "valor_final", "aportaciones", "retiros", "ganancia", "twr", "mwr")}
    except ValueError:
        resultado = None
    alertas = tablero.resumen_alertas(alertas_repo.listar("abiertas", cliente=usuario), ahora)
    perfil = tablero.estado_perfil(perfiles.perfil_actual(usuario), ahora)
    conciliacion = conciliaciones.estado_cliente(usuario)
    corte = valoracion_repo.ultimo_corte(usuario)
    return {"rol": "usuario", "fecha_corte": hoy.isoformat(), "calculado_en": ahora.isoformat(),
            "patrimonio": {"total": vista["portfolio_total"], "invertido": vista["invested_total"], "efectivo": vista["cash"],
                           "posiciones": vista["holdings_count"], "incompleto": vista["incomplete"]},
            "rendimiento_30d": resultado, "alertas": alertas, "perfil": perfil, "conciliacion": conciliacion, "ultimo_corte": corte,
            "pendientes": tablero.pendientes_cliente(perfil, alertas, conciliacion, corte),
            "eventos": eventos_repo.proximos({h["symbol"] for h in vista["holdings"]}, hoy, hoy + timedelta(days=EVENTOS_DIAS_TABLERO))}


# ------------------------------------------------------------------------------- supervision


def _alcance(user):
    """(clientes, error): los del consultor, o todos para el admin (con los filtros `consultant` y `client` de la pantalla)."""
    if user["role"] == "consultor":
        if not has_permission(user, "consultor"):
            audit.record_denied(f"sin permiso para {request.path}")
            return None, (jsonify({"error": "Permiso denegado"}), 403)
        clientes = clients_of(user["username"])
    else:
        jefe = request.args.get("consultant")
        clientes = [u for u in load_users() if u["role"] == "usuario" and (not jefe or u.get("consultant") == jefe)]
    solo = request.args.get("client")
    return [c for c in clientes if not solo or c["username"] == solo], None


def _filas(user, ahora):
    """(todas las filas del alcance, las filtradas y ordenadas, error)."""
    clientes, error = _alcance(user)
    if error:
        return None, None, error
    usuarios = [c["username"] for c in clientes]
    cortes, perfiles_, conciliacion = repo.ultimos_cortes(usuarios), repo.perfiles_actuales(usuarios), conciliaciones.estados_clientes(usuarios)
    alertas = {u: [] for u in usuarios}
    for a in alertas_repo.listar("abiertas", clientes=usuarios):
        alertas[a["cliente"]].append(a)
    todas = [tablero.fila_cliente(c, cortes.get(c["username"]), alertas[c["username"]], perfiles_.get(c["username"]),
                                  conciliacion[c["username"]], ahora) for c in clientes]
    try:
        visibles = tablero.filtrar(todas, request.args.get("state"), request.args.get("profile"))
    except ValueError as exc:
        return None, None, (jsonify({"error": str(exc)}), 400)
    return todas, tablero.ordenar(visibles), None


def _operacion(ahora):
    limites = valoracion_repo.metodologia_vigente("limites")
    estado_integraciones = None
    if limites is not None:
        parametros = limites["parametros"]["integraciones"]
        estado_integraciones = {"ventana_horas": parametros["ventana_horas"],
                                "fuentes": integraciones.estado_fuentes(integraciones_repo.resumen(parametros["ventana_horas"]), parametros)}
    return {"sla": ciclo_alerta.resumen_sla(alertas_repo.listar("todas"), ahora), "ultima_conciliacion": repo.ultima_conciliacion(),
            "ultima_carga": repo.ultima_carga(), "integraciones": estado_integraciones, "metodologias": repo.metodologias_vigentes(),
            "incidentes_abiertos": integraciones_repo.incidentes_abiertos()}


@tablero_bp.route("", methods=["GET"])
@require_auth
@require_permission("tablero")
def ver():
    user, ahora = g.current_user, _ahora()
    if user["role"] == "usuario":
        return jsonify(plano(_tablero_cliente(user["username"], ahora)))
    todas, visibles, error = _filas(user, ahora)
    if error:
        return error
    cuerpo = {"rol": user["role"], "fecha_corte": ahora.date().isoformat(), "calculado_en": ahora.isoformat(),
              "filtros": {"state": request.args.get("state"), "profile": request.args.get("profile"), "client": request.args.get("client"),
                          "consultant": request.args.get("consultant") if user["role"] == "admin" else None},
              "totales": tablero.totales(todas), "mostrando": len(visibles), "clientes": visibles}
    if user["role"] == "admin":
        cuerpo["operacion"] = _operacion(ahora)
    return jsonify(plano(cuerpo))


@tablero_bp.route("/export", methods=["GET"])
@require_auth
@require_permission("tablero")
def exportar():
    user, ahora = g.current_user, _ahora()
    if user["role"] == "usuario":
        return jsonify({"error": "Permiso denegado"}), 403
    formato = request.args.get("format", "csv")
    if formato not in FORMATOS:
        return jsonify({"error": f"format debe ser uno de: {', '.join(FORMATOS)}"}), 400
    _, visibles, error = _filas(user, ahora)
    if error:
        return error
    fecha_corte = ahora.date().isoformat()
    registros = tablero.filas_exportables(visibles, fecha_corte)
    contenido = (exportacion.a_csv(registros, tablero.COLUMNAS_EXPORTACION) if formato == "csv" else exportacion.a_json(plano(registros))).encode("utf-8")
    huella = exportacion.huella(contenido)
    audit.record_action("exportacion_tablero", "tablero", fecha_corte, None, {"formato": formato, "filas": len(registros), "sha256": huella})
    nombre = exportacion.nombre_archivo("tablero", ahora, formato)
    return Response(contenido, mimetype=FORMATOS[formato], headers={
        "Content-Disposition": f'attachment; filename="{nombre}"', "X-Content-SHA256": huella, "X-Row-Count": str(len(registros)),
        "Cache-Control": "no-store"})
