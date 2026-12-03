"""Exportacion de registros a CSV o JSON con huella del contenido (RF-11). Sin I/O.

Un CSV que se abre en una hoja de calculo no debe ejecutar nada: toda celda de texto que empiece con =, +, -, @, tabulador o
retorno de carro se antepone con un apostrofo para que se lea como texto (inyeccion de formulas). Los numeros no se tocan.
La huella SHA-256 del contenido permite comprobar despues que el archivo entregado no cambio.
"""
import csv
import hashlib
import io
import json
from datetime import date, datetime
from decimal import Decimal

PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")


def _json_default(valor):
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return str(valor)
    raise TypeError(f"No serializable: {type(valor).__name__}")


def neutralizar(valor):
    if isinstance(valor, str) and valor.startswith(PELIGROSOS):
        return "'" + valor
    return valor


def _celda(valor):
    if valor is None:
        return ""
    if isinstance(valor, (dict, list)):
        valor = json.dumps(valor, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=_json_default)
    elif isinstance(valor, (datetime, date)):
        valor = valor.isoformat()
    elif isinstance(valor, Decimal):
        return valor
    return neutralizar(valor)


def a_csv(filas, columnas):
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida, lineterminator="\r\n")
    escritor.writerow([neutralizar(c) for c in columnas])
    for fila in filas:
        escritor.writerow([_celda(fila.get(c)) for c in columnas])
    return salida.getvalue()


def a_json(filas):
    return json.dumps(list(filas), ensure_ascii=False, default=_json_default, indent=1)


def huella(contenido):
    return hashlib.sha256(contenido).hexdigest()


def nombre_archivo(prefijo, ahora, formato):
    return f"{prefijo}-{ahora.strftime('%Y%m%dT%H%M%SZ')}.{formato}"
