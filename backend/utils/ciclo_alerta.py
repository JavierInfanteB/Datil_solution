"""Ciclo de atencion de una alerta y su plazo (SLA) (RF-08). Sin I/O.

Estados: abierta -> en_atencion -> resuelta | descartada (tambien se puede cerrar directo desde abierta). Cerrar exige
una nota con evidencia. El plazo (SLA) es el tiempo para atender la alerta por primera vez, segun su prioridad; los
plazos salen de la metodologia `limites`. `atendida_en` es el primer cambio de estado.
"""
from datetime import timedelta

from utils.monitoreo import PRIORIDADES

ESTADOS = ("abierta", "en_atencion", "resuelta", "descartada")
ABIERTOS = ("abierta", "en_atencion")
CIERRES = ("resuelta", "descartada")
MIN_NOTA = 10
PERMITIDAS = {"abierta": ("en_atencion", "resuelta", "descartada"), "en_atencion": CIERRES}


def validar_transicion(actual, nuevo, nota):
    if nuevo not in ESTADOS:
        raise ValueError(f"Estado desconocido: {nuevo}")
    if nuevo not in PERMITIDAS.get(actual, ()):
        raise ValueError(f"Una alerta {actual.replace('_', ' ')} no puede pasar a {nuevo.replace('_', ' ')}")
    if nuevo in CIERRES and len((nota or "").strip()) < MIN_NOTA:
        raise ValueError(f"Cerrar una alerta exige una nota con evidencia de al menos {MIN_NOTA} caracteres")


def vence_sla(creada_en, prioridad, sla_horas):
    if prioridad not in sla_horas:
        raise ValueError(f"No hay plazo definido para la prioridad {prioridad}")
    return creada_en + timedelta(hours=sla_horas[prioridad])


def estado_sla(alerta, ahora):
    """'cumplida' | 'incumplida' (ya atendida, a tiempo o tarde) | 'en_plazo' | 'vencida' (sin atender)."""
    if alerta["atendida_en"] is not None:
        return "cumplida" if alerta["atendida_en"] <= alerta["vence_sla_en"] else "incumplida"
    return "en_plazo" if ahora <= alerta["vence_sla_en"] else "vencida"


def _conteo():
    return {"total": 0, "cumplidas": 0, "incumplidas": 0, "vencidas": 0, "en_plazo": 0}


_CLAVE = {"cumplida": "cumplidas", "incumplida": "incumplidas", "vencida": "vencidas", "en_plazo": "en_plazo"}


def resumen_sla(alertas, ahora):
    """Conteos por resultado y por prioridad; el porcentaje oportuno mide solo las que ya tienen resultado."""
    resumen = {**_conteo(), "por_prioridad": {p: _conteo() for p in PRIORIDADES}}
    for a in alertas:
        campo = _CLAVE[estado_sla(a, ahora)]
        for destino in (resumen, resumen["por_prioridad"][a["prioridad"]]):
            destino["total"] += 1
            destino[campo] += 1
    con_resultado = resumen["cumplidas"] + resumen["incumplidas"] + resumen["vencidas"]
    resumen["porcentaje_oportuno"] = round(resumen["cumplidas"] / con_resultado * 100, 2) if con_resultado else None
    return resumen
