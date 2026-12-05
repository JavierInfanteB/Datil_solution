"""Lecturas y evidencia de la conciliacion (RF-03). La comparacion vive en utils/conciliacion (sin I/O).

Las conciliaciones y sus excepciones son de solo insercion: cada corrida queda guardada tal como se encontro.
"""
from db import connection as c
from utils import conciliacion


def transacciones_acciones():
    return c.fetch_all(
        "SELECT t.id, u.usuario, t.simbolo_accion AS simbolo, t.lado, t.cantidad FROM transacciones t JOIN usuarios u ON u.id = t.usuario_id"
        " WHERE t.tipo_activo = 'accion'")


def posiciones_guardadas():
    """{(usuario, simbolo): cantidad} de acciones: la misma accion en varios portafolios del cliente se suma, igual que sus
    transacciones al reconstruirla."""
    return {(f["usuario"], f["simbolo"]): f["cantidad"] for f in c.fetch_all(
        "SELECT u.usuario, p.simbolo, SUM(p.cantidad) AS cantidad FROM posiciones_accion p JOIN usuarios u ON u.id = p.usuario_id"
        " GROUP BY u.usuario, p.simbolo")}


def posiciones_propias():
    """{(usuario, simbolo, clase): cantidad}: acciones y bonos vigentes (los lotes de un instrumento se suman)."""
    return {(f["usuario"], f["simbolo"], f["clase"]): f["cantidad"] for f in c.fetch_all(
        "SELECT u.usuario, v.simbolo, v.tipo AS clase, SUM(v.cantidad) AS cantidad FROM v_cartera_usuario v"
        " JOIN usuarios u ON u.id = v.usuario_id GROUP BY u.usuario, v.simbolo, v.tipo")}


def estado_custodio():
    """(fecha_corte, {(usuario, simbolo, clase): cantidad}) del estado mas reciente; (None, {}) si no hay.

    Si una posicion se corrigio con una carga posterior para el mismo corte, manda la carga mas reciente."""
    corte = c.fetch_one("SELECT MAX(fecha_corte) AS fecha FROM posiciones_externas")["fecha"]
    if corte is None:
        return None, {}
    filas = c.fetch_all(
        "SELECT DISTINCT ON (p.usuario_id, p.simbolo, p.tipo) u.usuario, p.simbolo, p.tipo AS clase, p.cantidad"
        " FROM posiciones_externas p JOIN usuarios u ON u.id = p.usuario_id WHERE p.fecha_corte = %s"
        " ORDER BY p.usuario_id, p.simbolo, p.tipo, p.carga_id DESC", (corte,))
    return corte, {(f["usuario"], f["simbolo"], f["clase"]): f["cantidad"] for f in filas}


def efectivo():
    return c.fetch_all("SELECT usuario, efectivo_mxn, suma_movimientos, diferencia FROM v_conciliacion_efectivo")


def guardar(ejecutada_por, fecha_corte_custodio, resumen, excepciones):
    """Guarda la corrida con sus excepciones (cada una con su `origen`) y devuelve su id."""
    with c.transaction():
        corrida_id = c.fetch_one(
            "INSERT INTO conciliaciones (ejecutada_por, fecha_corte_custodio, revisadas, coinciden, criticas)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (ejecutada_por, fecha_corte_custodio, resumen["revisadas"], resumen["coinciden"], resumen["criticas"]))["id"]
        for e in excepciones:
            c.execute(
                "INSERT INTO conciliacion_excepciones (conciliacion_id, origen, usuario_id, simbolo, clase, tipo, severidad, esperado,"
                " encontrado, mensaje) VALUES (%s, %s, (SELECT id FROM usuarios WHERE usuario = %s), %s, %s, %s, %s, %s, %s, %s)",
                (corrida_id, e["origen"], e["usuario"], e["simbolo"], e["clase"], e["tipo"], e["severidad"], e["esperado"],
                 e["encontrado"], e["mensaje"]))
    return corrida_id


CORRIDA_SQL = (
    "SELECT k.id, k.ejecutada_en, u.usuario AS ejecutada_por, k.fecha_corte_custodio, k.revisadas, k.coinciden, k.criticas"
    " FROM conciliaciones k LEFT JOIN usuarios u ON u.id = k.ejecutada_por")


def listar(limite=100):
    return c.fetch_all(CORRIDA_SQL + " ORDER BY k.ejecutada_en DESC, k.id DESC LIMIT %s", (limite,))


def leer(corrida_id):
    corrida = c.fetch_one(CORRIDA_SQL + " WHERE k.id = %s", (corrida_id,))
    if corrida is None:
        return None
    corrida["excepciones"] = c.fetch_all(
        "SELECT e.origen, u.usuario, e.simbolo, e.clase, e.tipo, e.severidad, e.esperado, e.encontrado, e.mensaje"
        " FROM conciliacion_excepciones e JOIN usuarios u ON u.id = e.usuario_id WHERE e.conciliacion_id = %s ORDER BY e.id",
        (corrida_id,))
    return corrida


def estado_cliente(usuario):
    """Estado de publicacion de los datos del cliente segun la conciliacion mas reciente (ver utils/conciliacion)."""
    corrida = c.fetch_one(CORRIDA_SQL + " ORDER BY k.ejecutada_en DESC, k.id DESC LIMIT 1")
    if corrida is None:
        return conciliacion.estado_publicacion(None, 0)
    criticas = c.fetch_one(
        "SELECT COUNT(*) AS n FROM conciliacion_excepciones e JOIN usuarios u ON u.id = e.usuario_id"
        " WHERE e.conciliacion_id = %s AND u.usuario = %s AND e.severidad = 'critica'", (corrida["id"], usuario))["n"]
    return conciliacion.estado_publicacion(corrida["ejecutada_en"], criticas)


def estados_clientes(usuarios):
    """{usuario: estado de publicacion} de varios clientes con la conciliacion mas reciente (una sola consulta de criticas)."""
    corrida = c.fetch_one(CORRIDA_SQL + " ORDER BY k.ejecutada_en DESC, k.id DESC LIMIT 1")
    if corrida is None:
        return {u: conciliacion.estado_publicacion(None, 0) for u in usuarios}
    criticas = {f["usuario"]: f["n"] for f in c.fetch_all(
        "SELECT u.usuario, COUNT(*) AS n FROM conciliacion_excepciones e JOIN usuarios u ON u.id = e.usuario_id"
        " WHERE e.conciliacion_id = %s AND e.severidad = 'critica' GROUP BY u.usuario", (corrida["id"],))}
    return {u: conciliacion.estado_publicacion(corrida["ejecutada_en"], criticas.get(u, 0)) for u in usuarios}
