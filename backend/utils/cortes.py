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

    efectivo, invertido = _dinero(vista["cash"]), _dinero(vista["invested_total"])
    return {
        "fecha_corte": fecha_corte,
        "efectivo_mxn": efectivo,
        "invertido_mxn": invertido,
        "patrimonio_mxn": efectivo + invertido,
        "calidad": "parcial" if sin_valor or vista.get("incomplete") else "completa",
        "nota": "Sin precio de mercado, fuera del corte: " + ", ".join(sin_valor) if sin_valor else None,
        "posiciones": posiciones,
    }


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
