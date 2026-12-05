"""Metodologias, cortes de valoracion, serie de patrimonio y flujos externos en PostgreSQL (RF-04, RF-05, RF-12).

Los cortes son de solo insercion: guardar uno nuevo con la misma fecha y metodologia no pisa el anterior, devuelve None.
Cada corte se desglosa por portafolio (cortes_valoracion_cuentas) y cada posicion dice de que portafolio es; con eso el
rendimiento y la comparacion de periodos se pueden pedir de un portafolio (`cuenta_id`) ademas del cliente completo.
"""
from db import connection as c


def metodologia_vigente(clave):
    return c.fetch_one(
        "SELECT id, clave, version, descripcion, parametros FROM metodologias WHERE clave = %s AND vigente_hasta IS NULL", (clave,))


def guardar_corte(usuario, corte, metodologia_id, generado_por):
    """Inserta el corte con su detalle y actualiza la serie diaria; devuelve su id, o None si ya existia ese corte."""
    with c.transaction():
        nuevo = c.fetch_one(
            "INSERT INTO cortes_valoracion (usuario_id, fecha_corte, metodologia_id, patrimonio_mxn, efectivo_mxn, invertido_mxn,"
            " calidad, nota, generado_por) VALUES ((SELECT id FROM usuarios WHERE usuario = %s), %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (usuario_id, fecha_corte, metodologia_id) DO NOTHING RETURNING id, usuario_id",
            (usuario, corte["fecha_corte"], metodologia_id, corte["patrimonio_mxn"], corte["efectivo_mxn"], corte["invertido_mxn"],
             corte["calidad"], corte["nota"], generado_por))
        if nuevo is None:
            return None
        for p in corte.get("portafolios", []):
            c.execute(
                "INSERT INTO cortes_valoracion_cuentas (corte_id, usuario_id, cuenta_id, patrimonio_mxn, efectivo_mxn, invertido_mxn)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (nuevo["id"], nuevo["usuario_id"], p["cuenta_id"], p["patrimonio_mxn"], p["efectivo_mxn"], p["invertido_mxn"]))
        for p in corte["posiciones"]:  # sin portafolio, la base la pone en el Principal del cliente
            c.execute(
                "INSERT INTO cortes_valoracion_posiciones (corte_id, cuenta_id, simbolo, tipo, cantidad, precio, moneda, tipo_cambio,"
                " valor_mxn, fuente_precio, base_valuacion) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (nuevo["id"], p.get("cuenta_id"), p["simbolo"], p["tipo"], p["cantidad"], p["precio"], p["moneda"], p["tipo_cambio"],
                 p["valor_mxn"], p["fuente_precio"], p["base_valuacion"]))
        c.execute(
            "INSERT INTO historial_patrimonio (usuario_id, fecha, patrimonio_mxn, efectivo_mxn, invertido_mxn, corte_id)"
            " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (usuario_id, fecha) DO UPDATE SET patrimonio_mxn = EXCLUDED.patrimonio_mxn,"
            " efectivo_mxn = EXCLUDED.efectivo_mxn, invertido_mxn = EXCLUDED.invertido_mxn, corte_id = EXCLUDED.corte_id",
            (nuevo["usuario_id"], corte["fecha_corte"], corte["patrimonio_mxn"], corte["efectivo_mxn"], corte["invertido_mxn"], nuevo["id"]))
        return nuevo["id"]


CORTE_SQL = (
    "SELECT k.id, k.fecha_corte, k.generado_en, k.patrimonio_mxn, k.efectivo_mxn, k.invertido_mxn, k.calidad, k.nota,"
    " m.clave AS metodologia_clave, m.version AS metodologia_version"
    " FROM cortes_valoracion k JOIN metodologias m ON m.id = k.metodologia_id JOIN usuarios u ON u.id = k.usuario_id"
    " WHERE u.usuario = %s")


def listar_cortes(usuario):
    return c.fetch_all(CORTE_SQL + " ORDER BY k.fecha_corte DESC, k.id DESC", (usuario,))


def ultimo_corte(usuario):
    """Fecha, momento y calidad del corte de valoracion mas reciente del cliente; None si no tiene."""
    return c.fetch_one(
        "SELECT k.fecha_corte, k.generado_en, k.calidad FROM cortes_valoracion k JOIN usuarios u ON u.id = k.usuario_id"
        " WHERE u.usuario = %s ORDER BY k.fecha_corte DESC, k.id DESC LIMIT 1", (usuario,))


def leer_corte(usuario, corte_id):
    """El corte de ese cliente con su desglose por portafolio y sus posiciones; None si no existe o es de otro cliente."""
    corte = c.fetch_one(CORTE_SQL + " AND k.id = %s", (usuario, corte_id))
    if corte is None:
        return None
    corte["portafolios"] = c.fetch_all(
        "SELECT kc.cuenta_id, q.nombre, kc.patrimonio_mxn, kc.efectivo_mxn, kc.invertido_mxn FROM cortes_valoracion_cuentas kc"
        " JOIN cuentas q ON q.id = kc.cuenta_id WHERE kc.corte_id = %s ORDER BY q.principal DESC, q.id", (corte_id,))
    corte["posiciones"] = c.fetch_all(
        "SELECT p.simbolo, p.tipo, p.cantidad, p.precio, p.moneda, p.tipo_cambio, p.valor_mxn, p.fuente_precio, p.momento_precio,"
        " p.base_valuacion, p.cuenta_id, q.nombre AS portafolio FROM cortes_valoracion_posiciones p JOIN cuentas q ON q.id = p.cuenta_id"
        " WHERE p.corte_id = %s ORDER BY p.id", (corte_id,))
    return corte


def serie_patrimonio(usuario, cuenta_id=None):
    """{fecha: patrimonio de cierre en pesos} de la serie diaria del cliente, o de un portafolio (su ultimo corte de cada dia)."""
    if cuenta_id is not None:
        filas = c.fetch_all(
            "SELECT DISTINCT ON (k.fecha_corte) k.fecha_corte AS fecha, kc.patrimonio_mxn FROM cortes_valoracion_cuentas kc"
            " JOIN cortes_valoracion k ON k.id = kc.corte_id WHERE kc.cuenta_id = %s ORDER BY k.fecha_corte, k.id DESC", (cuenta_id,))
        return {f["fecha"]: f["patrimonio_mxn"] for f in filas}
    filas = c.fetch_all(
        "SELECT h.fecha, h.patrimonio_mxn FROM historial_patrimonio h JOIN usuarios u ON u.id = h.usuario_id WHERE u.usuario = %s",
        (usuario,))
    return {f["fecha"]: f["patrimonio_mxn"] for f in filas}


def flujos_externos(usuario, cuenta_id=None):
    """[(fecha UTC, monto)] de depositos (+) y retiros (-): el dinero que entra o sale de la cartera por decision del cliente.
    De un portafolio tambien cuentan los traspasos (para el cliente completo se anulan entre si)."""
    tipos, cond, args = "('deposito', 'retiro')", "", (usuario,)
    if cuenta_id is not None:
        tipos, cond, args = "('deposito', 'retiro', 'traspaso')", " AND m.cuenta_id = %s", (usuario, cuenta_id)
    filas = c.fetch_all(
        "SELECT (m.fecha_hora AT TIME ZONE 'UTC')::date AS fecha, m.monto_mxn FROM movimientos_efectivo m"
        f" JOIN usuarios u ON u.id = m.usuario_id WHERE u.usuario = %s AND m.tipo IN {tipos}{cond} ORDER BY m.fecha_hora", args)
    return [(f["fecha"], f["monto_mxn"]) for f in filas]


# ---------------------------------------------------------------- comparacion de periodos (RF-10)
# Los periodos son (desde, hasta]: igual que los flujos del rendimiento, el dia inicial ya esta en su valor inicial.


def _de_portafolio(alias, cuenta_id):
    """Condicion y parametros extra para limitar una consulta a un portafolio (nada si es el cliente completo)."""
    return (f" AND {alias}.cuenta_id = %s", (cuenta_id,)) if cuenta_id is not None else ("", ())


def movimientos_periodo(usuario, desde, hasta, cuenta_id=None):
    """{tipo: {"n", "monto"}} de depositos, retiros, cupones y vencimientos (monto con signo: el retiro resta); de un
    portafolio tambien sus traspasos."""
    cond, extra = _de_portafolio("m", cuenta_id)
    tipos = "'deposito','retiro','cupon','vencimiento'" + (",'traspaso'" if cuenta_id is not None else "")
    filas = c.fetch_all(
        "SELECT m.tipo, COUNT(*) AS n, SUM(m.monto_mxn) AS monto FROM movimientos_efectivo m JOIN usuarios u ON u.id = m.usuario_id"
        f" WHERE u.usuario = %s AND m.tipo IN ({tipos}){cond}"
        " AND (m.fecha_hora AT TIME ZONE 'UTC')::date > %s AND (m.fecha_hora AT TIME ZONE 'UTC')::date <= %s GROUP BY m.tipo",
        (usuario, *extra, desde, hasta))
    return {f["tipo"]: {"n": f["n"], "monto": f["monto"]} for f in filas}


def operaciones_periodo(usuario, desde, hasta, cuenta_id=None):
    """{lado: {"n", "total"}} de las compras y ventas del periodo."""
    cond, extra = _de_portafolio("t", cuenta_id)
    filas = c.fetch_all(
        "SELECT t.lado, COUNT(*) AS n, SUM(t.total_mxn) AS total FROM transacciones t JOIN usuarios u ON u.id = t.usuario_id"
        f" WHERE u.usuario = %s{cond} AND (t.fecha_hora AT TIME ZONE 'UTC')::date > %s AND (t.fecha_hora AT TIME ZONE 'UTC')::date <= %s"
        " GROUP BY t.lado", (usuario, *extra, desde, hasta))
    return {f["lado"]: {"n": f["n"], "total": f["total"]} for f in filas}


def cartera_a_fecha(usuario, hasta, cuenta_id=None):
    """{"fecha_corte", "posiciones"} del ultimo corte de valoracion hasta esa fecha; sin corte, fecha_corte None."""
    corte = c.fetch_one(
        "SELECT k.id, k.fecha_corte FROM cortes_valoracion k JOIN usuarios u ON u.id = k.usuario_id"
        " WHERE u.usuario = %s AND k.fecha_corte <= %s ORDER BY k.fecha_corte DESC, k.id DESC LIMIT 1", (usuario, hasta))
    if corte is None:
        return {"fecha_corte": None, "posiciones": []}
    cond, extra = _de_portafolio("p", cuenta_id)
    posiciones = c.fetch_all("SELECT p.simbolo, p.tipo, p.cantidad, p.valor_mxn FROM cortes_valoracion_posiciones p"
                             f" WHERE p.corte_id = %s{cond} ORDER BY p.id", (corte["id"], *extra))
    return {"fecha_corte": corte["fecha_corte"], "posiciones": posiciones}
