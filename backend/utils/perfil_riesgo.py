"""Perfil de riesgo del cliente (RF-06): cuestionario 0-100, categoria, topes prudenciales y vigencia.

Funciones puras, sin I/O. Cinco respuestas de 1 (menor apetito) a 5 (mayor) dan un puntaje ponderado de 0 a 100
y de el sale una de cinco categorias. Luego los topes prudenciales bajan la categoria si el horizonte, la
necesidad de liquidez o el conocimiento del cliente no respaldan el apetito que declaro. Un perfil vale 365 dias.
"""
from datetime import timedelta
from decimal import Decimal

CATEGORIAS = ("conservador", "moderado", "balanceado", "crecimiento", "agresivo")  # de menor a mayor riesgo
PESOS = {"objetivo": 25, "tolerancia_perdida": 25, "reaccion_caida": 20, "estabilidad_ingresos": 15, "experiencia": 15}  # suman 100
LIMITES_SUPERIORES = ((Decimal(20), "conservador"), (Decimal(40), "moderado"), (Decimal(60), "balanceado"),
                      (Decimal(80), "crecimiento"), (Decimal(100), "agresivo"))
NECESIDADES_LIQUIDEZ = ("alta", "media", "baja")
CONOCIMIENTOS = ("novato", "intermedio", "avanzado", "experto")
HORIZONTE_MIN, HORIZONTE_MAX = 1, 60
HORIZONTE_CORTO_ANIOS = 3

VIGENCIA_DIAS = 365
AVISO_RENOVACION_DIAS = 30

CENTAVOS = Decimal("0.01")


def validar_cuestionario(datos):
    """El cuestionario normalizado o ValueError con lo que esta mal. Es la frontera: adentro ya se confia en el."""
    if not isinstance(datos, dict):
        raise ValueError("El cuestionario debe ser un objeto con las respuestas")
    limpio = {}
    for campo in PESOS:
        valor = datos.get(campo)
        if type(valor) is not int or not 1 <= valor <= 5:
            raise ValueError(f"{campo} debe ser un entero de 1 a 5")
        limpio[campo] = valor
    horizonte = datos.get("horizonte_anios")
    if type(horizonte) is not int or not HORIZONTE_MIN <= horizonte <= HORIZONTE_MAX:
        raise ValueError(f"horizonte_anios debe ser un entero de {HORIZONTE_MIN} a {HORIZONTE_MAX}")
    limpio["horizonte_anios"] = horizonte
    for campo, validos in (("necesidad_liquidez", NECESIDADES_LIQUIDEZ), ("conocimiento", CONOCIMIENTOS)):
        if datos.get(campo) not in validos:
            raise ValueError(f"{campo} debe ser uno de: {', '.join(validos)}")
        limpio[campo] = datos[campo]
    return limpio


def categoria_por_puntaje(puntaje):
    for limite, categoria in LIMITES_SUPERIORES:
        if puntaje <= limite:
            return categoria
    return CATEGORIAS[-1]


def _tope(categoria, techo):
    return min(categoria, techo, key=CATEGORIAS.index)


def puntuar(cuestionario):
    """Puntaje, categoria por puntaje, categoria final tras los topes y los topes que si cambiaron algo."""
    q = validar_cuestionario(cuestionario)
    componentes = {c: (Decimal(peso) * (q[c] - 1) / 4).quantize(CENTAVOS) for c, peso in PESOS.items()}
    puntaje = min(sum(componentes.values(), Decimal(0)), Decimal(100)).quantize(CENTAVOS)
    por_puntaje = categoria_por_puntaje(puntaje)

    final, topes = por_puntaje, []
    reglas = (
        (q["horizonte_anios"] < HORIZONTE_CORTO_ANIOS, "moderado", "HORIZONTE_MENOR_3_ANIOS"),
        (q["necesidad_liquidez"] == "alta", "balanceado", "NECESIDAD_LIQUIDEZ_ALTA"),
        (q["conocimiento"] == "novato", "balanceado", "CONOCIMIENTO_NOVATO"),
    )
    for aplica, techo, codigo in reglas:
        if aplica and _tope(final, techo) != final:
            final = _tope(final, techo)
            topes.append(codigo)
    return {"puntaje": puntaje, "categoria_por_puntaje": por_puntaje, "categoria": final, "topes": topes, "componentes": componentes}


def vigente_hasta(desde):
    return desde + timedelta(days=VIGENCIA_DIAS)


def vencido(vigente_hasta_, ahora):
    """Un perfil sin fecha de vigencia se trata como vencido: hay que renovarlo."""
    return vigente_hasta_ is None or vigente_hasta_ <= ahora


def dias_para_vencer(vigente_hasta_, ahora):
    return None if vigente_hasta_ is None else (vigente_hasta_ - ahora).days


def por_renovar(vigente_hasta_, ahora):
    """Vigente pero a 30 dias o menos de vencer (ya vencido no cuenta: eso es otro aviso)."""
    return not vencido(vigente_hasta_, ahora) and dias_para_vencer(vigente_hasta_, ahora) <= AVISO_RENOVACION_DIAS
