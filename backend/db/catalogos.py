"""Metodologias versionadas y calendario de dias inhabiles en PostgreSQL (RF-12).

Una metodologia no se edita: se abre una version nueva y la anterior se cierra el mismo dia, con su responsable. El calendario
solo agrega dias (la cuenta de la aplicacion no borra).
"""
from datetime import date

from psycopg.types.json import Jsonb

from db import connection as c

METODOLOGIA_SQL = (
    "SELECT m.id, m.clave, m.version, m.descripcion, m.parametros, m.vigente_desde, m.vigente_hasta, m.creada_en,"
    " cr.usuario AS creada_por, ap.usuario AS aprobada_por FROM metodologias m"
    " LEFT JOIN usuarios cr ON cr.id = m.creada_por LEFT JOIN usuarios ap ON ap.id = m.aprobada_por")


def vigentes():
    return c.fetch_all(METODOLOGIA_SQL + " WHERE m.vigente_hasta IS NULL ORDER BY m.clave")


def historial(clave):
    return c.fetch_all(METODOLOGIA_SQL + " WHERE m.clave = %s ORDER BY m.vigente_desde DESC, m.id DESC", (clave,))


def vigente(clave):
    return c.fetch_one(METODOLOGIA_SQL + " WHERE m.clave = %s AND m.vigente_hasta IS NULL", (clave,))


def abrir_version(clave, version, descripcion, parametros, responsable_id, hoy=None):
    """Cierra la version vigente y deja la nueva como vigente, todo o nada. Devuelve la nueva."""
    hoy = hoy or date.today()
    with c.transaction():
        c.execute("UPDATE metodologias SET vigente_hasta = %s WHERE clave = %s AND vigente_hasta IS NULL", (hoy, clave))
        nueva_id = c.fetch_one(
            "INSERT INTO metodologias (clave, version, descripcion, parametros, vigente_desde, creada_por, aprobada_por)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id", (clave, version, descripcion, Jsonb(parametros), hoy, responsable_id, responsable_id))["id"]
    return c.fetch_one(METODOLOGIA_SQL + " WHERE m.id = %s", (nueva_id,))


def dias_inhabiles(anio):
    return c.fetch_all("SELECT fecha, descripcion FROM dias_inhabiles WHERE EXTRACT(YEAR FROM fecha) = %s ORDER BY fecha", (anio,))


def agregar_dia_inhabil(fecha, descripcion):
    """True si se agrego; False si ese dia ya estaba."""
    return c.execute("INSERT INTO dias_inhabiles (fecha, descripcion) VALUES (%s, %s) ON CONFLICT DO NOTHING", (fecha, descripcion)) == 1
