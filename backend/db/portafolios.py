"""Portafolios (cuentas de inversion) de cada cliente en PostgreSQL: alta, nombre, cierre y traspasos (RF-01).

La base pone las reglas que no deben depender de la aplicacion (ver la migracion 250): el Principal nace con el cliente,
el saldo de cada portafolio lo mueve solo el libro de efectivo, un portafolio no queda en negativo, uno cerrado no recibe
nada y un traspaso son dos movimientos del mismo cliente que suman cero. Aqui solo se leen y se piden esos cambios.
"""
import uuid

import psycopg

from db import connection as c
from db.connection import as_float, iso

CAMPOS = ("c.id, c.usuario_id, c.nombre, c.objetivo, c.principal, c.estado, c.efectivo_mxn, c.moneda_base, c.abierta_en, "
          "c.cerrada_en")


class NombreRepetido(Exception):
    """El cliente ya tiene un portafolio con ese nombre (sin distinguir mayusculas)."""


def publico(cuenta):
    """Lo que la API dice de un portafolio."""
    return {"id": cuenta["id"], "name": cuenta["nombre"], "objective": cuenta["objetivo"], "principal": cuenta["principal"],
            "status": cuenta["estado"], "cash": as_float(cuenta["efectivo_mxn"]), "base_currency": cuenta["moneda_base"].strip(),
            "opened_at": iso(cuenta["abierta_en"]), "closed_at": iso(cuenta["cerrada_en"]) if cuenta["cerrada_en"] else None}


def de_cliente(usuario_id, solo_activas=False):
    """Portafolios del cliente: el Principal primero y los demas en el orden en que se abrieron."""
    return c.fetch_all(f"SELECT {CAMPOS} FROM cuentas c WHERE c.usuario_id = %s"
                       + (" AND c.estado = 'activa'" if solo_activas else "") + " ORDER BY c.principal DESC, c.id", (usuario_id,))


def uno(usuario_id, cuenta_id):
    """El portafolio si es de ese cliente; None si no existe o es de otra persona."""
    return c.fetch_one(f"SELECT {CAMPOS} FROM cuentas c WHERE c.usuario_id = %s AND c.id = %s", (usuario_id, cuenta_id))


def principal(usuario_id):
    return c.fetch_one(f"SELECT {CAMPOS} FROM cuentas c WHERE c.usuario_id = %s AND c.principal", (usuario_id,))


def abrir(usuario_id, nombre, objetivo, creada_por):
    try:
        with c.transaction():
            fila = c.fetch_one("INSERT INTO cuentas (usuario_id, nombre, objetivo, creada_por) VALUES (%s, %s, %s, %s) RETURNING id",
                               (usuario_id, nombre, objetivo, creada_por))
    except psycopg.errors.UniqueViolation:
        raise NombreRepetido(nombre)
    return uno(usuario_id, fila["id"])


def editar(cuenta, nombre, objetivo):
    try:
        with c.transaction():
            c.execute("UPDATE cuentas SET nombre = %s, objetivo = %s WHERE id = %s", (nombre, objetivo, cuenta["id"]))
    except psycopg.errors.UniqueViolation:
        raise NombreRepetido(nombre)
    return uno(cuenta["usuario_id"], cuenta["id"])


def contenido(cuenta_id):
    """(acciones, lotes vigentes, ordenes pendientes) del portafolio: lo que impide cerrarlo."""
    fila = c.fetch_one(
        "SELECT (SELECT count(*) FROM posiciones_accion WHERE cuenta_id = %(id)s) AS acciones,"
        " (SELECT count(*) FROM lotes_bono WHERE cuenta_id = %(id)s AND estado = 'vigente') AS lotes,"
        " (SELECT count(*) FROM ordenes_bono WHERE cuenta_id = %(id)s AND estado = 'pendiente') AS ordenes", {"id": cuenta_id})
    return fila["acciones"], fila["lotes"], fila["ordenes"]


def cerrar(cuenta):
    c.execute("UPDATE cuentas SET estado = 'cerrada', cerrada_en = now() WHERE id = %s", (cuenta["id"],))
    return uno(cuenta["usuario_id"], cuenta["id"])


def bloquear_cliente(usuario_id):
    """Serializa con las demas operaciones del cliente (las de cartera bloquean la misma fila)."""
    c.fetch_one("SELECT id FROM usuarios WHERE id = %s FOR UPDATE", (usuario_id,))


def traspasar(usuario_id, origen, destino, monto, hecho_por):
    """Saca `monto` de un portafolio y lo mete en otro del mismo cliente, como un solo traspaso (dos movimientos)."""
    par = str(uuid.uuid4())
    for cuenta, importe in ((origen, -monto), (destino, monto)):
        c.execute("INSERT INTO movimientos_efectivo (usuario_id, cuenta_id, fecha_hora, tipo, monto_mxn, traspaso_uid, hecho_por)"
                  " VALUES (%s, %s, now(), 'traspaso', %s, %s, %s)", (usuario_id, cuenta, importe, par, hecho_por))
    return par
