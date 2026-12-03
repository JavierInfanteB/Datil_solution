"""Cargas de datos por archivo CSV o JSON (RF-02): precios, movimientos de efectivo y posiciones del custodio.

La lectura y la validacion viven en utils/ingesta (sin I/O); lo que solo la base puede comprobar y la escritura, en
db/cargas. Cada carga se valida entera y se aplica todo o nada; volver a subir el mismo contenido no cambia nada
(se responde la carga original) y una carga rechazada queda registrada con sus errores para corregirla y reenviarla.
Solo el administrador carga datos.
"""
import os
from datetime import datetime, timezone

import psycopg
from flask import Blueprint, g, jsonify, request

from db import cargas as repo
from db import connection as c
from db import eventos
from utils import audit, ingesta
from utils.decorators import require_auth, require_role
from utils.serializacion import plano

ingestion_bp = Blueprint("ingestion", __name__, url_prefix="/api/ingestion")

MAX_BYTES = 2 * 1024 * 1024


class _DatosCambiaron(Exception):
    """Entre comprobar y escribir alguien mas cargo los mismos datos: se deshace y se pide reintentar."""


def _formato(archivo):
    pedido = request.form.get("format") or os.path.splitext(archivo.filename or "")[1].lstrip(".").lower()
    return pedido if pedido in ingesta.FORMATOS else None


def _rechazada(tipo, formato, nombre, hash_contenido, total, errores, enviado_por):
    guardados, errores_total = ingesta.recortar_errores(errores)
    carga_id = repo.registrar(tipo, formato, nombre, hash_contenido, "rechazada", total, 0, 0, guardados, errores_total, enviado_por)
    audit.record_action("carga_rechazada", "cargas", carga_id, None, {"tipo": tipo, "archivo": nombre, "errores": errores_total})
    return carga_id


def _procesada(tipo, formato, nombre, hash_contenido, lectura, validas, nuevas, enviado_por):
    with c.transaction():
        carga_id = repo.registrar(tipo, formato, nombre, hash_contenido, "procesada", lectura["total"], len(nuevas),
                                  len(validas) - len(nuevas), [], 0, enviado_por)
        if repo.APLICAR[tipo](nuevas, carga_id, enviado_por) != len(nuevas):
            raise _DatosCambiaron()
    audit.record_action("carga_datos", "cargas", carga_id, None,
                        {"tipo": tipo, "archivo": nombre, "aceptadas": len(nuevas), "duplicadas": len(validas) - len(nuevas)})
    return carga_id


@ingestion_bp.route("/uploads", methods=["POST"])
@require_auth
@require_role("admin")
def upload():
    tipo, archivo = request.form.get("type"), request.files.get("file")
    if tipo not in ingesta.TIPOS:
        return jsonify({"error": f"El tipo de carga debe ser uno de: {', '.join(ingesta.TIPOS)}"}), 400
    if archivo is None:
        return jsonify({"error": "Falta el archivo (campo file)"}), 400
    formato = _formato(archivo)
    if formato is None:
        return jsonify({"error": "El archivo debe ser .csv o .json"}), 400
    contenido = archivo.read(MAX_BYTES + 1)
    if len(contenido) > MAX_BYTES:
        return jsonify({"error": f"El archivo excede {MAX_BYTES // (1024 * 1024)} MB"}), 413

    nombre, hash_contenido, enviado_por = (archivo.filename or "")[:200], ingesta.hash_contenido(contenido), g.current_user["id"]
    previa = repo.carga_procesada(tipo, hash_contenido)
    if previa:
        return jsonify({**plano(previa), "repetida": True}), 200

    lectura = ingesta.leer(contenido, formato)
    validas, errores = ingesta.validar(tipo, lectura["filas"], datetime.now(timezone.utc))
    errores = lectura["errores"] + errores
    nuevas = []
    if not errores:
        errores, nuevas = repo.PREPARAR[tipo](validas)
    if errores:
        carga_id = _rechazada(tipo, formato, nombre, hash_contenido, lectura["total"], errores, enviado_por)
        return jsonify(plano(repo.leer_carga(carga_id))), 422
    try:
        carga_id = _procesada(tipo, formato, nombre, hash_contenido, lectura, validas, nuevas, enviado_por)
    except psycopg.errors.UniqueViolation:    # el mismo archivo llego dos veces a la vez: gana el primero
        return jsonify({**plano(repo.carga_procesada(tipo, hash_contenido)), "repetida": True}), 200
    except _DatosCambiaron:
        return jsonify({"error": "Los datos cambiaron mientras se cargaban; vuelve a enviar el archivo"}), 409
    return jsonify(plano(repo.leer_carga(carga_id))), 201


@ingestion_bp.route("/uploads", methods=["GET"])
@require_auth
@require_role("admin")
def list_uploads():
    return jsonify({"uploads": plano(repo.listar_cargas())})


@ingestion_bp.route("/events", methods=["GET"])
@require_auth
@require_role("admin")
def list_events():
    return jsonify({"events": plano(eventos.recientes())})


@ingestion_bp.route("/uploads/<int:upload_id>", methods=["GET"])
@require_auth
@require_role("admin")
def get_upload(upload_id):
    carga = repo.leer_carga(upload_id)
    if carga is None:
        return jsonify({"error": "Carga no encontrada"}), 404
    return jsonify(plano(carga))
