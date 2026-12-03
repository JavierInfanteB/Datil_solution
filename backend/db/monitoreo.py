"""Alertas de monitoreo en PostgreSQL (RF-08): crear sin repetir, listar y cambiar de estado con su evento.

De cada alerta solo cambian el estado y las marcas de tiempo; cada cambio queda como un evento de solo insercion.
"""
from datetime import datetime, timezone

from db import connection as c
from utils import ciclo_alerta

ALERTA_SQL = (
    "SELECT a.id, u.usuario AS cliente, a.regla, a.clave, a.prioridad, a.mensaje, a.valor, a.umbral, a.estado, a.creada_en,"
    " a.vence_sla_en, a.atendida_en, a.cerrada_en, m.version AS metodologia_version"
    " FROM alertas_monitoreo a JOIN usuarios u ON u.id = a.usuario_id JOIN metodologias m ON m.id = a.metodologia_id")

FILTRO_ESTADO = {"abiertas": " AND a.estado IN ('abierta','en_atencion')", "cerradas": " AND a.estado IN ('resuelta','descartada')", "todas": ""}


def crear(cliente, candidatas, metodologia_id, sla_horas, por):
    """Inserta las alertas que aun no estan abiertas y devuelve las nuevas; las ya abiertas se dejan como estan."""
    nuevas, ahora = [], datetime.now(timezone.utc)
    with c.transaction():
        for a in candidatas:
            fila = c.fetch_one(
                "INSERT INTO alertas_monitoreo (usuario_id, regla, clave, prioridad, mensaje, valor, umbral, metodologia_id, creada_en, vence_sla_en)"
                " VALUES ((SELECT id FROM usuarios WHERE usuario = %s), %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (usuario_id, regla, clave) WHERE estado IN ('abierta','en_atencion') DO NOTHING RETURNING id",
                (cliente, a["regla"], a["clave"], a["prioridad"], a["mensaje"], a["valor"], a["umbral"], metodologia_id, ahora,
                 ciclo_alerta.vence_sla(ahora, a["prioridad"], sla_horas)))
            if fila is not None:
                c.execute("INSERT INTO alertas_monitoreo_eventos (alerta_id, estado_anterior, estado_nuevo, por, creado_en) VALUES (%s, NULL, 'abierta', %s, %s)",
                          (fila["id"], por, ahora))
                nuevas.append(fila["id"])
    return [leer(i) for i in nuevas]


def listar(estado="abiertas", cliente=None, clientes=None):
    """Alertas del cliente indicado, o de los clientes dados, o de todos si no se indica ninguno de los dos."""
    sql, params = ALERTA_SQL + " WHERE TRUE" + FILTRO_ESTADO[estado], []
    if cliente is not None:
        sql, params = sql + " AND u.usuario = %s", [cliente]
    elif clientes is not None:
        sql, params = sql + " AND u.usuario = ANY(%s)", [list(clientes)]
    return c.fetch_all(sql + " ORDER BY a.creada_en DESC, a.id DESC", params)


def leer(alerta_id):
    alerta = c.fetch_one(ALERTA_SQL + " WHERE a.id = %s", (alerta_id,))
    if alerta is None:
        return None
    alerta["eventos"] = c.fetch_all(
        "SELECT e.estado_anterior, e.estado_nuevo, e.nota, u.usuario AS por, e.creado_en FROM alertas_monitoreo_eventos e"
        " LEFT JOIN usuarios u ON u.id = e.por WHERE e.alerta_id = %s ORDER BY e.id", (alerta_id,))
    return alerta


def cambiar_estado(alerta_id, nuevo, nota, por):
    """Valida la transicion con la alerta bloqueada, la aplica y deja el evento. ValueError si no se puede; None si no existe."""
    ahora = datetime.now(timezone.utc)
    with c.transaction():
        actual = c.fetch_one("SELECT estado FROM alertas_monitoreo WHERE id = %s FOR UPDATE", (alerta_id,))
        if actual is None:
            return None
        ciclo_alerta.validar_transicion(actual["estado"], nuevo, nota)
        cierra = nuevo in ciclo_alerta.CIERRES
        c.execute("UPDATE alertas_monitoreo SET estado = %s, atendida_en = COALESCE(atendida_en, %s), cerrada_en = %s WHERE id = %s",
                  (nuevo, ahora, ahora if cierra else None, alerta_id))
        c.execute("INSERT INTO alertas_monitoreo_eventos (alerta_id, estado_anterior, estado_nuevo, nota, por, creado_en) VALUES (%s, %s, %s, %s, %s, %s)",
                  (alerta_id, actual["estado"], nuevo, (nota or "").strip() or None, por, ahora))
    return leer(alerta_id)
