"""Vigilancia de las integraciones externas (criterio 8): cada llamada saliente queda registrada y, si con ella una fuente se
degrada, cae, empeora o se recupera, se abre, escala o cierra un incidente y se avisa a los administradores.

Es lo que el arranque conecta a `reintentos.registrador`. La decision (que evento toca) vive en utils/integraciones sin I/O.
Vigilar nunca rompe la llamada que se esta registrando: reintentos ya ignora los errores de este registrador.
"""
from db import integraciones as repo
from db import valoracion as metodologias
from utils import avisos_correo, entrega, integraciones, telegram
from utils.notifications import correo_de, preferencias, telegram_chat


def _notificar(texto):
    """Telegram y correo a cada administrador activo que los tenga y no los haya apagado; devuelve a cuantos se les aviso por algun canal."""
    avisados = 0
    for admin in repo.administradores():
        chat, destino = telegram_chat(admin), correo_de(admin)
        canales = entrega.canales(preferencias(admin), tiene_telegram=chat is not None and telegram.enabled(),
                                  tiene_correo=destino is not None and avisos_correo.enabled())
        if "telegram" in canales:
            telegram.send(chat, f"Datil Solutions · Integraciones\n\n{texto}")
        if "correo" in canales:
            avisos_correo.send(destino, "Integraciones externas", texto)
        avisados += len(canales) > 1        # "web" siempre va en la lista: solo cuenta si hubo un canal externo
    return avisados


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
    repo.registrar_incidente(fuente, tipo, gravedad, resumen, _notificar(integraciones.mensaje_incidente(tipo, gravedad, resumen)))
    return decision


def registrar_y_vigilar(evento):
    """Guarda la llamada y luego vigila su fuente."""
    repo.registrar(evento)
    vigilar(evento["fuente"])
