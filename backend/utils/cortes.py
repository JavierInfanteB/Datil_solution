"""Corte de valoracion (RF-04): de la cartera valuada que ve el cliente a lo que se guarda como evidencia.

Funcion pura: recibe lo que devuelve modules.portfolio.build_portfolio_view y arma la cabecera y el
detalle por posicion de cortes_valoracion / cortes_valoracion_posiciones. El patrimonio es siempre
efectivo + invertido (la base lo exige), sin depender del redondeo de origen.

Una accion sin precio no se inventa: queda fuera del detalle y el corte se marca parcial con su nota.
"""
from decimal import Decimal

CENTAVOS = Decimal("0.01")
SIETE_DECIMALES = Decimal("0.0000001")
FUENTE_ACCIONES = "yahoo"
FUENTE_BONOS = "banxico"


def _dinero(valor):
    return Decimal(str(valor)).quantize(CENTAVOS)


def armar_corte(vista, fecha_corte):
    """Cabecera y posiciones del corte de `fecha_corte` a partir de la cartera valuada."""
    posiciones, sin_valor = [], []
    for fila in vista["holdings"]:
        if fila.get("value") is None:
            sin_valor.append(fila["symbol"])
            continue
        posiciones.append(_posicion(fila, vista["fx_rates"]))

    parcial = bool(sin_valor) or bool(vista.get("incomplete"))
    return _cabecera(fecha_corte, _dinero(vista["cash"]), _dinero(vista["invested_total"]), parcial, sin_valor, posiciones)


def armar_corte_cliente(vistas, fecha_corte):
    """Corte del cliente a partir de cada portafolio valuado: [(id del portafolio, vista)].

    Cada portafolio se corta por separado; la cabecera es la suma exacta de sus portafolios (en centavos, sin volver a
    redondear) y cada posicion dice de que portafolio es. El corte es parcial si algun portafolio lo es.
    """
    partes = [(cuenta, armar_corte(vista, fecha_corte)) for cuenta, vista in vistas]
    sin_valor = sorted({f["symbol"] for _, v in vistas for f in v["holdings"] if f.get("value") is None})
    parcial = any(k["calidad"] == "parcial" for _, k in partes)
    posiciones = [{**p, "cuenta_id": cuenta} for cuenta, k in partes for p in k["posiciones"]]
    cabecera = _cabecera(fecha_corte, _suma(partes, "efectivo_mxn"), _suma(partes, "invertido_mxn"), parcial, sin_valor, posiciones)
    return {**cabecera, "portafolios": [_desglose(cuenta, k) for cuenta, k in partes]}


def _cabecera(fecha_corte, efectivo, invertido, parcial, sin_valor, posiciones):
    """Cabecera de un corte: el patrimonio es efectivo + invertido y la nota dice que acciones quedaron fuera por no tener precio."""
    return {
        "fecha_corte": fecha_corte,
        "efectivo_mxn": efectivo,
        "invertido_mxn": invertido,
        "patrimonio_mxn": efectivo + invertido,
        "calidad": "parcial" if parcial else "completa",
        "nota": "Sin precio de mercado, fuera del corte: " + ", ".join(sin_valor) if sin_valor else None,
        "posiciones": posiciones,
    }


def _suma(partes, llave):
    return sum((k[llave] for _, k in partes), Decimal("0.00"))


def _desglose(cuenta, corte):
    return {"cuenta_id": cuenta, **{llave: corte[llave] for llave in ("efectivo_mxn", "invertido_mxn", "patrimonio_mxn")}}


def _posicion(fila, tipos_de_cambio):
    cantidad, valor = Decimal(str(fila["quantity"])), _dinero(fila["value"])
    if fila["type"] == "bono":
        # El bono se valua en pesos: su precio es lo que vale un titulo hoy.
        return {
            "simbolo": fila["symbol"], "tipo": "bono", "cantidad": cantidad,
            "precio": (valor / cantidad).quantize(SIETE_DECIMALES), "moneda": "MXN", "tipo_cambio": Decimal(1),
            "valor_mxn": valor, "fuente_precio": FUENTE_BONOS, "base_valuacion": fila.get("value_basis", "mercado"),
        }
    moneda = fila["currency"]
    return {
        "simbolo": fila["symbol"], "tipo": "accion", "cantidad": cantidad, "precio": Decimal(str(fila["price"])),
        "moneda": moneda, "tipo_cambio": Decimal(str(tipos_de_cambio.get(moneda, 1))),
        "valor_mxn": valor, "fuente_precio": FUENTE_ACCIONES, "base_valuacion": "mercado",
    }


def marcar_conciliacion(corte, estado):
    """Un corte con diferencias de conciliacion sin resolver no es de calidad completa: queda parcial y lo dice en su nota."""
    if estado["estado"] != "con_diferencias":
        return corte
    aviso = f"Con {estado['criticas']} diferencia(s) de conciliación sin resolver"
    return {**corte, "calidad": "parcial", "nota": f"{corte['nota']}. {aviso}" if corte["nota"] else aviso}
