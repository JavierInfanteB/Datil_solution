"""Salud de una integracion externa a partir de sus llamadas recientes (criterio 8). Sin I/O."""

FUENTES = ("banxico", "yahoo")


def tasa_fallas(resumen):
    """Porcentaje de llamadas fallidas; None si no hubo llamadas."""
    return round(resumen["fallidas"] / resumen["llamadas"] * 100, 2) if resumen["llamadas"] else None


def clasificar(resumen, parametros):
    """sin_datos (no se uso), operativa, degradada o caida, segun los umbrales de la metodologia `limites`."""
    tasa = tasa_fallas(resumen)
    if tasa is None:
        return "sin_datos"
    if tasa >= parametros["tasa_fallas_caida_pct"]:
        return "caida"
    return "degradada" if tasa >= parametros["tasa_fallas_degradada_pct"] else "operativa"


def estado_fuentes(resumenes, parametros):
    """Una fila por fuente conocida (aunque no tenga llamadas) con su tasa de fallas y su estado."""
    por_fuente = {r["fuente"]: r for r in resumenes}
    filas = []
    for fuente in sorted(set(FUENTES) | set(por_fuente)):
        r = por_fuente.get(fuente) or {"fuente": fuente, "llamadas": 0, "fallidas": 0, "con_reintento": 0,
                                       "latencia_prom_ms": None, "ultima_exitosa": None}
        filas.append({**r, "tasa_fallas_pct": tasa_fallas(r), "estado": clasificar(r, parametros)})
    return filas
