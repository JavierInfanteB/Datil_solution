"""Idoneidad de una compra (RF-07): cliente, instrumento y operacion antes de ejecutarla. Sin I/O.

Condiciones que se evalúan:
  1. Perfil            existe y esta vigente.
  2. Instrumento       activo y fuera de las clases que el cliente excluyo.
  3. Nivel de riesgo   del instrumento (1 a 5) contra el maximo que admite la categoria del perfil.
  4. Horizonte         vencimiento contra el horizonte del cliente; liquidez contra su necesidad.
  5. Concentracion     (si se conoce la cartera) peso por emisor, renta variable y divisa extranjera tras la compra.

Un BLOQUEO no se puede saltar: perfil inexistente, instrumento inactivo, clase restringida y, para un perfil
conservador, un nivel de riesgo mayor al suyo. Todo lo demas es ADVERTENCIA: la compra puede seguir si el cliente
la acepta con una justificacion, y esa excepcion queda registrada.

Los parametros (matriz de perfiles, limites) llegan de la metodologia `idoneidad` vigente; aqui no hay numeros fijos.
"""
from decimal import Decimal

DIAS_POR_ANIO = Decimal("365.25")
MONEDA_BASE = "MXN"
TIPO_ACCION = "accion"
CLASES = ("accion", "cetes", "bono_m", "udibono", "bonde_d", "bonde_f", "bpa")  # lo que un cliente puede excluir (igual que el CHECK de perfiles_riesgo)
CIEN = Decimal(100)


def _hallazgo(codigo, mensaje, **detalles):
    return {"codigo": codigo, "mensaje": mensaje, "detalles": detalles}


def evaluar(perfil, instrumento, parametros, ahora, cartera=None, monto=None):
    """Resultado: aprobado, bloqueado, requiere_excepcion, bloqueos, advertencias y el detalle con que se evaluo.

    `cartera` = {"patrimonio": Decimal, "posiciones": [{"simbolo", "tipo", "valor_mxn", "moneda"}]} y `monto` = pesos
    de la compra propuesta; sin ambos no se evalua la concentracion.
    """
    bloqueos, advertencias = [], []
    detalle = {"instrumento": {k: instrumento[k] for k in ("simbolo", "tipo", "nivel_riesgo", "liquidez")}}

    if not instrumento["activo"]:
        bloqueos.append(_hallazgo("INSTRUMENTO_INACTIVO", "El instrumento no está disponible para operar"))

    if perfil is None:
        faltante = _hallazgo("SIN_PERFIL_RIESGO", "El cliente no tiene perfil de riesgo: debe contestar el cuestionario")
        (bloqueos if parametros["exigir_perfil"] else advertencias).append(faltante)
    else:
        _evaluar_perfil(perfil, instrumento, parametros, ahora, cartera, monto, bloqueos, advertencias, detalle)

    bloqueado = bool(bloqueos)
    return {
        "aprobado": not bloqueos and not advertencias,
        "bloqueado": bloqueado,
        "requiere_excepcion": bool(advertencias) and not bloqueado,
        "bloqueos": bloqueos,
        "advertencias": advertencias,
        "detalle": detalle,
    }


def _evaluar_perfil(perfil, instrumento, parametros, ahora, cartera, monto, bloqueos, advertencias, detalle):
    reglas = parametros["matriz"][perfil["categoria"]]
    detalle["perfil"] = {"categoria": perfil["categoria"], "nivel_maximo": reglas["nivel_maximo"],
                         "horizonte_anios": perfil["horizonte_anios"]}

    vigente_hasta = perfil["vigente_hasta"]
    if vigente_hasta is None or vigente_hasta <= ahora:
        advertencias.append(_hallazgo("PERFIL_VENCIDO", "El perfil de riesgo tiene más de 365 días y debe renovarse",
                                      vigente_hasta=vigente_hasta.isoformat() if vigente_hasta else None))

    if instrumento["tipo"] in perfil["clases_restringidas"]:
        bloqueos.append(_hallazgo("CLASE_RESTRINGIDA", f"El cliente excluyó la clase {instrumento['tipo']}", clase=instrumento["tipo"]))

    if instrumento["nivel_riesgo"] > reglas["nivel_maximo"]:
        hallazgo = _hallazgo(
            "NIVEL_DE_RIESGO_EXCEDIDO",
            f"El instrumento es de riesgo {instrumento['nivel_riesgo']} y un perfil {perfil['categoria']} admite hasta {reglas['nivel_maximo']}",
            nivel_instrumento=instrumento["nivel_riesgo"], nivel_maximo=reglas["nivel_maximo"])
        (bloqueos if perfil["categoria"] == "conservador" else advertencias).append(hallazgo)

    _evaluar_horizonte(perfil, instrumento, ahora, advertencias)
    if cartera is not None and monto is not None and cartera["patrimonio"] > 0:
        _evaluar_concentracion(perfil, instrumento, parametros, reglas, cartera, monto, advertencias, detalle)


def _evaluar_horizonte(perfil, instrumento, ahora, advertencias):
    vencimiento = instrumento["vencimiento"]
    if vencimiento is not None and vencimiento > ahora.date():
        anios = (Decimal((vencimiento - ahora.date()).days) / DIAS_POR_ANIO).quantize(Decimal("0.01"))
        if anios > perfil["horizonte_anios"]:
            advertencias.append(_hallazgo(
                "VENCIMIENTO_FUERA_DE_HORIZONTE",
                f"Vence en {anios} años, más allá del horizonte de {perfil['horizonte_anios']} años del cliente",
                anios_al_vencimiento=str(anios), horizonte_anios=perfil["horizonte_anios"]))
    if perfil["necesidad_liquidez"] == "alta" and instrumento["liquidez"] == "baja":
        advertencias.append(_hallazgo("DESCALCE_DE_LIQUIDEZ", "Instrumento poco líquido para un cliente con alta necesidad de liquidez"))


def _evaluar_concentracion(perfil, instrumento, parametros, reglas, cartera, monto, advertencias, detalle):
    patrimonio, simbolo, es_accion = cartera["patrimonio"], instrumento["simbolo"], instrumento["tipo"] == TIPO_ACCION

    def pct(valor):
        return (valor / patrimonio * CIEN).quantize(Decimal("0.01"))

    def valor_de(posiciones):
        return sum((p["valor_mxn"] for p in posiciones), Decimal(0))

    posiciones = cartera["posiciones"]
    emisor = pct(valor_de([p for p in posiciones if p["simbolo"] == simbolo]) + monto)
    renta_variable = pct(valor_de([p for p in posiciones if p["tipo"] == TIPO_ACCION]) + (monto if es_accion else 0))
    divisa = pct(valor_de([p for p in posiciones if p["moneda"] != MONEDA_BASE]) + (monto if instrumento["moneda"] != MONEDA_BASE else 0))
    detalle["concentracion"] = {"emisor_pct": str(emisor), "renta_variable_pct": str(renta_variable), "divisa_extranjera_pct": str(divisa)}

    def sobre(codigo, actual, limite, nombre):
        if actual > Decimal(str(limite)):
            advertencias.append(_hallazgo(codigo, f"Tras la compra, {nombre} sería {actual}% y el límite es {limite}%",
                                          despues_pct=str(actual), limite_pct=str(limite)))

    if es_accion:  # los bonos gubernamentales no tienen riesgo de emisor privado
        sobre("EMISOR_LIMITE_EXCEDIDO", emisor, parametros["limite_emisor_pct"], f"el peso de {simbolo}")
        sobre("RENTA_VARIABLE_LIMITE_EXCEDIDO", renta_variable, reglas["renta_variable_max_pct"], "la renta variable")
    if instrumento["moneda"] != MONEDA_BASE:
        sobre("DIVISA_LIMITE_EXCEDIDO", divisa, parametros["limite_divisa_pct"], "la exposición en moneda extranjera")
