"""Valores de la base de datos a JSON como los espera el frontend: Decimal a numero y fechas a texto ISO."""
from datetime import date, datetime
from decimal import Decimal


def plano(valor):
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {k: plano(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [plano(v) for v in valor]
    return valor
