"""Reglas de monitoreo de una cartera (RF-08): concentracion, divisa, desviacion del perfil, caida maxima y vencimientos. Sin I/O.

`evaluar` recibe la cartera valuada (la vista de modules/portfolio), el perfil vigente, los parametros de las metodologias
`limites` e `idoneidad` y la serie de patrimonio, y devuelve las alertas que hoy corresponden. Cada alerta lleva una `clave`
para no repetir la misma condicion mientras siga abierta. Los umbrales no viven aqui: salen de la metodologia vigente.

Limite conocido: el limite por sector (sector_pct) no se evalua porque Datil no guarda el sector de las acciones.
"""
from datetime import date

from utils import perfil_riesgo

PRIORIDADES = ("critica", "alta", "media", "baja")


def _alerta(regla, clave, prioridad, mensaje, valor, umbral):
    return {"regla": regla, "clave": str(clave), "prioridad": prioridad, "mensaje": mensaje, "valor": valor, "umbral": umbral}


def _pct(parte, total):
    return round(parte / total * 100, 2)


def _prioridad_por_exceso(valor, umbral, factor):
    """'critica' si el valor llega a `factor` veces el limite, si no 'alta'."""
    return "critica" if valor >= umbral * factor else "alta"


def _posiciones(vista, tipo):
    return [h for h in vista["holdings"] if h["type"] == tipo and h.get("value") is not None]


def _concentracion(vista, total, limites):
    umbral = limites["emisor_pct"]
    alertas = []
    for h in _posiciones(vista, "accion"):
        pct = _pct(h["value"], total)
        if pct > umbral:
            alertas.append(_alerta("CONCENTRACION_EMISOR", h["symbol"], _prioridad_por_exceso(pct, umbral, 2),
                                   f"{h['symbol']} es el {pct}% del patrimonio y el límite por emisor es {umbral}%", pct, umbral))
    return alertas


def _divisa(vista, total, limites):
    umbral = limites["divisa_extranjera_pct"]
    pct = _pct(sum(h["value"] for h in _posiciones(vista, "accion") if h.get("currency", "MXN") != "MXN"), total)
    if pct <= umbral:
        return []
    prioridad = "alta" if pct >= umbral * 1.5 else "media"
    return [_alerta("LIMITE_DIVISA", "divisa", prioridad, f"La moneda extranjera es el {pct}% del patrimonio y el límite es {umbral}%", pct, umbral)]


def _perfil(vista, total, perfil, matriz, ahora):
    if perfil is None:
        return [_alerta("SIN_PERFIL", "perfil", "media", "El cliente tiene patrimonio y no ha completado su perfil de riesgo", None, None)]
    hasta = perfil["vigente_hasta"]
    if perfil_riesgo.vencido(hasta, ahora):
        return [_alerta("PERFIL_VENCIDO", "perfil", "media", "El perfil de riesgo del cliente está vencido y debe renovarse", None, None)]
    alertas = []
    if perfil_riesgo.por_renovar(hasta, ahora):
        dias = perfil_riesgo.dias_para_vencer(hasta, ahora)
        alertas.append(_alerta("PERFIL_POR_VENCER", "perfil", "baja", f"El perfil de riesgo vence en {dias} días", dias, perfil_riesgo.AVISO_RENOVACION_DIAS))
    tope = (matriz.get(perfil["categoria"]) or {}).get("renta_variable_max_pct")
    if tope is not None:
        pct = _pct(sum(h["value"] for h in _posiciones(vista, "accion")), total)
        if pct > tope:
            alertas.append(_alerta("DESVIACION_PERFIL", perfil["categoria"], "alta",
                                   f"La renta variable es el {pct}% del patrimonio y el perfil {perfil['categoria']} admite {tope}%", pct, tope))
    return alertas


def _caida(total, serie, hoy, limites):
    historia = [v for fecha, v in serie.items() if fecha <= hoy]
    if not historia:
        return []
    pico = max(max(float(v) for v in historia), total)
    caida = round((total / pico - 1) * 100, 2)   # total > 0 (evaluar no llega aqui sin patrimonio), asi que pico > 0
    umbral = limites["caida_maxima_pct"]
    if caida > umbral:
        return []
    prioridad = "critica" if caida <= umbral * 2 else "alta"
    return [_alerta("CAIDA_MAXIMA", "caida", prioridad, f"El patrimonio cayó {abs(caida)}% desde su máximo y el límite es {abs(umbral)}%", caida, umbral)]


def _vencimientos(vista, hoy, limites):
    ventanas = sorted(limites["avisos_vencimiento_dias"])
    por_ventana = dict(zip(ventanas, ("alta", "media", "baja")))   # la ventana mas corta es la mas urgente
    alertas = []
    for h in _posiciones(vista, "bono"):
        vence = h.get("maturity_date")
        vence = date.fromisoformat(vence) if isinstance(vence, str) else vence
        if vence is None:
            continue
        dias = (vence - hoy).days
        ventana = next((w for w in ventanas if dias <= w), None)
        if dias < 0 or ventana is None:
            continue
        alertas.append(_alerta("VENCIMIENTO_BONO", f"{h['lot_id']}:{ventana}", por_ventana.get(ventana, "baja"),
                               f"El lote {h['lot_id']} de {h['symbol']} vence en {dias} días", dias, ventana))
    return alertas


EVENTOS_DIAS = 14   # ventana por omision para avisar de un evento corporativo; la metodologia de limites puede definir `eventos_dias`


def _texto_evento(e):
    if e["evento"] == "dividendo":
        return f"un dividendo de {e['monto']} {e['moneda']} por título"
    if e["evento"] == "split":
        return f"un split {e['factor']}:1 (cambia la cantidad de títulos)"
    return e.get("nota") or "un evento corporativo"


def _eventos(vista, eventos, hoy, limites):
    """Evento corporativo proximo (de hoy a `eventos_dias`) de un instrumento que el cliente tiene en cartera."""
    ventana = limites.get("eventos_dias", EVENTOS_DIAS)
    tiene = {(h["symbol"], h["type"]) for h in vista["holdings"]}
    alertas = []
    for e in eventos:
        dias = (e["fecha_ex"] - hoy).days
        if (e["simbolo"], e["tipo"]) not in tiene or not 0 <= dias <= ventana:
            continue
        alertas.append(_alerta("EVENTO_CORPORATIVO", e["id"], "media" if e["evento"] == "split" else "baja",
                               f"{e['simbolo']} tiene {_texto_evento(e)} con fecha ex {e['fecha_ex']} (en {dias} días)", dias, ventana))
    return alertas


def evaluar(vista, perfil, limites, matriz, serie, hoy, ahora, eventos=()):
    total = float(vista["portfolio_total"])
    if total <= 0:
        return []
    alertas = (_concentracion(vista, total, limites) + _divisa(vista, total, limites) + _perfil(vista, total, perfil, matriz, ahora)
               + _caida(total, serie, hoy, limites) + _vencimientos(vista, hoy, limites) + _eventos(vista, eventos, hoy, limites))
    return sorted(alertas, key=lambda a: (PRIORIDADES.index(a["prioridad"]), a["regla"], a["clave"]))
