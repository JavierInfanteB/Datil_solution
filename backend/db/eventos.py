"""Consulta de eventos corporativos (RF-02). La escritura es la de las cargas (db/cargas); aqui solo se lee."""
from db import connection as c

COLUMNAS = "id, simbolo, tipo, evento, fecha_ex, monto, moneda, factor, nota, creado_en"


def proximos(simbolos, desde, hasta):
    """Eventos de esos instrumentos con fecha ex entre `desde` y `hasta` (incluidas), del mas cercano al mas lejano."""
    return c.fetch_all(f"SELECT {COLUMNAS} FROM eventos_corporativos WHERE simbolo = ANY(%s) AND fecha_ex BETWEEN %s AND %s ORDER BY fecha_ex, simbolo",
                       (list(simbolos), desde, hasta))


def recientes(limite=100):
    return c.fetch_all(f"SELECT {COLUMNAS} FROM eventos_corporativos ORDER BY fecha_ex DESC, id DESC LIMIT %s", (limite,))
