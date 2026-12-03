"""Llamadas a servicios externos con reintento y registro (criterio 8: errores, reintentos y monitoreo de integraciones).

Un servicio externo falla seguido por motivos pasajeros (red, 429, 5xx): se reintenta con espera creciente. Un error del
propio pedido (404, un dato mal formado) no se reintenta porque volver a pedirlo daria lo mismo. Cada llamada, buena o mala,
se reporta una vez a `registrador` (que el arranque conecta a la base); registrar nunca rompe la llamada.
"""
import time

INTENTOS = 2                    # una llamada y un reintento: con timeout de 10 s el peor caso es de unos 20 s
ESPERA_SEGUNDOS = 0.5           # se duplica en cada reintento
ESTADOS_REINTENTABLES = frozenset({429, 500, 502, 503, 504})
registrador = None              # funcion(evento: dict) o None


def reintentable(exc):
    """True si volver a intentar puede dar otro resultado."""
    estado = getattr(getattr(exc, "response", None), "status_code", None)
    if estado is not None:
        return estado in ESTADOS_REINTENTABLES
    return not isinstance(exc, (ValueError, KeyError, TypeError))


def _registrar(fuente, operacion, exito, intentos, latencia, error):
    if registrador is None:
        return
    try:
        registrador({"fuente": fuente, "operacion": operacion, "exito": exito, "intentos": intentos,
                     "latencia_ms": int(latencia * 1000), "error": None if exito else error})
    except Exception:
        pass  # el monitoreo no puede tumbar una consulta de precios


def ejecutar(fuente, operacion, llamada, intentos=INTENTOS, espera=ESPERA_SEGUNDOS, dormir=time.sleep, reloj=time.monotonic):
    """Corre `llamada()` hasta `intentos` veces. Devuelve su resultado o levanta el ultimo error."""
    inicio = reloj()
    for numero in range(1, intentos + 1):
        try:
            resultado = llamada()
        except Exception as exc:
            if numero < intentos and reintentable(exc):
                dormir(espera * 2 ** (numero - 1))
                continue
            _registrar(fuente, operacion, False, numero, reloj() - inicio, f"{type(exc).__name__}: {exc}"[:300])
            raise
        _registrar(fuente, operacion, True, numero, reloj() - inicio, None)
        return resultado
