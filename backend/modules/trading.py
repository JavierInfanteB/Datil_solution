"""Compra y venta de acciones/bonos.

Las acciones no tienen catalogo fijo: cualquier simbolo valido de Yahoo
Finance (de cualquier bolsa del mundo) se puede comprar, y /search ayuda a
encontrarlo por nombre. Todo el dinero entra y sale en pesos: la accion se
convierte desde la moneda de su bolsa (ver utils/stock_engine). Los
bonos/CETES si son un catalogo curado (necesitan un series_id de Banxico)
y solo se subastan un dia fijo a la semana: comprar otro dia agenda una
orden pendiente en vez de ejecutarse de inmediato (ver utils/bond_engine).

Cada compra y venta ocurre dentro de un portafolio del cliente (`account`; el Principal si no se indica): usa solo el
efectivo de ese portafolio y vende solo lo que hay en el.
"""

from flask import Blueprint, g, jsonify, request

from db import catalogos as catalogos_repo
from db import connection as c
from db import portfolio as pf_repo
from modules import suitability
from modules.portafolios import cuenta_de_la_peticion
from utils import audit, bond_engine, bond_math, stock_engine
from utils.decorators import acting_username, has_permission, require_auth, require_permission
from utils.market_data import get_bond_curve, get_current_price, get_fx_to_mxn, list_bonds, search_stocks

trading_bp = Blueprint("trading", __name__, url_prefix="/api/trading")


MAX_SYMBOL = 20  # acciones_catalogo.simbolo es VARCHAR(20)


@trading_bp.route("/bonds", methods=["GET"])
@require_auth
@require_permission("trading")
def get_bonds_catalog():
    return jsonify(list_bonds())


@trading_bp.route("/search", methods=["GET"])
@require_auth
@require_permission("trading")
def search_available_stocks():
    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify([])

    try:
        return jsonify(search_stocks(query))
    except Exception:
        return jsonify({"error": "No se pudo completar la búsqueda"}), 502


@trading_bp.route("/orders", methods=["GET"])
@require_auth
@require_permission("trading")
def get_orders():
    username, error = acting_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username)
    if error:
        return error
    bond_engine.process_due_events(username)
    return jsonify(bond_engine.list_orders(username, cuenta["id"] if cuenta else None))


@trading_bp.route("/orders/<order_id>/cancel", methods=["POST"])
@require_auth
@require_permission("trading")
def cancel_order(order_id):
    username, error = acting_username()
    if error:
        return error
    order, error = bond_engine.cancel_order(username, order_id)
    if error:
        return jsonify({"error": error}), 400
    return jsonify(order)


@trading_bp.route("/transactions", methods=["GET"])
@require_auth
@require_permission("trading")
def get_transactions():
    username, error = acting_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username)
    if error:
        return error
    transactions = pf_repo.transactions_for(username, cuenta["id"] if cuenta else None)
    return jsonify(sorted(transactions, key=lambda t: t["date"], reverse=True))


def _positive(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and value > 0


def _validate_order(body, action):
    symbol = (body.get("symbol") or "").strip().upper()
    quantity = body.get("quantity")
    amount = body.get("amount_mxn")
    asset_type = body.get("asset_type") if body.get("asset_type") in ("accion", "bono") else "accion"
    name = body.get("name") or symbol

    # Los bonos se compran por monto (como en cetesdirecto) y se venden por titulos; las acciones, por titulos.
    by_amount = asset_type == "bono" and action == "buy"
    if len(symbol) > MAX_SYMBOL:
        return None, (jsonify({"error": "Símbolo inválido"}), 400)
    if not symbol or not _positive(amount if by_amount else quantity):
        return None, (jsonify({"error": "Símbolo y monto válidos son requeridos" if by_amount
                               else "Símbolo y cantidad válidos son requeridos"}), 400)
    if by_amount and amount < bond_math.MIN_INVESTMENT:
        return None, (jsonify({"error": f"El monto mínimo de compra es ${bond_math.MIN_INVESTMENT}"}), 400)

    if asset_type == "bono" and symbol not in {b["symbol"] for b in list_bonds()}:
        return None, (jsonify({"error": "Bono no disponible"}), 404)

    # Cada tipo de activo es una seccion del modulo: comprar bonos pide "trading.bono".
    if not has_permission(g.current_user, f"trading.{asset_type}"):
        return None, (jsonify({"error": "Permiso denegado"}), 403)

    reinvest = body.get("reinvest") or "none"
    if reinvest not in bond_engine.REINVEST_MODES:
        return None, (jsonify({"error": "Reinversión inválida"}), 400)

    return {"symbol": symbol, "quantity": None if by_amount else quantity, "amount_mxn": amount if by_amount else None,
            "asset_type": asset_type, "name": name, "reinvest": reinvest}, None


def _suitability_gate(username, order, ack, price_data=None, fx_rate=None, bond=None):
    """(excepcion pendiente, respuesta de error): la idoneidad de la compra antes de ejecutarla (RF-07).

    Un bloqueo corta siempre y queda en la bitacora; una advertencia corta salvo que venga la aceptacion del cliente con su
    justificacion, y entonces devuelve la excepcion para registrarla en la misma transaccion que la compra.
    """
    resultado, metodologia_id = suitability.evaluate_purchase(username, order, price_data, fx_rate, bond)
    if resultado["bloqueado"]:
        audit.record_action("idoneidad_bloqueo", "idoneidad", order["symbol"], username,
                            {"hallazgos": [h["codigo"] for h in resultado["bloqueos"]], "monto_mxn": resultado["monto_mxn"]})
        return None, (jsonify({"error": "Compra bloqueada por idoneidad: " + "; ".join(h["mensaje"] for h in resultado["bloqueos"]),
                               "suitability": resultado}), 403)
    if not resultado["requiere_excepcion"]:
        return None, None
    if not suitability.valid_ack(ack):
        return None, (jsonify({"error": "La compra tiene advertencias de idoneidad: confirma con una justificación y la aceptación del cliente",
                               "requires_ack": True, "suitability": resultado}), 409)
    return {"resultado": resultado, "metodologia_id": metodologia_id, "ack": ack}, None


def _record_exception(username, order, pending):
    if pending:
        suitability.record_exception(username, order, pending["resultado"], pending["metodologia_id"], pending["ack"])


@trading_bp.route("/suitability", methods=["POST"])
@require_auth
@require_permission("trading")
def check_suitability():
    """Idoneidad de una compra, sin ejecutarla: lo que el cliente ve antes de confirmar."""
    order, error = _validate_order(request.get_json(silent=True) or {}, "buy")
    if error:
        return error
    username, error = acting_username()
    if error:
        return error
    bond = next((b for b in list_bonds() if b["symbol"] == order["symbol"]), None) if order["asset_type"] == "bono" else None
    price_data = fx_rate = None
    if bond is None:
        try:
            price_data = get_current_price(order["symbol"], order["asset_type"])
            fx_rate = get_fx_to_mxn(price_data["currency"])
        except Exception:
            return jsonify({"error": "No se pudo obtener el precio actual"}), 502
    resultado, _ = suitability.evaluate_purchase(username, order, price_data, fx_rate, bond)
    return jsonify(resultado)


@trading_bp.route("/buy", methods=["POST"])
@require_auth
@require_permission("trading")
def buy_asset():
    order, error = _validate_order(request.get_json(silent=True) or {}, "buy")
    if error:
        return error
    audit.record_admin_trade(request.path.rsplit("/", 1)[-1], order)

    username, error = acting_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username, activa=True, principal_si_falta=True)
    if error:
        return error
    bond_engine.process_due_events(username)
    ack = (request.get_json(silent=True) or {}).get("suitability_ack")

    if order["asset_type"] == "bono":
        bond = next(b for b in list_bonds() if b["symbol"] == order["symbol"])
        excepcion, error = _suitability_gate(username, order, ack, bond=bond)
        if error:
            return error
        with c.transaction():  # la orden y su excepcion de idoneidad se guardan juntas o ninguna
            pending = bond_engine.schedule_purchase(username, bond, order["name"], order["amount_mxn"], order["reinvest"],
                                                    cuenta["id"])
            _record_exception(username, order, excepcion)
        return jsonify({
            "message": (
                f"Orden registrada para la subasta del {pending['scheduled_date']} (se liquida el jueves de esa semana o el día hábil que lo sustituya). "
                f"Ten el dinero en tu cuenta ese día; puedes cancelarla hasta el día anterior"
            ),
            "order": pending,
        })

    try:
        price_data = get_current_price(order["symbol"], order["asset_type"])
        fx_rate = get_fx_to_mxn(price_data["currency"])
    except Exception:
        return jsonify({"error": "No se pudo obtener el precio actual"}), 502

    if not catalogos_repo.moneda_habilitada(price_data["currency"]):
        return jsonify({"error": f"La moneda {price_data['currency']} no está habilitada en el catálogo de monedas"}), 400
    excepcion, error = _suitability_gate(username, order, ack, price_data=price_data, fx_rate=fx_rate)
    if error:
        return error
    with pf_repo.portfolio_tx(username, cuenta["id"]) as session:
        transaction, err = stock_engine.buy(
            session.portfolio, order["symbol"], order["name"], order["quantity"],
            price_data["price"], price_data["currency"], fx_rate,
        )
        if err:
            return jsonify({"error": err}), 400
        session.events.append(transaction)
        _record_exception(username, order, excepcion)
        cash = session.portfolio["cash"]
    return jsonify({"message": "Compra realizada", "cash": cash, "transaction": transaction})


@trading_bp.route("/sell", methods=["POST"])
@require_auth
@require_permission("trading")
def sell_asset():
    order, error = _validate_order(request.get_json(silent=True) or {}, "sell")
    if error:
        return error
    audit.record_admin_trade(request.path.rsplit("/", 1)[-1], order)

    username, error = acting_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username, activa=True, principal_si_falta=True)
    if error:
        return error
    bond_engine.process_due_events(username)

    if order["asset_type"] == "bono":
        # Se vende a precio de mercado: sin la tasa de hoy no hay precio justo.
        try:
            curve = get_bond_curve()
        except Exception:
            return jsonify({"error": "No se pudo obtener la tasa de mercado para valuar la venta"}), 502
        with pf_repo.portfolio_tx(username, cuenta["id"]) as session:
            proceeds, pnl, events, err = bond_engine.sell_bond_lots(
                session.portfolio, order["symbol"], order["quantity"], curve
            )
            if err:
                return jsonify({"error": err}), 400
            session.events.extend(events)
            cash = session.portfolio["cash"]
        return jsonify({
            "message": "Venta realizada a precio de mercado",
            "cash": cash,
            "proceeds": proceeds,
            "realized_pnl_mxn": pnl,
        })

    holding = stock_engine.find_holding(pf_repo.get_portfolio(username, cuenta["id"]), order["symbol"])
    if not holding or holding["quantity"] < order["quantity"]:
        return jsonify({"error": f"No tienes suficiente cantidad para vender en «{cuenta['nombre']}»"}), 400

    try:
        price_data = get_current_price(order["symbol"], order["asset_type"])
        fx_rate = get_fx_to_mxn(price_data["currency"])
    except Exception:
        return jsonify({"error": "No se pudo obtener el precio actual"}), 502

    with pf_repo.portfolio_tx(username, cuenta["id"]) as session:  # la cartera se vuelve a leer ya con el cliente bloqueado
        transaction, err = stock_engine.sell(
            session.portfolio, order["symbol"], order["quantity"],
            price_data["price"], price_data["currency"], fx_rate,
        )
        if err:
            return jsonify({"error": err}), 400
        session.events.append(transaction)
        cash = session.portfolio["cash"]
    return jsonify({"message": "Venta realizada", "cash": cash, "transaction": transaction})


@trading_bp.route("/lots/<lot_id>/reinvest", methods=["POST"])
@require_auth
@require_permission("trading.bono")
def set_lot_reinvest(lot_id):
    """Que pasa con un lote de bonos al vencer: no reinvertir, reinvertir capital y ganancia, o la misma cantidad."""
    mode = (request.get_json(silent=True) or {}).get("mode")
    if mode not in bond_engine.REINVEST_MODES:
        return jsonify({"error": "Reinversión inválida"}), 400
    username, error = acting_username()
    if error:
        return error
    account_id = pf_repo.lot_account(username, lot_id)
    if account_id is None:
        return jsonify({"error": "El lote no existe"}), 400
    with pf_repo.portfolio_tx(username, account_id) as session:
        error = bond_engine.set_lot_reinvest(session.portfolio, lot_id, mode)
        if error:
            return jsonify({"error": error}), 400
    return jsonify({"lot_id": lot_id, "mode": mode})


@trading_bp.route("/bonds/<symbol>/quote", methods=["GET"])
@require_auth
@require_permission("trading.bono")
def quote_bond_sale(symbol):
    """Lo que se recibiria hoy por vender `quantity` titulos, antes de confirmar la venta."""
    quantity = request.args.get("quantity", type=float)
    if not quantity or quantity <= 0:
        return jsonify({"error": "Cantidad inválida"}), 400
    username, error = acting_username()
    if error:
        return error
    cuenta, error = cuenta_de_la_peticion(username, principal_si_falta=True)
    if error:
        return error
    bond_engine.process_due_events(username)
    portfolio = pf_repo.get_portfolio(username, cuenta["id"])
    sellable = sum(h["quantity"] for h in bond_engine.sellable_lots(portfolio, symbol.upper()))
    try:
        proceeds, pnl, error = bond_engine.quote_sale(portfolio, symbol.upper(), quantity, get_bond_curve())
    except Exception:
        return jsonify({"error": "No se pudo obtener la tasa de mercado para valuar la venta"}), 502
    return jsonify({"proceeds": proceeds, "realized_pnl_mxn": pnl, "sellable": sellable, "error": error})
