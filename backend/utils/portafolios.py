"""Varios portafolios por cliente: como se ven juntos (funciones puras, sin base de datos).

Cada portafolio se opera y se valua por separado; el total del cliente es la suma de sus portafolios. Una accion que
esta en dos portafolios es UNA posicion en el total (si no, la idoneidad y el riesgo verian dos posiciones chicas donde
hay una grande), y cada fila del total dice en que portafolios esta y cuanto vale en cada uno.
"""
MAX_NOMBRE = 60  # cuentas.nombre es VARCHAR(60)


def nombre_valido(nombre):
    """El nombre sin espacios sobrantes, o None si esta vacio, es demasiado largo o no es texto."""
    if not isinstance(nombre, str) or not nombre.strip() or len(nombre.strip()) > MAX_NOMBRE:
        return None
    return nombre.strip()


def _juntar(filas, llaves_de_accion, sumar):
    """Une las acciones con el mismo simbolo en la posicion de la primera; lo demas (lotes) queda igual y en su lugar."""
    juntas, por_simbolo = [], {}
    for fila in filas:
        if fila["type"] != "accion":
            juntas.append(fila)
        elif fila["symbol"] in por_simbolo:
            por_simbolo[fila["symbol"]].append(fila)
        else:
            por_simbolo[fila["symbol"]] = [fila]
            juntas.append(fila["symbol"])
    return [sumar(por_simbolo[f]) if isinstance(f, str) else llaves_de_accion(f) for f in juntas]


def _promedio(partes, llave):
    cantidad = sum(p["quantity"] for p in partes)
    if not cantidad or any(p.get(llave) is None for p in partes):
        return None
    return round(sum(p[llave] * p["quantity"] for p in partes) / cantidad, 6)


def _suma(partes, llave, decimales=2):
    valores = [p.get(llave) for p in partes]
    return None if any(v is None for v in valores) else round(sum(valores), decimales)


def combinar_acciones(posiciones):
    """Posiciones de varios portafolios (forma del motor) -> una por accion: cantidad y costo sumados, costo promedio
    ponderado por cantidad. Los lotes de bonos no se juntan: cada uno tiene su tasa y su vencimiento."""
    def sumar(partes):
        return {**partes[0], "quantity": round(sum(p["quantity"] for p in partes), 6), "avg_cost": _promedio(partes, "avg_cost"),
                "cost_basis_mxn": _suma(partes, "cost_basis_mxn"), "cost_estimated": any(p.get("cost_estimated") for p in partes)}
    return _juntar(posiciones, dict, sumar)


def combinar_filas(filas_por_portafolio):
    """[(id del portafolio, filas valuadas)] -> filas del total. Cada fila lleva `accounts`: en que portafolios esta,
    con su cantidad y su valor. Si una parte no tiene precio, el total de esa accion tampoco tiene valor."""
    etiquetadas = [{**f, "accounts": [{"account_id": cuenta, "quantity": f["quantity"], "value": f.get("value")}]}
                   for cuenta, filas in filas_por_portafolio for f in filas]

    def sumar(partes):
        valor, costo, ganancia = _suma(partes, "value"), _suma(partes, "cost"), _suma(partes, "gain_mxn")
        return {**partes[0], "quantity": round(sum(p["quantity"] for p in partes), 6), "value": valor,
                "value_native": _suma(partes, "value_native"), "cost": costo, "gain_mxn": ganancia,
                "gain_percent": round(ganancia / costo * 100, 2) if ganancia is not None and costo else None,
                "avg_cost": _promedio(partes, "avg_cost"), "cost_estimated": any(p.get("cost_estimated") for p in partes),
                "accounts": [a for p in partes for a in p["accounts"]]}
    return _juntar(etiquetadas, dict, sumar)


def resumen(portafolios):
    """[(cuenta, vista valuada)] -> lo que se muestra de cada portafolio en el total, con su peso en el patrimonio."""
    total = sum(v["portfolio_total"] for _, v in portafolios)
    return [{"id": c["id"], "name": c["nombre"], "objective": c.get("objetivo"), "principal": c["principal"], "status": c["estado"],
             "cash": v["cash"], "invested_total": v["invested_total"], "portfolio_total": v["portfolio_total"],
             "holdings_count": v["holdings_count"], "incomplete": v["incomplete"],
             "weight_percent": round(v["portfolio_total"] / total * 100, 2) if total else None}
            for c, v in portafolios]
