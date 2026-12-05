"""Lectura y validacion de cargas (RF-02): CSV o JSON, fila por fila, con todos los errores a la vez. Sin I/O.

Una carga es un archivo de un tipo:
  precios       dato de mercado (fuente, codigo de serie, fecha, valor)
  movimientos   deposito o retiro de efectivo de un cliente
  posiciones    estado de posiciones de un cliente segun un custodio (para conciliar)
  eventos       evento corporativo de un instrumento (dividendo, split u otro) con su fecha ex

`leer` convierte los bytes en filas crudas, `validar` las normaliza y rechaza lo que no cumple, y `hash_contenido`
identifica el archivo para que volver a subirlo sea idempotente. Las comprobaciones contra la base (el cliente existe,
la serie existe, el dato ya estaba) las hace el modulo que guarda; aqui solo lo que se puede saber mirando el archivo.
"""
import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

MAX_FILAS = 5000
MAX_ERRORES = 500          # errores que se guardan por carga; el total real se guarda aparte
MAX_MENSAJE = 300
MONTO_MAX = Decimal(10) ** 12
FORMATOS = ("csv", "json")


def hash_contenido(contenido):
    return hashlib.sha256(contenido).hexdigest()


def _error(fila, campo, mensaje):
    return {"fila": fila, "campo": campo, "mensaje": mensaje[:MAX_MENSAJE]}


# ----------------------------------------------------------------------------------- lectura


def leer(contenido, formato):
    """{"filas": [(numero, {columna: valor})], "errores": [...], "total": filas de datos vistas}. Fila 0 = el archivo."""
    if formato == "csv":
        return _leer_csv(contenido)
    if formato == "json":
        return _leer_json(contenido)
    raise ValueError(f"Formato desconocido: {formato}")


def _separador(encabezado):
    cuentas = {s: encabezado.count(s) for s in ",;\t|"}
    mejor = max(cuentas, key=cuentas.get)
    return mejor if cuentas[mejor] else ","


def _recorrer_csv(texto, primera, resultado):
    """Llena `resultado` con las filas del CSV; False si se corto por exceso de filas o por formato roto."""
    lector, encabezado = csv.reader(io.StringIO(texto, newline=""), delimiter=_separador(primera)), None
    try:
        for celdas in lector:
            if not any(c.strip() for c in celdas):
                continue
            if encabezado is None:
                encabezado = [c.strip().lower() for c in celdas]
                continue
            if resultado["total"] >= MAX_FILAS:
                resultado["errores"].append(_error(0, None, f"El archivo excede {MAX_FILAS} filas"))
                return False
            resultado["total"] += 1
            if len(celdas) != len(encabezado):
                resultado["errores"].append(_error(lector.line_num, None, f"Se esperaban {len(encabezado)} columnas y hay {len(celdas)}"))
                continue
            valores = {nombre: c.strip() for nombre, c in zip(encabezado, celdas) if c.strip() != ""}
            resultado["filas"].append((lector.line_num, valores))
    except csv.Error:
        resultado["errores"].append(_error(lector.line_num, None, "Contenido CSV mal formado"))
        return False
    return True


def _leer_csv(contenido):
    resultado = {"filas": [], "errores": [], "total": 0}
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        resultado["errores"].append(_error(0, None, "El archivo debe estar codificado en UTF-8"))
        return resultado
    primera = next((linea for linea in texto.splitlines() if linea.strip()), None)
    if primera is None:
        resultado["errores"].append(_error(0, None, "El archivo está vacío"))
        return resultado
    if _recorrer_csv(texto, primera, resultado) and resultado["total"] == 0:
        resultado["errores"].append(_error(0, None, "El archivo no contiene filas de datos"))
    return resultado


def _rechazar_constante(_):
    raise ValueError("No se admiten números no finitos")


def _arreglo_json(contenido):
    """(arreglo de filas, None) o (None, mensaje de error)."""
    try:
        datos = json.loads(contenido, parse_float=Decimal, parse_constant=_rechazar_constante)
    except (ValueError, RecursionError):
        return None, "JSON inválido"
    if isinstance(datos, dict) and set(datos) == {"rows"}:
        datos = datos["rows"]
    if not isinstance(datos, list):
        return None, "El JSON debe ser un arreglo de filas o un objeto con un arreglo 'rows'"
    if not datos:
        return None, "El archivo no contiene filas de datos"
    if len(datos) > MAX_FILAS:
        return None, f"El archivo excede {MAX_FILAS} filas"
    return datos, None


def _leer_json(contenido):
    resultado = {"filas": [], "errores": [], "total": 0}
    datos, error = _arreglo_json(contenido)
    if error:
        resultado["errores"].append(_error(0, None, error))
        return resultado
    resultado["total"] = len(datos)
    for numero, item in enumerate(datos, start=1):
        if not isinstance(item, dict):
            resultado["errores"].append(_error(numero, None, "La fila debe ser un objeto JSON"))
            continue
        resultado["filas"].append((numero, {k: v for k, v in item.items() if v is not None and v != ""}))
    return resultado


# -------------------------------------------------------------------------------- validacion
# Cada parser recibe (valor, ahora) y devuelve el valor normalizado o lanza ValueError con el mensaje para el usuario.


def _texto(maximo, mayusculas=False):
    def parsear(valor, ahora):
        texto = str(valor).strip()
        if not texto or len(texto) > maximo:
            raise ValueError(f"Debe tener de 1 a {maximo} caracteres")
        return texto.upper() if mayusculas else texto
    return parsear


def _opcion(*validas):
    def parsear(valor, ahora):
        if valor not in validas:
            raise ValueError(f"Debe ser uno de: {', '.join(validas)}")
        return valor
    return parsear


def _decimal(minimo=None, positivo=False, maximo_exclusivo=None, decimales=None):
    def parsear(valor, ahora):
        if isinstance(valor, bool):
            raise ValueError("Número inválido")
        try:
            numero = valor if isinstance(valor, Decimal) else Decimal(str(valor).strip())
        except InvalidOperation:
            raise ValueError("Número inválido") from None
        if not numero.is_finite():
            raise ValueError("Número inválido")
        if positivo and numero <= 0:
            raise ValueError("Debe ser mayor que cero")
        if minimo is not None and numero < minimo:
            raise ValueError(f"No puede ser menor que {minimo}")
        if maximo_exclusivo is not None and numero >= maximo_exclusivo:
            raise ValueError(f"Debe ser menor que {maximo_exclusivo:,}")
        if decimales is not None and -numero.as_tuple().exponent > decimales:
            raise ValueError(f"Admite como máximo {decimales} decimales")
        return numero
    return parsear


def _fecha(valor, ahora):
    try:
        dia = datetime.fromisoformat(str(valor).strip()).date()
    except ValueError:
        raise ValueError("Fecha inválida: usa AAAA-MM-DD") from None
    if dia > ahora.date():
        raise ValueError("La fecha no puede ser futura")
    return dia


EVENTO_ADELANTO_DIAS = 365          # un evento se anuncia con anticipacion, pero no se aceptan fechas lejanas
EVENTO_ATRASO_DIAS = 5 * 365


def _fecha_evento(valor, ahora):
    try:
        dia = datetime.fromisoformat(str(valor).strip()).date()
    except ValueError:
        raise ValueError("Fecha inválida: usa AAAA-MM-DD") from None
    if dia > ahora.date() + timedelta(days=EVENTO_ADELANTO_DIAS):
        raise ValueError("La fecha ex no puede ser de más de un año adelante")
    if dia < ahora.date() - timedelta(days=EVENTO_ATRASO_DIAS):
        raise ValueError("La fecha ex no puede ser de hace más de cinco años")
    return dia


def _moneda(valor, ahora):
    codigo = str(valor).strip().upper()
    if len(codigo) != 3 or not codigo.isalpha():
        raise ValueError("La moneda es un código de 3 letras (por ejemplo USD)")
    return codigo


def _reglas_evento(fila):
    """Cada tipo de evento exige su dato: dividendo (monto y moneda), split (factor) y otro (nota)."""
    exigido = {"dividendo": ("monto", "moneda"), "split": ("factor",), "otro": ("nota",)}[fila["evento"]]
    return [(campo, "Obligatorio para este tipo de evento") for campo in exigido if campo not in fila]


def _fecha_hora(valor, ahora):
    try:
        momento = datetime.fromisoformat(str(valor).strip())
    except ValueError:
        raise ValueError("Fecha y hora inválidas: usa AAAA-MM-DD o AAAA-MM-DDThh:mm:ss") from None
    momento = momento.replace(tzinfo=timezone.utc) if momento.tzinfo is None else momento.astimezone(timezone.utc)
    if momento > ahora:
        raise ValueError("La fecha no puede ser futura")
    return momento


# campo -> (parser, obligatorio). `clave` identifica una fila: dos iguales en el mismo archivo son duplicado.
ESQUEMAS = {
    "precios": {
        "campos": {"fuente": (_opcion("banxico", "yahoo"), True), "codigo": (_texto(30), True), "fecha": (_fecha, True),
                   "valor": (_decimal(positivo=True, maximo_exclusivo=MONTO_MAX), True)},
        "clave": ("fuente", "codigo", "fecha"),
    },
    "movimientos": {
        "campos": {"usuario": (_texto(50), True), "fecha_hora": (_fecha_hora, True), "tipo": (_opcion("deposito", "retiro"), True),
                   "monto_mxn": (_decimal(positivo=True, maximo_exclusivo=MONTO_MAX, decimales=2), True), "nota": (_texto(200), False),
                   "portafolio": (_texto(60), False)},  # sin portafolio, el movimiento va al Principal del cliente
        "clave": ("usuario", "portafolio", "fecha_hora", "tipo", "monto_mxn"),
    },
    "posiciones": {
        "campos": {"usuario": (_texto(50), True), "simbolo": (_texto(20, mayusculas=True), True), "tipo": (_opcion("accion", "bono"), True),
                   "cantidad": (_decimal(minimo=Decimal(0), maximo_exclusivo=MONTO_MAX, decimales=6), True), "fecha_corte": (_fecha, True),
                   "costo_mxn": (_decimal(minimo=Decimal(0), maximo_exclusivo=MONTO_MAX, decimales=2), False)},
        "clave": ("usuario", "simbolo", "tipo", "fecha_corte"),
    },
    "eventos": {
        "campos": {"simbolo": (_texto(20, mayusculas=True), True), "tipo": (_opcion("accion", "bono"), True),
                   "evento": (_opcion("dividendo", "split", "otro"), True), "fecha_ex": (_fecha_evento, True),
                   "monto": (_decimal(positivo=True, maximo_exclusivo=MONTO_MAX, decimales=6), False), "moneda": (_moneda, False),
                   "factor": (_decimal(positivo=True, maximo_exclusivo=Decimal(1000), decimales=6), False), "nota": (_texto(200), False)},
        "clave": ("simbolo", "evento", "fecha_ex"),
        "reglas": _reglas_evento,
    },
}
TIPOS = tuple(ESQUEMAS)


def _validar_fila(esquema, numero, crudas, ahora):
    """(fila normalizada, problemas) de una fila cruda: se reportan todos sus problemas, no solo el primero."""
    fila, problemas = {}, []
    for campo, (parsear, obligatorio) in esquema["campos"].items():
        if campo not in crudas:
            if obligatorio:
                problemas.append(_error(numero, campo, "Campo obligatorio"))
            continue
        try:
            fila[campo] = parsear(crudas[campo], ahora)
        except ValueError as exc:
            problemas.append(_error(numero, campo, str(exc)))
    problemas += [_error(numero, extra, "Columna desconocida") for extra in crudas if extra not in esquema["campos"]]
    if not problemas and "reglas" in esquema:
        problemas += [_error(numero, campo, mensaje) for campo, mensaje in esquema["reglas"](fila)]
    return fila, problemas


def validar(tipo, filas, ahora):
    """([(numero, fila normalizada)], [errores]): cada fila se juzga sola y se reportan todos sus problemas."""
    if tipo not in ESQUEMAS:
        raise ValueError(f"Tipo de carga desconocido: {tipo}")
    esquema, validas, errores, vistas = ESQUEMAS[tipo], [], [], {}
    for numero, crudas in filas:
        fila, problemas = _validar_fila(esquema, numero, crudas, ahora)
        if not problemas:
            clave = tuple(fila.get(c) for c in esquema["clave"])  # un campo opcional vacio tambien cuenta
            if clave in vistas:
                problemas.append(_error(numero, None, f"Fila duplicada: igual a la fila {vistas[clave]}"))
            else:
                vistas[clave] = numero
        if problemas:
            errores += problemas
        else:
            validas.append((numero, fila))
    return validas, errores


def recortar_errores(errores):
    """(errores que se guardan, total real): una carga muy mala no llena la base con sus errores."""
    return errores[:MAX_ERRORES], len(errores)
