"""Catalogo de monedas (RF-12), sin I/O: valida altas y cambios y las reglas para dar de baja una moneda.

Cada cambio abre una version nueva (la anterior se cierra) con quien lo hizo y su justificacion, igual que las metodologias.
La moneda base (MXN) nunca se da de baja y tampoco una moneda que todavia usan instrumentos del catalogo."""
from utils import catalogos

BASE = "MXN"
MAX_NOMBRE = 60
MAX_DECIMALES = 6


def _entero(valor, minimo, maximo):
    return isinstance(valor, int) and not isinstance(valor, bool) and minimo <= valor <= maximo


def validar(cuerpo, actual, en_uso=0):
    """Datos normalizados {codigo, nombre, decimales, activa} del cambio pedido; ValueError con el motivo si no procede.

    `actual` es la version vigente de esa moneda (None si es un alta) y `en_uso` cuantos instrumentos la usan."""
    codigo = cuerpo.get("code")
    if not isinstance(codigo, str) or len(codigo.strip()) != 3 or not codigo.strip().isalpha():
        raise ValueError("code es un código de 3 letras (por ejemplo USD)")
    nombre = cuerpo.get("name")
    if not isinstance(nombre, str) or not 1 <= len(nombre.strip()) <= MAX_NOMBRE:
        raise ValueError(f"name es obligatorio y de hasta {MAX_NOMBRE} caracteres")
    if not _entero(cuerpo.get("decimals"), 0, MAX_DECIMALES):
        raise ValueError(f"decimals debe ser un entero de 0 a {MAX_DECIMALES}")
    if not isinstance(cuerpo.get("active"), bool):
        raise ValueError("active debe ser verdadero o falso")
    catalogos.validar_justificacion(cuerpo.get("justification"))
    nueva = {"codigo": codigo.strip().upper(), "nombre": nombre.strip(), "decimales": cuerpo["decimals"], "activa": cuerpo["active"]}
    if actual is not None and all(actual[k] == nueva[k] for k in nueva):
        raise ValueError("El cambio no cambia nada respecto de la versión vigente")
    if not nueva["activa"]:
        if nueva["codigo"] == BASE:
            raise ValueError(f"{BASE} es la moneda base y no se puede dar de baja")
        if en_uso:
            raise ValueError(f"No se puede dar de baja: {en_uso} instrumento(s) del catálogo usan {nueva['codigo']}")
    return nueva
