"""Cargas de datos en PostgreSQL (RF-02): comprobar contra la base, aplicar todo o nada y dejar el registro de la carga.

`preparar_*` solo lee: devuelve los errores que solo la base puede ver (la serie o el cliente no existen, el saldo no
alcanza, el dato ya estaba con otro valor) y las filas que de verdad hay que escribir; lo que ya estaba igual se descarta
como duplicado. `aplicar_*` escribe y se llama dentro de una transaccion junto con `registrar`.
"""
from decimal import Decimal

from psycopg.types.json import Jsonb

from db import connection as c

SIETE_DECIMALES = Decimal("0.0000001")


def _error(fila, campo, mensaje):
    return {"fila": fila, "campo": campo, "mensaje": mensaje}


# --------------------------------------------------------------------------------- registro

CARGA_SQL = (
    "SELECT k.id, k.tipo, k.formato, k.nombre_archivo, k.estado, k.filas_total, k.filas_aceptadas, k.filas_duplicadas,"
    " k.errores_total, k.creado_en, u.usuario AS enviado_por{errores} FROM cargas k LEFT JOIN usuarios u ON u.id = k.enviado_por")


def carga_procesada(tipo, hash_contenido):
    return c.fetch_one(CARGA_SQL.format(errores=", k.errores") + " WHERE k.tipo = %s AND k.hash_contenido = %s AND k.estado = 'procesada'",
                       (tipo, hash_contenido))


def registrar(tipo, formato, nombre_archivo, hash_contenido, estado, lectura_total, aceptadas, duplicadas, errores, errores_total, enviado_por):
    return c.fetch_one(
        "INSERT INTO cargas (tipo, formato, nombre_archivo, hash_contenido, estado, filas_total, filas_aceptadas, filas_duplicadas,"
        " errores_total, errores, enviado_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (tipo, formato, nombre_archivo, hash_contenido, estado, lectura_total, aceptadas, duplicadas, errores_total,
         Jsonb(errores), enviado_por))["id"]


def leer_carga(carga_id):
    return c.fetch_one(CARGA_SQL.format(errores=", k.errores") + " WHERE k.id = %s", (carga_id,))


def listar_cargas(limite=100):
    return c.fetch_all(CARGA_SQL.format(errores="") + " ORDER BY k.creado_en DESC, k.id DESC LIMIT %s", (limite,))


# --------------------------------------------------------------------------------- precios


def preparar_precios(filas):
    series = {(s["fuente"], s["codigo"]): s["id"] for s in c.fetch_all("SELECT id, fuente, codigo FROM series_mercado")}
    errores, candidatas = [], []
    for numero, fila in filas:
        serie_id = series.get((fila["fuente"], fila["codigo"]))
        if serie_id is None:
            errores.append(_error(numero, "codigo", f"La serie {fila['fuente']}/{fila['codigo']} no está registrada"))
        else:
            candidatas.append((numero, serie_id, fila["fecha"], fila["valor"].quantize(SIETE_DECIMALES)))
    existentes = {}
    if candidatas:
        existentes = {(e["serie_id"], e["fecha"]): e["valor"] for e in c.fetch_all(
            "SELECT d.serie_id, d.fecha, d.valor FROM datos_mercado d JOIN unnest(%s::int[], %s::date[]) AS k(serie_id, fecha)"
            " USING (serie_id, fecha)", ([x[1] for x in candidatas], [x[2] for x in candidatas]))}
    nuevas = []
    for numero, serie_id, fecha, valor in candidatas:
        previo = existentes.get((serie_id, fecha))
        if previo is None:
            nuevas.append({"serie_id": serie_id, "fecha": fecha, "valor": valor})
        elif previo != valor:
            errores.append(_error(numero, "valor", f"Ya existe un dato distinto para esa fecha ({previo}); no se sobrescribe"))
    return errores, nuevas


def aplicar_precios(nuevas, carga_id, enviado_por):
    return sum(c.execute("INSERT INTO datos_mercado (serie_id, fecha, valor) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                         (n["serie_id"], n["fecha"], n["valor"])) for n in nuevas)


# ----------------------------------------------------------------------------- movimientos


def _clientes(nombres):
    return {u["usuario"]: u for u in c.fetch_all(
        "SELECT id, usuario, efectivo_mxn FROM usuarios WHERE rol = 'usuario' AND usuario = ANY(%s)", (list(nombres),))}


def _portafolios(clientes):
    """{(usuario_id, nombre en minusculas): portafolio} de esos clientes, y {usuario_id: su Principal}."""
    filas = c.fetch_all("SELECT id, usuario_id, nombre, principal, estado, efectivo_mxn FROM cuentas WHERE usuario_id = ANY(%s)",
                        ([u["id"] for u in clientes.values()],))
    return ({(k["usuario_id"], k["nombre"].lower()): k for k in filas}, {k["usuario_id"]: k for k in filas if k["principal"]})


def _saldos_que_no_alcanzan(neto, cuentas, primer_retiro):
    """Un error por portafolio cuyo saldo no cubre el neto de la carga, en la fila de su primer retiro."""
    return [_error(primer_retiro[cuenta_id], "monto_mxn",
                   f"El saldo de «{cuentas[cuenta_id][1]['nombre']}» de {cuentas[cuenta_id][0]} no alcanza: "
                   f"tiene {cuentas[cuenta_id][1]['efectivo_mxn']} y el neto de la carga es {delta}")
            for cuenta_id, delta in neto.items() if cuentas[cuenta_id][1]["efectivo_mxn"] + delta < 0]


def _portafolio_de_fila(numero, f, usuario_id, por_nombre, principales):
    """(portafolio, error) de la fila: el que nombra (activo) o el Principal del cliente."""
    if not f.get("portafolio"):
        return principales[usuario_id], None
    cuenta = por_nombre.get((usuario_id, f["portafolio"].lower()))
    if cuenta is None or cuenta["estado"] != "activa":
        motivo = "no existe" if cuenta is None else "está cerrado"
        return None, _error(numero, "portafolio", f"El portafolio «{f['portafolio']}» de {f['usuario']} {motivo}")
    return cuenta, None


def _movimientos_previos(usuario_ids):
    """{(portafolio, fecha_hora, tipo, monto)} de los depositos y retiros que ya existen: lo repetido es duplicado."""
    return {(m["cuenta_id"], m["fecha_hora"], m["tipo"], m["monto"]) for m in c.fetch_all(
        "SELECT cuenta_id, fecha_hora, tipo, abs(monto_mxn) AS monto FROM movimientos_efectivo"
        " WHERE tipo IN ('deposito', 'retiro') AND usuario_id = ANY(%s)", (usuario_ids,))}


def preparar_movimientos(filas):
    clientes = _clientes({f["usuario"] for _, f in filas})
    errores = [_error(n, "usuario", f"El cliente {f['usuario']} no existe") for n, f in filas if f["usuario"] not in clientes]
    validas = [(n, f) for n, f in filas if f["usuario"] in clientes]
    por_nombre, principales = _portafolios(clientes)
    previos = _movimientos_previos([clientes[f["usuario"]]["id"] for _, f in validas])
    nuevas, neto, cuentas, primer_retiro = [], {}, {}, {}
    for numero, f in validas:
        usuario_id = clientes[f["usuario"]]["id"]
        cuenta, error = _portafolio_de_fila(numero, f, usuario_id, por_nombre, principales)
        if error:
            errores.append(error)
            continue
        if (cuenta["id"], f["fecha_hora"], f["tipo"], f["monto_mxn"]) in previos:
            continue
        nuevas.append({"usuario_id": usuario_id, "cuenta_id": cuenta["id"], "fecha_hora": f["fecha_hora"], "tipo": f["tipo"],
                       "monto_mxn": f["monto_mxn"], "nota": f.get("nota")})
        cuentas[cuenta["id"]] = (f["usuario"], cuenta)
        neto[cuenta["id"]] = neto.get(cuenta["id"], Decimal(0)) + (f["monto_mxn"] if f["tipo"] == "deposito" else -f["monto_mxn"])
        if f["tipo"] == "retiro":
            primer_retiro.setdefault(cuenta["id"], numero)
    return errores + _saldos_que_no_alcanzan(neto, cuentas, primer_retiro), nuevas


def aplicar_movimientos(nuevas, carga_id, enviado_por):
    # Depositos primero: un retiro no debe fallar porque en el archivo aparezca antes que el deposito que lo respalda.
    for m in sorted(nuevas, key=lambda m: (m["tipo"] != "deposito", m["fecha_hora"])):
        c.execute(
            "INSERT INTO movimientos_efectivo (usuario_id, cuenta_id, fecha_hora, tipo, monto_mxn, hecho_por, nota)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (m["usuario_id"], m["cuenta_id"], m["fecha_hora"], m["tipo"], m["monto_mxn"] if m["tipo"] == "deposito" else -m["monto_mxn"], enviado_por, m["nota"]))
    return len(nuevas)


# ------------------------------------------------------------------------------ posiciones


def preparar_posiciones(filas):
    clientes = _clientes({f["usuario"] for _, f in filas})
    acciones = {r["simbolo"] for r in c.fetch_all("SELECT simbolo FROM acciones_catalogo")}
    bonos = {r["simbolo"] for r in c.fetch_all("SELECT simbolo FROM instrumentos")}
    conocidos = {"accion": acciones, "bono": bonos}
    errores, nuevas = [], []
    for numero, f in filas:
        if f["usuario"] not in clientes:
            errores.append(_error(numero, "usuario", f"El cliente {f['usuario']} no existe"))
        elif f["simbolo"] not in conocidos[f["tipo"]]:
            errores.append(_error(numero, "simbolo", f"El símbolo {f['simbolo']} no está registrado como {f['tipo']}"))
        else:
            nuevas.append({**f, "usuario_id": clientes[f["usuario"]]["id"]})
    return errores, nuevas


def aplicar_posiciones(nuevas, carga_id, enviado_por):
    for p in nuevas:
        c.execute(
            "INSERT INTO posiciones_externas (carga_id, usuario_id, simbolo, tipo, cantidad, fecha_corte, costo_mxn)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (carga_id, p["usuario_id"], p["simbolo"], p["tipo"], p["cantidad"], p["fecha_corte"], p.get("costo_mxn")))
    return len(nuevas)


# --------------------------------------------------------------------------------- eventos


def preparar_eventos(filas):
    """El instrumento debe existir; un evento ya registrado igual es duplicado y uno con otro dato no se sobrescribe."""
    conocidos = {"accion": {r["simbolo"] for r in c.fetch_all("SELECT simbolo FROM acciones_catalogo")},
                 "bono": {r["simbolo"] for r in c.fetch_all("SELECT simbolo FROM instrumentos")}}
    existentes = {(e["simbolo"], e["evento"], e["fecha_ex"]): e for e in c.fetch_all(
        "SELECT simbolo, evento, fecha_ex, monto, moneda, factor, nota FROM eventos_corporativos WHERE simbolo = ANY(%s)",
        ([f["simbolo"] for _, f in filas],))}
    errores, nuevas = [], []
    for numero, f in filas:
        if f["simbolo"] not in conocidos[f["tipo"]]:
            errores.append(_error(numero, "simbolo", f"El símbolo {f['simbolo']} no está registrado como {f['tipo']}"))
            continue
        previo = existentes.get((f["simbolo"], f["evento"], f["fecha_ex"]))
        if previo is None:
            nuevas.append(f)
        elif any(previo[k] != f.get(k) for k in ("monto", "moneda", "factor", "nota")):
            errores.append(_error(numero, "evento", "Ya existe ese evento con otros datos; no se sobrescribe"))
    return errores, nuevas


def aplicar_eventos(nuevas, carga_id, enviado_por):
    return sum(c.execute(
        "INSERT INTO eventos_corporativos (carga_id, simbolo, tipo, evento, fecha_ex, monto, moneda, factor, nota)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (carga_id, e["simbolo"], e["tipo"], e["evento"], e["fecha_ex"], e.get("monto"), e.get("moneda"), e.get("factor"), e.get("nota")))
        for e in nuevas)


PREPARAR = {"precios": preparar_precios, "movimientos": preparar_movimientos, "posiciones": preparar_posiciones, "eventos": preparar_eventos}
APLICAR = {"precios": aplicar_precios, "movimientos": aplicar_movimientos, "posiciones": aplicar_posiciones, "eventos": aplicar_eventos}
