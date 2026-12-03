"""Registro y consulta de las llamadas a integraciones externas (criterio 8). Solo insercion y lectura."""
from db import connection as c


def registrar(evento):
    c.execute(
        "INSERT INTO integraciones_eventos (fuente, operacion, exito, intentos, latencia_ms, error) VALUES (%s, %s, %s, %s, %s, %s)",
        (evento["fuente"], evento["operacion"], evento["exito"], evento["intentos"], evento["latencia_ms"], evento["error"]))


def resumen(horas):
    """Por fuente, en las ultimas `horas`: llamadas, fallidas, con reintento, latencia promedio y ultima llamada exitosa."""
    return c.fetch_all(
        "SELECT fuente, COUNT(*) AS llamadas, COUNT(*) FILTER (WHERE NOT exito) AS fallidas,"
        " COUNT(*) FILTER (WHERE intentos > 1) AS con_reintento, ROUND(AVG(latencia_ms))::int AS latencia_prom_ms,"
        " MAX(creado_en) FILTER (WHERE exito) AS ultima_exitosa"
        " FROM integraciones_eventos WHERE creado_en >= now() - make_interval(hours => %s) GROUP BY fuente", (horas,))


def ultimas_fallas(horas, limite=20):
    return c.fetch_all(
        "SELECT fuente, operacion, intentos, latencia_ms, error, creado_en FROM integraciones_eventos"
        " WHERE NOT exito AND creado_en >= now() - make_interval(hours => %s) ORDER BY creado_en DESC, id DESC LIMIT %s", (horas, limite))


# ----------------------------------------------------------------------------- incidentes (solo insercion)
def ultimo_incidente(fuente):
    """Ultimo evento de incidente de la fuente (None si nunca tuvo): con el se sabe si hay un incidente abierto."""
    return c.fetch_one("SELECT id, tipo, gravedad, creado_en FROM integraciones_incidentes WHERE fuente = %s ORDER BY creado_en DESC, id DESC LIMIT 1", (fuente,))


def registrar_incidente(fuente, tipo, gravedad, resumen, notificados=0):
    return c.fetch_one(
        "INSERT INTO integraciones_incidentes (fuente, tipo, gravedad, llamadas, fallidas, tasa_fallas_pct, notificados)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (fuente, tipo, gravedad, resumen["llamadas"], resumen["fallidas"], resumen["tasa_fallas_pct"], notificados))["id"]


def incidentes(limite=30):
    """Eventos de incidente mas recientes primero."""
    return c.fetch_all(
        "SELECT id, fuente, tipo, gravedad, llamadas, fallidas, tasa_fallas_pct, notificados, creado_en FROM integraciones_incidentes"
        " ORDER BY creado_en DESC, id DESC LIMIT %s", (limite,))


def incidentes_abiertos():
    """Un renglon por fuente con incidente abierto: la apertura mas reciente y su gravedad actual."""
    return c.fetch_all(
        "SELECT u.fuente, u.gravedad, u.tasa_fallas_pct, u.creado_en AS actualizado_en,"
        " (SELECT MAX(a.creado_en) FROM integraciones_incidentes a WHERE a.fuente = u.fuente AND a.tipo = 'apertura' AND a.id <= u.id) AS desde"
        " FROM (SELECT DISTINCT ON (fuente) * FROM integraciones_incidentes ORDER BY fuente, creado_en DESC, id DESC) u"
        " WHERE u.tipo <> 'cierre' ORDER BY u.fuente")


def administradores():
    """Usuarios administradores activos (a quienes se avisa)."""
    return [f["usuario"] for f in c.fetch_all("SELECT usuario FROM usuarios WHERE rol = 'admin' AND estado = 'activo' ORDER BY usuario")]
