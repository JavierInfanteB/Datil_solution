"""Perfiles de riesgo y excepciones de idoneidad en PostgreSQL (RF-06, RF-07). Los dos son de solo insercion."""
from psycopg.types.json import Jsonb

from db import connection as c

PERFIL_SQL = (
    "SELECT p.id, p.categoria, p.categoria_por_puntaje, p.puntaje, p.topes_aplicados, p.horizonte_anios, p.necesidad_liquidez,"
    " p.conocimiento, p.preferencia_esg, p.clases_restringidas, p.fuente, p.consentimiento_en, p.creado_en, p.vigente_hasta,"
    " m.clave AS metodologia_clave, m.version AS metodologia_version"
    " FROM perfiles_riesgo p JOIN metodologias m ON m.id = p.metodologia_id JOIN usuarios u ON u.id = p.usuario_id"
    " WHERE u.usuario = %s ORDER BY p.creado_en DESC, p.id DESC")


def perfil_actual(usuario):
    """El perfil mas reciente del cliente (puede estar vencido) o None."""
    return c.fetch_one(PERFIL_SQL + " LIMIT 1", (usuario,))


def historial_perfiles(usuario):
    return c.fetch_all(PERFIL_SQL, (usuario,))


def guardar_perfil(usuario, cuestionario, resultado, esg, clases_restringidas, fuente, consentimiento_en, vigente_hasta,
                   metodologia_id, creado_por):
    return c.fetch_one(
        "INSERT INTO perfiles_riesgo (usuario_id, categoria, categoria_por_puntaje, puntaje, topes_aplicados, respuestas,"
        " horizonte_anios, necesidad_liquidez, conocimiento, preferencia_esg, clases_restringidas, fuente, consentimiento_en,"
        " metodologia_id, vigente_hasta, creado_por) VALUES ((SELECT id FROM usuarios WHERE usuario = %s), %s, %s, %s, %s, %s,"
        " %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (usuario, resultado["categoria"], resultado["categoria_por_puntaje"], resultado["puntaje"], resultado["topes"],
         Jsonb(cuestionario), cuestionario["horizonte_anios"], cuestionario["necesidad_liquidez"], cuestionario["conocimiento"],
         esg, clases_restringidas, fuente, consentimiento_en, metodologia_id, vigente_hasta, creado_por))["id"]


def nivel_accion(simbolo):
    """'bajo' | 'medio' | 'alto' segun el riesgo calculado de la accion; None si aun no se calcula o no existe."""
    fila = c.fetch_one("SELECT riesgo_nivel FROM acciones_catalogo WHERE simbolo = %s", (simbolo,))
    return fila["riesgo_nivel"] if fila else None


def guardar_excepcion(usuario, simbolo, tipo, monto_mxn, hallazgos, justificacion, autorizado_por, evaluacion, metodologia_id):
    return c.fetch_one(
        "INSERT INTO excepciones_idoneidad (usuario_id, simbolo, tipo, monto_mxn, hallazgos, justificacion, cliente_acepto,"
        " autorizado_por, evaluacion, metodologia_id) VALUES ((SELECT id FROM usuarios WHERE usuario = %s), %s, %s, %s, %s, %s, TRUE,"
        " %s, %s, %s) RETURNING id",
        (usuario, simbolo, tipo, monto_mxn, hallazgos, justificacion, autorizado_por, Jsonb(evaluacion), metodologia_id))["id"]
