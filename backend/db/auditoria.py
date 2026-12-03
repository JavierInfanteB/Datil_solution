"""Consulta de la bitacora (RF-11): cambios y acciones (auditoria_general) y accesos (intentos_login), con filtros.

Los dos origenes salen con las mismas columnas para poder verlos y exportarlos igual. Solo lectura: la bitacora es de solo
insercion (trigger y permisos) y aqui nunca se escribe en ella.
"""
from datetime import timedelta

from db import connection as c

COLUMNAS = ["id", "fecha_hora", "usuario", "cliente", "accion", "objeto_tipo", "objeto_id", "resultado", "motivo", "ip", "antes", "despues"]
ORIGENES = ("changes", "access")

CAMBIOS_SQL = (
    "SELECT a.id, a.fecha_hora, u.usuario, cl.usuario AS cliente, a.accion, a.objeto_tipo, a.objeto_id, a.resultado, a.motivo, a.ip, a.antes, a.despues"
    " FROM auditoria_general a LEFT JOIN usuarios u ON u.id = a.usuario_id LEFT JOIN usuarios cl ON cl.id = a.cliente_id")
ACCESOS_SQL = (
    "SELECT i.id, i.fecha_hora, COALESCE(u.usuario, i.usuario_escrito) AS usuario, NULL::varchar AS cliente,"
    " CASE WHEN i.exitoso THEN 'login_exitoso' ELSE 'login_fallido' END AS accion, 'sesion'::varchar AS objeto_tipo, NULL::varchar AS objeto_id,"
    " CASE WHEN i.exitoso THEN 'exito' ELSE 'error' END AS resultado, i.motivo_fallo AS motivo, i.ip, NULL::jsonb AS antes, NULL::jsonb AS despues"
    " FROM intentos_login i LEFT JOIN usuarios u ON u.id = i.usuario_id")


def _filtros_cambios(f):
    donde, params = [], []
    if f.get("desde"):
        donde.append("a.fecha_hora >= %s"), params.append(f["desde"])
    if f.get("hasta"):
        donde.append("a.fecha_hora < %s"), params.append(f["hasta"] + timedelta(days=1))
    for campo, columna in (("accion", "a.accion"), ("usuario", "u.usuario"), ("cliente", "cl.usuario"), ("resultado", "a.resultado")):
        if f.get(campo):
            donde.append(f"{columna} = %s"), params.append(f[campo])
    return donde, params


def _filtros_accesos(f):
    donde, params = [], []
    if f.get("desde"):
        donde.append("i.fecha_hora >= %s"), params.append(f["desde"])
    if f.get("hasta"):
        donde.append("i.fecha_hora < %s"), params.append(f["hasta"] + timedelta(days=1))
    if f.get("usuario"):
        donde.append("COALESCE(u.usuario, i.usuario_escrito) = %s"), params.append(f["usuario"])
    if f.get("accion"):
        donde.append("(CASE WHEN i.exitoso THEN 'login_exitoso' ELSE 'login_fallido' END) = %s"), params.append(f["accion"])
    if f.get("resultado"):
        donde.append("(CASE WHEN i.exitoso THEN 'exito' ELSE 'error' END) = %s"), params.append(f["resultado"])
    if f.get("cliente"):
        donde.append("FALSE")        # un intento de acceso no es sobre la cartera de un cliente
    return donde, params


def consultar(origen, filtros, limite, offset=0, ascendente=False):
    """(filas, total) del origen con los filtros; `total` es el de todas las que cumplen, no solo la pagina."""
    base, armar, alias = (CAMBIOS_SQL, _filtros_cambios, "a") if origen == "changes" else (ACCESOS_SQL, _filtros_accesos, "i")
    donde, params = armar(filtros)
    where = (" WHERE " + " AND ".join(donde)) if donde else ""
    tabla = "auditoria_general a" if origen == "changes" else "intentos_login i"
    total = c.fetch_one(
        f"SELECT COUNT(*) AS n FROM {tabla} LEFT JOIN usuarios u ON u.id = {alias}.usuario_id"
        + (" LEFT JOIN usuarios cl ON cl.id = a.cliente_id" if origen == "changes" else "") + where, params)["n"]
    filas = c.fetch_all(f"{base}{where} ORDER BY {alias}.id {'ASC' if ascendente else 'DESC'} LIMIT %s OFFSET %s", params + [limite, offset])
    return filas, total
