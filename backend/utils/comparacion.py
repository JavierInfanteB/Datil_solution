"""Comparacion de dos periodos de una cartera (RF-10): rendimiento, movimientos, operaciones y cartera. Sin I/O.

Cada periodo llega ya armado (resumen de rendimiento, totales de movimientos y operaciones, y la cartera del ultimo corte a
su fecha final); aqui solo se comparan. Las diferencias son siempre B menos A, y la cartera solo se compara si hay corte de
valoracion en los dos lados: sin corte no se inventa una cartera.
"""
from datetime import date
from decimal import Decimal

CERO = Decimal(0)
CAMPOS_RENDIMIENTO = ("desde", "hasta", "valor_inicial", "valor_final", "aportaciones", "retiros", "ganancia", "twr", "mwr")
CAMPOS_DIFERENCIA = ("valor_final", "ganancia", "aportaciones", "retiros", "twr", "mwr")


def periodo(desde, hasta):
    """(desde, hasta) como fechas; ValueError si faltan, no son fechas o van al reves."""
    try:
        d, h = date.fromisoformat(str(desde)), date.fromisoformat(str(hasta))
    except ValueError:
        raise ValueError("Cada periodo necesita fechas AAAA-MM-DD") from None
    if h < d:
        raise ValueError("La fecha final no puede ser anterior a la inicial")
    return d, h


def _resumen(p):
    resumen = {campo: p["rendimiento"][campo] for campo in CAMPOS_RENDIMIENTO}
    resumen["fecha_corte_cartera"] = p["cartera"]["fecha_corte"]
    return resumen


def _resta(b, a):
    return None if a is None or b is None else b - a


def _totales(grupo, campo_monto):
    return {"n": grupo["n"], "monto": grupo[campo_monto]} if grupo else {"n": 0, "monto": CERO}


def _por_tipo(a, b, campo_monto):
    filas = []
    for tipo in sorted(set(a) | set(b)):
        ta, tb = _totales(a.get(tipo), campo_monto), _totales(b.get(tipo), campo_monto)
        filas.append({"tipo": tipo, "a": ta, "b": tb, "dif_n": tb["n"] - ta["n"], "dif_monto": tb["monto"] - ta["monto"]})
    return filas


def _indexar(posiciones):
    return {(p["simbolo"], p["tipo"]): p for p in posiciones}


def _cartera(a, b):
    ca, cb = a["cartera"], b["cartera"]
    resultado = {"fecha_corte_a": ca["fecha_corte"], "fecha_corte_b": cb["fecha_corte"], "comparable": False,
                 "agregadas": [], "eliminadas": [], "cambiadas": [], "sin_cambio": 0}
    if ca["fecha_corte"] is None or cb["fecha_corte"] is None:
        return resultado
    ia, ib = _indexar(ca["posiciones"]), _indexar(cb["posiciones"])
    resultado["comparable"] = True
    resultado["agregadas"] = [ib[k] for k in sorted(set(ib) - set(ia))]
    resultado["eliminadas"] = [ia[k] for k in sorted(set(ia) - set(ib))]
    for k in sorted(set(ia) & set(ib)):
        pa, pb = ia[k], ib[k]
        if pa["cantidad"] == pb["cantidad"] and pa["valor_mxn"] == pb["valor_mxn"]:
            resultado["sin_cambio"] += 1
        else:
            resultado["cambiadas"].append({"simbolo": k[0], "tipo": k[1], "cantidad_a": pa["cantidad"], "cantidad_b": pb["cantidad"],
                                           "valor_a": pa["valor_mxn"], "valor_b": pb["valor_mxn"], "dif_valor": pb["valor_mxn"] - pa["valor_mxn"]})
    return resultado


def comparar(a, b):
    ra, rb = a["rendimiento"], b["rendimiento"]
    return {
        "a": _resumen(a), "b": _resumen(b),
        "diferencias": {campo: _resta(rb[campo], ra[campo]) for campo in CAMPOS_DIFERENCIA},
        "movimientos": _por_tipo(a["movimientos"], b["movimientos"], "monto"),
        "operaciones": _por_tipo(a["operaciones"], b["operaciones"], "total"),
        "cartera": _cartera(a, b),
    }
