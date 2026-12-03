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
