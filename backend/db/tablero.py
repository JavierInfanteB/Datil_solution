"""Lecturas por lote para el tablero (RF-08): una consulta por tema para todos los clientes, no una por cliente."""
from db import connection as c


def ultimos_cortes(usuarios):
    """{usuario: {fecha_corte, patrimonio_mxn, calidad}} del corte mas reciente de cada cliente que tenga uno."""
    filas = c.fetch_all(
        "SELECT DISTINCT ON (k.usuario_id) u.usuario, k.fecha_corte, k.patrimonio_mxn, k.calidad FROM cortes_valoracion k"
        " JOIN usuarios u ON u.id = k.usuario_id WHERE u.usuario = ANY(%s) ORDER BY k.usuario_id, k.fecha_corte DESC, k.id DESC",
        (list(usuarios),))
    return {f["usuario"]: f for f in filas}


def perfiles_actuales(usuarios):
    """{usuario: {categoria, vigente_hasta}} del perfil mas reciente de cada cliente que tenga uno (puede estar vencido)."""
    filas = c.fetch_all(
        "SELECT DISTINCT ON (p.usuario_id) u.usuario, p.categoria, p.vigente_hasta FROM perfiles_riesgo p"
        " JOIN usuarios u ON u.id = p.usuario_id WHERE u.usuario = ANY(%s) ORDER BY p.usuario_id, p.creado_en DESC, p.id DESC",
        (list(usuarios),))
    return {f["usuario"]: f for f in filas}


def ultima_carga():
    return c.fetch_one("SELECT k.creado_en, k.tipo, k.estado, k.filas_aceptadas, k.errores_total FROM cargas k ORDER BY k.creado_en DESC, k.id DESC LIMIT 1")


def ultima_conciliacion():
    return c.fetch_one("SELECT id, ejecutada_en, fecha_corte_custodio, revisadas, coinciden, criticas FROM conciliaciones ORDER BY ejecutada_en DESC, id DESC LIMIT 1")


def metodologias_vigentes():
    return c.fetch_all("SELECT clave, version, vigente_desde FROM metodologias WHERE vigente_hasta IS NULL ORDER BY clave")
