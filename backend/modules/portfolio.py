"""Resumen + tabla de gestion: acciones/bonos actuales, cantidades, precios y totales.

Todo se reporta en pesos (MXN). Las acciones cotizan en la moneda de su
bolsa: se valuan a precio de mercado y se convierten con el tipo de cambio de
hoy; ademas se muestra su costo y ganancia (ver utils/stock_engine).

Los bonos/CETES se valuan a mercado con las tasas de hoy de Banxico, igual que
una accion: es lo que se recibiria al venderlos (ver utils/bond_math). Junto al
valor de mercado se muestra el devengado y el valor al vencimiento, que es lo
que paga si se mantiene. Si Banxico no responde, el bono se valua devengado y
la fila lo indica (value_basis).

Un cliente tiene uno o mas portafolios. Cada uno se valua por separado y el total
es su suma, con las mismas cifras: la misma accion en dos portafolios es una sola
fila del total que dice cuanto hay en cada uno (ver utils/portafolios).
"""
from datetime import date, datetime, timezone

from flask import Blueprint, jsonify

from utils import bond_engine, bond_math, portafolios, stock_engine
from db import conciliacion as conciliaciones
from db import portafolios as cuentas_repo
from db import portfolio as pf_repo
from db import valoracion as cortes_repo
from modules.portafolios import cuenta_de_la_peticion
from utils.decorators import acting_username, require_auth, require_permission
from utils.serializacion import plano
from utils.market_data import get_bond_curve, get_current_price, get_fx_to_mxn

portfolio_bp = Blueprint("portfolio", __name__, url_prefix="/api/portfolio")


@portfolio_bp.route("", methods=["GET"])
@require_auth
@require_permission("portfolio")
def get_portfolio():
    username, error = acting_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username)
    if error:
        return error
    vista = build_portfolio_view(username, account_id=cuenta["id"] if cuenta else None)
    # Lo que se publica al cliente dice de cuando son los datos y si ya se conciliaron (RF-03, RF-08).
    vista["fecha_corte"] = date.today().isoformat()
    vista["calculado_en"] = datetime.now(timezone.utc).isoformat()
    vista["ultimo_corte"] = plano(cortes_repo.ultimo_corte(username))
    vista["conciliacion"] = plano(conciliaciones.estado_cliente(username))
    return jsonify(vista)


_SIN_LEER = object()


def _contexto():
    """Lo que se consulta una sola vez por peticion aunque se valuen varios portafolios: curva, precios y tipos de cambio."""
    return {"curva": _SIN_LEER, "precios": {}, "fx": {}}


def _curva(ctx):
    if ctx["curva"] is _SIN_LEER:
        try:
            ctx["curva"] = get_bond_curve()
        except Exception:
            ctx["curva"] = None  # sin tasas de hoy los bonos se valuan devengados
    return ctx["curva"]


def _precio(ctx, holding):
    """(precio, tipo de cambio) de una accion, o None si no se pudo obtener."""
    symbol = holding["symbol"]
    if symbol not in ctx["precios"]:
        try:
            price_data = get_current_price(symbol, holding["type"])
            currency = price_data["currency"]
            if currency not in ctx["fx"]:
                ctx["fx"][currency] = get_fx_to_mxn(currency)
            ctx["precios"][symbol] = price_data
        except Exception:
            ctx["precios"][symbol] = None
    return ctx["precios"][symbol]


def _fila_bono(holding, today, ctx):
    row = {"lot_id": holding.get("lot_id"), "kind": bond_math.kind_of(holding), "reinvest": holding.get("reinvest", "none"),
           "rate_at_purchase": holding.get("rate_at_purchase"), "purchase_date": holding.get("purchase_date"),
           "maturity_date": holding.get("maturity_date")}
    curve = _curva(ctx)
    udi = (curve or {}).get("udi")  # Udibonos: se pasan a pesos con la UDI de hoy
    row["accrued_value"] = bond_math.accrued_value(holding, today, udi)
    row["maturity_value"] = bond_math.maturity_value(holding, udi)
    row["cost"] = bond_math.cost(holding)
    if row["kind"] in bond_math.COUPON_KINDS:
        row["next_coupon_date"] = holding.get("next_coupon_date")
        row["coupons_paid"] = holding.get("coupons_paid", 0)
        row["coupon_amount"] = bond_math.coupon_amount(holding, udi=udi)

    row["value_basis"] = "mercado"
    try:
        if curve is None:
            raise ValueError("Sin tasas de mercado")
        row["value"] = bond_math.market_value(holding, today, curve)
    except Exception:
        row["value"] = row["accrued_value"]
        row["value_basis"] = "devengado"
    row["gain_mxn"] = round(row["value"] - row["cost"], 2)
    row["gain_percent"] = round(row["gain_mxn"] / row["cost"] * 100, 2) if row["cost"] else None
    return row


def _fila_accion(holding, ctx):
    row = {"currency": holding.get("currency", stock_engine.LEGACY_CURRENCY), "avg_cost": holding.get("avg_cost"),
           "cost_estimated": holding.get("cost_estimated", False), "cost": holding.get("cost_basis_mxn")}
    price_data = _precio(ctx, holding)
    if price_data is None:
        row["price"] = row["change_percent"] = row["change_period"] = None
        row["value"] = row["value_native"] = row["gain_mxn"] = row["gain_percent"] = None
        return row
    row.update(currency=price_data["currency"], price=price_data["price"], change_percent=price_data["change_percent"],
               change_period=price_data["change_period"])
    row.update(stock_engine.valuation(holding, price_data["price"], ctx["fx"][price_data["currency"]]))
    return row


def _vista(portfolio, ctx):
    """Cartera valuada de un portafolio (o de un total ya sumado) con la forma de siempre."""
    today = date.today()
    holdings = []
    for holding in portfolio["holdings"]:
        row = {"symbol": holding["symbol"], "name": holding["name"], "type": holding["type"], "quantity": holding["quantity"]}
        row.update(_fila_bono(holding, today, ctx) if holding["type"] == "bono" else _fila_accion(holding, ctx))
        holdings.append(row)
    invested_total = sum(h["value"] for h in holdings if h["value"] is not None)
    return {
        "holdings": holdings,
        "cash": portfolio["cash"],
        "invested_total": round(invested_total, 2),
        "portfolio_total": round(invested_total + portfolio["cash"], 2),
        "holdings_count": len(holdings),
        "currency": "MXN",
        "fx_rates": _tipos_de_cambio(ctx),
        "incomplete": any(h["value"] is None for h in holdings),
    }


def _tipos_de_cambio(ctx):
    return {c: round(rate, 4) for c, rate in ctx["fx"].items() if c != "MXN"}


def portfolio_views(username, settle=True):
    """(vista total, [(portafolio, vista)]) del cliente: cada portafolio activo valuado y el total con esas mismas cifras.
    settle=False solo lee: no cobra cupones ni ejecuta ordenes pendientes."""
    if settle:
        bond_engine.process_due_events(username)
    user = pf_repo.get_user_row(username)
    activos = cuentas_repo.de_cliente(user["id"], solo_activas=True) if user and user["rol"] == "usuario" else []
    ctx = _contexto()
    partes = [(k, _vista(pf_repo.account_portfolio(user, k), ctx)) for k in activos]
    cash = round(sum(v["cash"] for _, v in partes), 2)
    invested = round(sum(v["invested_total"] for _, v in partes), 2)
    filas = portafolios.combinar_filas([(k["id"], v["holdings"]) for k, v in partes])
    total = {
        "holdings": filas,
        "cash": cash,
        "invested_total": invested,
        "portfolio_total": round(cash + invested, 2),
        "holdings_count": len(filas),
        "currency": "MXN",
        "fx_rates": _tipos_de_cambio(ctx),
        "incomplete": any(v["incomplete"] for _, v in partes),
        "accounts": portafolios.resumen(partes),
        "account": None,
    }
    return total, partes


def build_portfolio_view(username, settle=True, account_id=None):
    """Cartera valuada en pesos: el total del cliente, o un portafolio si se indica `account_id` (que ya se valido como
    suyo). La usan tambien los modulos que necesitan los mismos numeros que ve el usuario (p. ej. el riesgo).
    settle=False solo lee: no cobra cupones ni ejecuta ordenes pendientes (lo que hace falta cuando quien mira es el
    consultor y no el dueno de la cartera)."""
    if account_id is None:
        return portfolio_views(username, settle)[0]
    if settle:
        bond_engine.process_due_events(username)
    user = pf_repo.get_user_row(username)
    cuenta = cuentas_repo.uno(user["id"], account_id)
    if cuenta is None:
        raise LookupError(f"El portafolio {account_id} no es de {username}")
    vista = _vista(pf_repo.account_portfolio(user, cuenta), _contexto())
    vista["account"] = cuentas_repo.publico(cuenta)
    return vista
