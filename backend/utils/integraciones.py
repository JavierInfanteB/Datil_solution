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


# ----------------------------------------------------------------------------- incidentes
# Un incidente de una fuente es una serie de eventos de solo insercion: apertura, escalada (de degradada a caida) y cierre.
# El incidente esta abierto mientras su ultimo evento no sea un cierre.
NOMBRE_FUENTE = {"banxico": "Banxico (tasas)", "yahoo": "Yahoo Finance (precios)"}
_ORDEN = {"degradada": 1, "caida": 2}
_TEXTO_GRAVEDAD = {"degradada": "degradada", "caida": "caída"}


def abierto(ultimo_evento):
    """True si el ultimo evento de incidente de la fuente deja el incidente abierto."""
    return ultimo_evento is not None and ultimo_evento["tipo"] != "cierre"


def decidir_incidente(estado, ultimo_evento):
    """(tipo, gravedad) del evento que toca registrar segun el estado actual de la fuente, o None si no toca nada.

    `ultimo_evento` es el ultimo evento de incidente de la fuente (None si nunca tuvo). Sin llamadas en la ventana (sin_datos)
    no se cierra nada: que no haya llamadas no prueba que la fuente se haya arreglado."""
    if estado in _ORDEN:
        if not abierto(ultimo_evento):
            return ("apertura", estado)
        if _ORDEN[estado] > _ORDEN[ultimo_evento["gravedad"]]:
            return ("escalada", estado)
        return None
    if estado == "operativa" and abierto(ultimo_evento):
        return ("cierre", None)
    return None


def mensaje_incidente(tipo, gravedad, resumen):
    """Texto del aviso al administrador."""
    fuente = NOMBRE_FUENTE.get(resumen["fuente"], resumen["fuente"])
    cifras = f"{resumen['tasa_fallas_pct']}% de fallas ({resumen['fallidas']} de {resumen['llamadas']} llamadas en la ventana)"
    if tipo == "cierre":
        return f"{fuente} volvió a operar con normalidad: {cifras}."
    if tipo == "escalada":
        return f"{fuente} empeoró y está {_TEXTO_GRAVEDAD[gravedad]}: {cifras}."
    return f"{fuente} está {_TEXTO_GRAVEDAD[gravedad]}: {cifras}."
