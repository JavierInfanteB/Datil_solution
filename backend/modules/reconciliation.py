"""Conciliacion (RF-03): libro de transacciones vs posiciones guardadas, posiciones vs custodio y efectivo vs movimientos.

La comparacion vive en utils/conciliacion (sin I/O); aqui se leen las tres fuentes, se corre y se guarda la corrida con
sus excepciones como evidencia. El estado del custodio es la carga "posiciones" mas reciente y solo se juzga a los
clientes que ese estado reporta. Solo el administrador concilia.
"""
from flask import Blueprint, g, jsonify

from db import conciliacion as repo
from utils import audit, conciliacion
from utils.decorators import require_auth, require_role
from utils.serializacion import plano

reconciliation_bp = Blueprint("reconciliation", __name__, url_prefix="/api/reconciliation")


def _comparar():
    """(fecha_corte_custodio, resumen total, excepciones con su origen) de las tres comparaciones."""
    libro = conciliacion.comparar_libro(conciliacion.posiciones_esperadas(repo.transacciones_acciones()), repo.posiciones_guardadas())
    fecha_corte, externas = repo.estado_custodio()
    clientes_del_estado = {usuario for usuario, _, _ in externas}
    propias = {k: v for k, v in repo.posiciones_propias().items() if k[0] in clientes_del_estado}
    custodio = conciliacion.comparar_custodio(propias, externas)
    efectivo = conciliacion.comparar_efectivo(repo.efectivo())

    resultados = (("libro", libro), ("custodio", custodio), ("efectivo", efectivo))
    resumen = {campo: sum(r[campo] for _, r in resultados) for campo in ("revisadas", "coinciden", "criticas")}
    excepciones = [{**e, "origen": origen} for origen, r in resultados for e in r["excepciones"]]
    return fecha_corte, resumen, excepciones


@reconciliation_bp.route("/runs", methods=["POST"])
@require_auth
@require_role("admin")
def run():
    fecha_corte, resumen, excepciones = _comparar()
    corrida_id = repo.guardar(g.current_user["id"], fecha_corte, resumen, excepciones)
    audit.record_action("conciliacion", "conciliaciones", corrida_id, None,
                        {"revisadas": resumen["revisadas"], "criticas": resumen["criticas"],
                         "fecha_corte_custodio": fecha_corte.isoformat() if fecha_corte else None})
    return jsonify(plano(repo.leer(corrida_id))), 201


@reconciliation_bp.route("/runs", methods=["GET"])
@require_auth
@require_role("admin")
def list_runs():
    return jsonify({"runs": plano(repo.listar())})


@reconciliation_bp.route("/runs/<int:run_id>", methods=["GET"])
@require_auth
@require_role("admin")
def get_run(run_id):
    corrida = repo.leer(run_id)
    if corrida is None:
        return jsonify({"error": "Conciliación no encontrada"}), 404
    return jsonify(plano(corrida))
