"""Conciliacion (RF-03): compara tres fuentes de verdad y devuelve las excepciones. Sin I/O.

  libro      las transacciones (compras y ventas) reproducidas contra las posiciones guardadas de acciones
  custodio   las posiciones de Datil contra el estado que reporta el custodio (carga "posiciones")
  efectivo   el efectivo de cada cliente contra la suma de sus movimientos (vista v_conciliacion_efectivo)

Cada comparacion devuelve {"revisadas", "coinciden", "criticas", "excepciones"}. Una excepcion es un dict con
usuario, simbolo, tipo, severidad, esperado, encontrado y mensaje; el modulo que guarda decide que hacer con ellas.
"""
from decimal import Decimal

TOLERANCIA_CANTIDAD = Decimal("0.000001")   # las cantidades se guardan con 6 decimales
TOLERANCIA_EFECTIVO = Decimal("0.005")      # menos de medio centavo no es diferencia
CERO = Decimal(0)


def _excepcion(usuario, simbolo, tipo, esperado, encontrado, mensaje, clase=None):
    return {"usuario": usuario, "simbolo": simbolo, "clase": clase, "tipo": tipo, "severidad": "critica",
            "esperado": esperado, "encontrado": encontrado, "mensaje": mensaje}


def _resultado(revisadas, excepciones):
    ordenadas = sorted(excepciones, key=lambda e: (e["usuario"], e["simbolo"], e["clase"] or "", e["tipo"]))
    return {"revisadas": revisadas, "coinciden": revisadas - len(ordenadas),
            "criticas": sum(1 for e in ordenadas if e["severidad"] == "critica"), "excepciones": ordenadas}


def _hay(cantidad):
    return cantidad is not None and abs(cantidad) >= TOLERANCIA_CANTIDAD


# ------------------------------------------------------------------------------------- libro


def posiciones_esperadas(transacciones):
    """{(usuario, simbolo): {"cantidad", "negativa"}}: compras menos ventas en el orden en que ocurrieron.

    `negativa` es True si en algun momento se vendio mas de lo que se tenia."""
    esperadas = {}
    for t in sorted(transacciones, key=lambda t: t["id"]):
        posicion = esperadas.setdefault((t["usuario"], t["simbolo"]), {"cantidad": CERO, "negativa": False})
        posicion["cantidad"] += t["cantidad"] if t["lado"] == "compra" else -t["cantidad"]
        if posicion["cantidad"] < -TOLERANCIA_CANTIDAD:
            posicion["negativa"] = True
    return esperadas


def _diferencia_libro(usuario, simbolo, esperada, guardada):
    if esperada is not None and esperada["negativa"]:
        return _excepcion(usuario, simbolo, "SALDO_NEGATIVO", esperada["cantidad"], guardada,
                          f"El historial de {usuario} vende más {simbolo} de lo que tenía")
    esperado = esperada["cantidad"] if esperada else CERO
    encontrado = guardada if guardada is not None else CERO
    if _hay(esperado) and not _hay(encontrado):
        return _excepcion(usuario, simbolo, "POSICION_FALTANTE", esperado, encontrado,
                          f"El historial de {usuario} deja {esperado} de {simbolo} y no hay posición guardada")
    if _hay(encontrado) and not _hay(esperado):
        return _excepcion(usuario, simbolo, "POSICION_HUERFANA", esperado, encontrado,
                          f"{usuario} tiene {encontrado} de {simbolo} sin transacciones que lo respalden")
    if abs(esperado - encontrado) >= TOLERANCIA_CANTIDAD:
        return _excepcion(usuario, simbolo, "DESCUADRE_CANTIDAD", esperado, encontrado,
                          f"{usuario} debería tener {esperado} de {simbolo} según el historial y tiene {encontrado}")
    return None


def comparar_libro(esperadas, guardadas):
    """`guardadas`: {(usuario, simbolo): cantidad} de posiciones_accion."""
    claves = set(esperadas) | set(guardadas)
    excepciones, revisadas = [], 0
    for usuario, simbolo in claves:
        esperada, guardada = esperadas.get((usuario, simbolo)), guardadas.get((usuario, simbolo))
        if not (esperada and (_hay(esperada["cantidad"]) or esperada["negativa"]) or _hay(guardada)):
            continue    # vendida por completo y sin posicion: nada que revisar
        revisadas += 1
        excepcion = _diferencia_libro(usuario, simbolo, esperada, guardada)
        if excepcion:
            excepciones.append(excepcion)
    return _resultado(revisadas, excepciones)


# ----------------------------------------------------------------------------------- custodio


def comparar_custodio(propias, externas):
    """Ambos: {(usuario, simbolo, clase): cantidad}. Una posicion en cero equivale a no tenerla."""
    excepciones, revisadas = [], 0
    for usuario, simbolo, clase in set(propias) | set(externas):
        mia, suya = propias.get((usuario, simbolo, clase), CERO), externas.get((usuario, simbolo, clase), CERO)
        if not (_hay(mia) or _hay(suya)):
            continue
        revisadas += 1
        if _hay(mia) and not _hay(suya):
            excepciones.append(_excepcion(usuario, simbolo, "SOLO_EN_DATIL", mia, CERO,
                                          f"Datil registra {mia} de {simbolo} para {usuario} y el custodio no la reporta", clase))
        elif _hay(suya) and not _hay(mia):
            excepciones.append(_excepcion(usuario, simbolo, "SOLO_EN_CUSTODIO", CERO, suya,
                                          f"El custodio reporta {suya} de {simbolo} para {usuario} y Datil no la registra", clase))
        elif abs(mia - suya) >= TOLERANCIA_CANTIDAD:
            excepciones.append(_excepcion(usuario, simbolo, "CUSTODIO_DIFIERE", mia, suya,
                                          f"Datil registra {mia} de {simbolo} para {usuario} y el custodio reporta {suya}", clase))
    return _resultado(revisadas, excepciones)


# ------------------------------------------------------------------------------------ efectivo


def comparar_efectivo(filas):
    """`filas`: la vista v_conciliacion_efectivo (usuario, efectivo_mxn, suma_movimientos, diferencia)."""
    excepciones = [
        _excepcion(f["usuario"], "MXN", "DESCUADRE_EFECTIVO", f["suma_movimientos"], f["efectivo_mxn"],
                   f"El efectivo de {f['usuario']} es {f['efectivo_mxn']} y sus movimientos suman {f['suma_movimientos']}")
        for f in filas if abs(f["diferencia"]) >= TOLERANCIA_EFECTIVO]
    return _resultado(len(filas), excepciones)


# ------------------------------------------------------------------------------------ publicacion


def estado_publicacion(ejecutada_en, criticas):
    """Que se le dice al cliente de sus datos segun la ultima conciliacion: sin_conciliar, conciliada o con_diferencias.

    `criticas` son las excepciones criticas de ese cliente en esa corrida; una corrida posterior limpia lo deja conciliado."""
    if ejecutada_en is None:
        return {"estado": "sin_conciliar", "ejecutada_en": None, "criticas": 0}
    return {"estado": "con_diferencias" if criticas else "conciliada", "ejecutada_en": ejecutada_en, "criticas": criticas}
