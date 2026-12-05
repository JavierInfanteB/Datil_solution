"""Portafolios de cada cliente (RF-01): consultarlos, abrirlos, renombrarlos, cerrarlos y pasar dinero entre ellos.

Quien: el cliente los suyos y el admin los del cliente que indique (`client`), igual que al operar. El consultor solo los
consulta (los de sus clientes asignados). Cada cambio queda en la bitacora con el antes y el despues.

`cuenta_de_la_peticion` es el unico lugar donde se decide que portafolio pide una peticion (`account` en la URL o en el
cuerpo): el resto de la API lo usa para operar, consultar, cortar o medir el rendimiento de un portafolio.
"""
from decimal import Decimal, InvalidOperation

from flask import Blueprint, g, jsonify, request

from db import connection as c
from db import portafolios as repo
from db import portfolio as pf_repo
from utils import audit, portafolios
from utils.decorators import acting_username, require_auth, require_permission, viewed_username

portafolios_bp = Blueprint("portafolios", __name__, url_prefix="/api/portfolios")

MAX_OBJETIVO = 200  # cuentas.objetivo es VARCHAR(200)
MAX_MONTO = Decimal("1e15")


def _no_existe():
    return jsonify({"error": "El portafolio no existe"}), 404


def cliente_y_portafolio(quien, **opciones):
    """(cliente, portafolio pedido, respuesta de error) de una peticion. `quien` resuelve el cliente (acting_username para
    operar, viewed_username para consultar) y `opciones` van a cuenta_de_la_peticion."""
    username, error = quien()
    if error:
        return None, None, error
    cuenta, error = cuenta_de_la_peticion(username, **opciones)
    return username, cuenta, error


def cuenta_de_la_peticion(username, activa=False, principal_si_falta=False):
    """(portafolio, respuesta de error) del parametro `account` para el cliente `username`.

    Sin `account`: el Principal si `principal_si_falta`, si no None (el total). Un portafolio de otra persona no existe
    para quien pregunta (404); uno cerrado no opera (409 si `activa`)."""
    crudo = _account_pedido()
    if crudo is None and not principal_si_falta:
        return None, None
    usuario = pf_repo.get_user_row(username)
    if usuario is None or usuario["rol"] != "usuario":
        return None, (jsonify({"error": "Solo los clientes tienen portafolios"}), 403)
    if crudo is None:
        return repo.principal(usuario["id"]), None
    if isinstance(crudo, bool) or not str(crudo).isdigit():
        return None, (jsonify({"error": "Portafolio inválido"}), 400)
    return _activa_si_se_pide(repo.uno(usuario["id"], int(crudo)), activa)


def _account_pedido():
    """El `account` de la URL o del cuerpo; None si no viene o viene vacio."""
    crudo = request.args.get("account")
    if crudo is None:
        crudo = (request.get_json(silent=True) or {}).get("account")
    return None if crudo in (None, "") else crudo


def _activa_si_se_pide(cuenta, activa):
    """(portafolio, error): 404 si no es del cliente; 409 si esta cerrado y se pidio uno activo."""
    if cuenta is None:
        return None, _no_existe()
    if activa and cuenta["estado"] != "activa":
        return None, (jsonify({"error": f"El portafolio «{cuenta['nombre']}» está cerrado"}), 409)
    return cuenta, None


def _cliente_que_opera():
    """(usuario del cliente, error): el cliente opera los suyos y el admin los de un cliente; nadie mas."""
    username, error = acting_username()
    if error:
        return None, error
    usuario = pf_repo.get_user_row(username)
    if usuario is None or usuario["rol"] != "usuario":
        return None, (jsonify({"error": "Solo los clientes tienen portafolios"}), 403)
    return dict(usuario, username=username), None


def _texto_opcional(cuerpo, llave, maximo):
    """(valor limpio o None, error): un texto opcional del cuerpo."""
    valor = cuerpo.get(llave)
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None, None
    if not isinstance(valor, str) or len(valor.strip()) > maximo:
        return None, f"El campo {llave} admite hasta {maximo} caracteres"
    return valor.strip(), None


def _datos(cuerpo, actual=None):
    """(nombre, objetivo, error) del cuerpo; en una edicion lo que no venga se conserva."""
    nombre = portafolios.nombre_valido(cuerpo["name"]) if "name" in cuerpo or actual is None else actual["nombre"]
    if nombre is None:
        return None, None, f"El nombre es obligatorio y admite hasta {portafolios.MAX_NOMBRE} caracteres"
    objetivo, error = _texto_opcional(cuerpo, "objective", MAX_OBJETIVO) if "objective" in cuerpo or actual is None \
        else (actual["objetivo"], None)
    return nombre, objetivo, error


@portafolios_bp.route("", methods=["GET"])
@require_auth
def listar():
    username, error = viewed_username()
    if error:
        return error
    usuario = pf_repo.get_user_row(username)
    return jsonify({"portfolios": [repo.publico(k) for k in repo.de_cliente(usuario["id"])]})


@portafolios_bp.route("", methods=["POST"])
@require_auth
@require_permission("portfolio")
def abrir():
    cliente, error = _cliente_que_opera()
    if error:
        return error
    nombre, objetivo, invalido = _datos(request.get_json(silent=True) or {})
    if invalido:
        return jsonify({"error": invalido}), 400
    try:
        cuenta = repo.abrir(cliente["id"], nombre, objetivo, g.current_user["id"])
    except repo.NombreRepetido:
        return jsonify({"error": f"Ya tienes un portafolio llamado «{nombre}»"}), 409
    audit.record_action("portafolio_abrir", "cuentas", cuenta["id"], cliente["username"], {"nombre": nombre, "objetivo": objetivo})
    return jsonify(repo.publico(cuenta)), 201


def _cuenta_propia(cuenta_id):
    """(cliente, portafolio activo, error) para cambiar un portafolio por su id en la ruta."""
    cliente, error = _cliente_que_opera()
    if error:
        return None, None, error
    cuenta, error = _activa_si_se_pide(repo.uno(cliente["id"], cuenta_id), activa=True)
    return (None, None, error) if error else (cliente, cuenta, None)


@portafolios_bp.route("/<int:cuenta_id>", methods=["PATCH"])
@require_auth
@require_permission("portfolio")
def editar(cuenta_id):
    cliente, cuenta, error = _cuenta_propia(cuenta_id)
    if error:
        return error
    nombre, objetivo, invalido = _datos(request.get_json(silent=True) or {}, cuenta)
    if invalido:
        return jsonify({"error": invalido}), 400
    try:
        nueva = repo.editar(cuenta, nombre, objetivo)
    except repo.NombreRepetido:
        return jsonify({"error": f"Ya tienes un portafolio llamado «{nombre}»"}), 409
    audit.record_action("portafolio_editar", "cuentas", cuenta_id, cliente["username"], {"nombre": nombre, "objetivo": objetivo},
                        before={"nombre": cuenta["nombre"], "objetivo": cuenta["objetivo"]})
    return jsonify(repo.publico(nueva))


@portafolios_bp.route("/<int:cuenta_id>/close", methods=["POST"])
@require_auth
@require_permission("portfolio")
def cerrar(cuenta_id):
    cliente, cuenta, error = _cuenta_propia(cuenta_id)
    if error:
        return error
    if cuenta["principal"]:
        return jsonify({"error": "El portafolio Principal no se cierra"}), 400
    with c.transaction():  # nada entra al portafolio entre revisar que esta vacio y cerrarlo
        repo.bloquear_cliente(cliente["id"])
        cuenta = repo.uno(cliente["id"], cuenta_id)
        acciones, lotes, ordenes = repo.contenido(cuenta_id)
        if cuenta["efectivo_mxn"] != 0 or acciones or lotes or ordenes:
            return jsonify({"error": "Solo se cierra un portafolio vacío: sin efectivo, posiciones ni órdenes pendientes. "
                                     "Traspasa el efectivo y vende o espera lo que tenga."}), 409
        cerrada = repo.cerrar(cuenta)
    audit.record_action("portafolio_cerrar", "cuentas", cuenta_id, cliente["username"], {"estado": "cerrada"},
                        before={"estado": "activa"})
    return jsonify(repo.publico(cerrada))


def _monto(valor):
    """Decimal positivo con hasta dos decimales, o None."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    try:
        monto = Decimal(str(valor))
    except InvalidOperation:
        return None
    if monto <= 0 or monto >= MAX_MONTO or monto != monto.quantize(Decimal("0.01")):
        return None
    return monto


def _pedido_de_traspaso(cuerpo):
    """(origen, destino, monto, error) del cuerpo: dos ids de portafolio distintos y un monto valido."""
    monto = _monto(cuerpo.get("amount_mxn"))
    origen_id, destino_id = cuerpo.get("from_account"), cuerpo.get("to_account")
    if monto is None or not all(isinstance(x, int) and not isinstance(x, bool) for x in (origen_id, destino_id)):
        return None, None, None, (jsonify({"error": "Indica el portafolio de origen, el de destino y un monto mayor que 0 "
                                                    "con hasta dos decimales"}), 400)
    if origen_id == destino_id:
        return None, None, None, (jsonify({"error": "El origen y el destino deben ser portafolios distintos"}), 400)
    return origen_id, destino_id, monto, None


def _traspaso_imposible(origen, destino, monto):
    """Respuesta de error si el traspaso no se puede hacer (otro cliente, sin pasar por el Principal, cerrado o sin saldo), o None.

    El Principal es la cuenta general del cliente: ahi llegan los depositos y de ahi se reparte a los demas portafolios.
    """
    if origen is None or destino is None:
        return _no_existe()
    if not (origen["principal"] or destino["principal"]):
        return jsonify({"error": f"El efectivo se reparte desde el Principal: regresa el dinero de «{origen['nombre']}» al Principal"
                                 f" y de ahí pásalo a «{destino['nombre']}»"}), 409
    cerrada = next((k for k in (origen, destino) if k["estado"] != "activa"), None)
    if cerrada:
        return jsonify({"error": f"El portafolio «{cerrada['nombre']}» está cerrado"}), 409
    if origen["efectivo_mxn"] < monto:
        return jsonify({"error": f"«{origen['nombre']}» solo tiene ${origen['efectivo_mxn']:,.2f} en efectivo"}), 409
    return None


@portafolios_bp.route("/transfer", methods=["POST"])
@require_auth
@require_permission("portfolio")
def traspasar():
    """Pasa efectivo de un portafolio a otro del mismo cliente; el total del cliente no cambia."""
    cliente, error = _cliente_que_opera()
    if error:
        return error
    origen_id, destino_id, monto, error = _pedido_de_traspaso(request.get_json(silent=True) or {})
    if error:
        return error

    with c.transaction():  # el saldo que se revisa es el que se mueve: el cliente queda bloqueado hasta guardar
        repo.bloquear_cliente(cliente["id"])
        origen, destino = repo.uno(cliente["id"], origen_id), repo.uno(cliente["id"], destino_id)
        error = _traspaso_imposible(origen, destino, monto)
        if error:
            return error
        repo.traspasar(cliente["id"], origen_id, destino_id, monto, g.current_user["id"])
    audit.record_action("portafolio_traspaso", "cuentas", origen_id, cliente["username"],
                        {"de": origen["nombre"], "a": destino["nombre"], "monto_mxn": float(monto)})
    return jsonify({"amount_mxn": float(monto), "from": repo.publico(repo.uno(cliente["id"], origen_id)),
                    "to": repo.publico(repo.uno(cliente["id"], destino_id))})
