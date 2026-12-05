"""Vigilancia de las integraciones externas (criterio 8): cada llamada saliente queda registrada y, si con ella una fuente se
degrada, cae, empeora o se recupera, se abre, escala o cierra un incidente y se avisa a los administradores.

Es lo que el arranque conecta a `reintentos.registrador`. La decision (que evento toca) vive en utils/integraciones sin I/O.
Vigilar nunca rompe la llamada que se esta registrando: reintentos ya ignora los errores de este registrador.
"""
from db import integraciones as repo
from db import valoracion as metodologias
from utils import integraciones, notifications


def vigilar(fuente):
    """Revisa el estado de la fuente tras una llamada y registra el incidente que corresponda. Devuelve (tipo, gravedad) o None."""
    limites = metodologias.metodologia_vigente("limites")
    if limites is None:
        return None
    parametros = limites["parametros"]["integraciones"]
    resumen = next((f for f in integraciones.estado_fuentes(repo.resumen(parametros["ventana_horas"]), parametros) if f["fuente"] == fuente), None)
    if resumen is None:
        return None
    decision = integraciones.decidir_incidente(resumen["estado"], repo.ultimo_incidente(fuente))
    if decision is None:
        return None
    tipo, gravedad = decision
    repo.registrar_incidente(fuente, tipo, gravedad, resumen, notifications.a_administradores("Integraciones externas", integraciones.mensaje_incidente(tipo, gravedad, resumen)))
    return decision


def registrar_y_vigilar(evento):
    """Guarda la llamada y luego vigila su fuente."""
    repo.registrar(evento)
    vigilar(evento["fuente"])
