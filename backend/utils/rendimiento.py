"""Rendimiento de la cartera (RF-05): TWR, TIR ponderada por dinero (MWR) y resumen de un periodo.

Matematica pura, sin base de datos: recibe la serie de patrimonio de cierre (historial_patrimonio)
y los flujos externos (depositos +, retiros - de movimientos_efectivo) y devuelve numeros.

Convenciones
* Un flujo externo ocurre al cierre de su dia: el valor de ese dia ya lo incluye, asi que el valor
  justo antes del flujo es valor(dia) - flujo.
* TWR: se corta el periodo en cada flujo y se componen los subperiodos
      R_k = (V_k - C_k) / V_(k-1) - 1,    TWR = prod(1 + R_k) - 1
  Un subperiodo que arranca en valor <= 0 no tiene rendimiento y se omite.
* MWR: tasa anual (Act/365) que hace cero el valor presente de los flujos del inversionista:
  lo que pone es negativo (valor inicial, depositos), lo que recibe es positivo (retiros, valor final).
"""
import math
from collections import defaultdict
from datetime import date
from decimal import Decimal

DIAS_POR_ANIO = Decimal(365)

TASA_MIN = -0.999999
TASA_MAX = 10_000.0          # 1,000,000 % anual: mas alla el resultado no significa nada
ITERACIONES_MAX = 200
TOLERANCIA = 1e-10


def anualizar(rendimiento, dias):
    """Rendimiento de `dias` dias llevado a tasa de 365 dias; solo tiene sentido desde un anio."""
    if dias < 365:
        return None
    crecimiento = 1 + rendimiento
    if crecimiento <= 0:
        return Decimal(-1)
    return crecimiento ** (DIAS_POR_ANIO / Decimal(dias)) - 1


def twr(desde, hasta, valor_inicial, flujos, valor_en):
    """TWR del periodo (desde, hasta] como fraccion (0.05 = 5%) y sus subperiodos.

    `valor_en(dia)` es el valor de cierre del dia (con el flujo del dia incluido).
    Devuelve (None, subperiodos) si ningun subperiodo tiene rendimiento calculable.
    """
    por_dia = defaultdict(Decimal)
    for dia, monto in flujos:
        if desde < dia <= hasta:
            por_dia[dia] += monto

    subperiodos = []
    inicio, base = desde, valor_inicial
    for dia in sorted(por_dia):
        flujo = por_dia[dia]
        valor = valor_en(dia)
        subperiodos.append(_subperiodo(inicio, dia, base, valor - flujo, flujo))
        inicio, base = dia, valor
    if inicio < hasta:
        subperiodos.append(_subperiodo(inicio, hasta, base, valor_en(hasta), Decimal(0)))

    rendimientos = [s["rendimiento"] for s in subperiodos if s["rendimiento"] is not None]
    if not rendimientos:
        return None, subperiodos
    crecimiento = Decimal(1)
    for r in rendimientos:
        crecimiento *= 1 + r
    return crecimiento - 1, subperiodos


def _subperiodo(inicio, fin, base, valor_antes_del_flujo, flujo):
    return {
        "inicio": inicio,
        "fin": fin,
        "valor_inicial": base,
        "valor_final": valor_antes_del_flujo,
        "flujo": flujo,
        "rendimiento": (valor_antes_del_flujo - base) / base if base > 0 else None,
    }


def _flujos_en_anios(flujos):
    """[(anios desde el primer flujo, monto)] o None si no puede haber TIR (menos de dos flujos o todos del mismo signo)."""
    limpios = [(d, float(m)) for d, m in flujos if m != 0]
    if len(limpios) < 2 or not any(m < 0 for _, m in limpios) or not any(m > 0 for _, m in limpios):
        return None
    origen = min(d for d, _ in limpios)
    return [((d - origen).days / 365.0, m) for d, m in limpios]


def _intervalo_con_raiz(vp):
    """(bajo, alto, vp(bajo), vp(alto)) con la raiz adentro, ampliando `alto` hasta cambiar de signo; None si no se logra."""
    bajo, alto = TASA_MIN, 1.0
    f_bajo, f_alto = vp(bajo), vp(alto)
    while f_bajo * f_alto > 0 and alto < TASA_MAX:
        alto *= 2
        f_alto = vp(alto)
    return None if f_bajo * f_alto > 0 else (bajo, alto, f_bajo, f_alto)


def _newton_acotado(vp, pendiente, intervalo):
    """Newton que se queda dentro del intervalo y cae a biseccion cuando se sale de el."""
    bajo, alto, f_bajo, f_alto = intervalo
    tasa = 0.1
    for _ in range(ITERACIONES_MAX):
        valor = vp(tasa)
        if abs(valor) < TOLERANCIA:
            break
        if (valor > 0) == (f_bajo > 0):
            bajo, f_bajo = tasa, valor
        else:
            alto, f_alto = tasa, valor
        derivada = pendiente(tasa)
        paso = tasa - valor / derivada if derivada else math.nan
        tasa = paso if bajo < paso < alto else (bajo + alto) / 2.0
        if alto - bajo < TOLERANCIA:
            break
    return tasa


def mwr(flujos):
    """TIR anualizada (Act/365) de flujos fechados del inversionista: [(fecha, monto)].

    Resuelve sum(monto * (1 + r) ** (-dias / 365)) = 0 con Newton dentro de un intervalo que se
    achica en cada paso y biseccion cuando Newton se sale de el, asi que siempre termina.
    Devuelve None si no hay solucion (todos los flujos con el mismo signo) o la tasa se sale de limites.
    """
    anios = _flujos_en_anios(flujos)
    if anios is None:
        return None

    def vp(tasa):
        return sum(m * (1.0 + tasa) ** (-t) for t, m in anios)

    def pendiente(tasa):
        return sum(-t * m * (1.0 + tasa) ** (-t - 1.0) for t, m in anios)

    try:
        intervalo = _intervalo_con_raiz(vp)
        if intervalo is None:
            return None
        tasa = _newton_acotado(vp, pendiente, intervalo)
    except (OverflowError, ZeroDivisionError):
        return None
    if not math.isfinite(tasa) or not TASA_MIN < tasa < TASA_MAX:
        return None
    return Decimal(repr(tasa))


def resumen_periodo(serie, flujos, desde, hasta):
    """Rendimiento y movimientos de la cartera entre dos fechas.

    `serie` es {fecha: patrimonio de cierre} y `flujos` es [(fecha, monto)] con depositos positivos y
    retiros negativos. El valor de un dia sin cierre es el ultimo cierre anterior (0 si todavia no hay)
    mas los flujos posteriores a ese cierre: se supone que el mercado no se movio, pero el dinero que entro
    o salio si cuenta (metodologia v1.1.0). Sin esto un deposito sin corte despues se veia como perdida.
    """
    if hasta < desde:
        raise ValueError("La fecha final no puede ser anterior a la inicial")

    dias_con_cierre = sorted(serie)

    def valor_en(dia):
        previos = [d for d in dias_con_cierre if d <= dia]
        ultimo = previos[-1] if previos else None
        cierre = serie[ultimo] if ultimo else Decimal(0)
        return cierre + sum((m for d, m in flujos if (ultimo is None or d > ultimo) and d <= dia), Decimal(0))

    en_periodo = [(d, m) for d, m in flujos if desde < d <= hasta]
    valor_inicial, valor_final = valor_en(desde), valor_en(hasta)
    aportaciones = sum((m for _, m in en_periodo if m > 0), Decimal(0))
    retiros = sum((-m for _, m in en_periodo if m < 0), Decimal(0))
    dias = (hasta - desde).days

    rendimiento_twr, subperiodos = twr(desde, hasta, valor_inicial, en_periodo, valor_en)
    flujos_inversionista = [(desde, -valor_inicial)] if valor_inicial > 0 else []
    flujos_inversionista += [(d, -m) for d, m in en_periodo]
    flujos_inversionista.append((hasta, valor_final))

    return {
        "desde": desde,
        "hasta": hasta,
        "dias": dias,
        "valor_inicial": valor_inicial,
        "valor_final": valor_final,
        "aportaciones": aportaciones,
        "retiros": retiros,
        "ganancia": valor_final - valor_inicial - aportaciones + retiros,
        "twr": rendimiento_twr,
        "twr_anualizado": None if rendimiento_twr is None else anualizar(rendimiento_twr, dias),
        "mwr": mwr(flujos_inversionista),
        "subperiodos": subperiodos,
    }
