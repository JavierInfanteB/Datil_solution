"""Cambios a las metodologias versionadas (RF-12): fusionar, validar parametros por clave y numerar la version. Sin I/O.

Un cambio no edita una metodologia: abre una version nueva (la anterior se cierra) con responsable y justificacion. Los
parametros nuevos se arman fusionando los cambios sobre los vigentes y se validan enteros antes de guardarse, para que
una version nunca deje al sistema sin un numero necesario o con uno absurdo.
"""
import copy
import re

PRIORIDADES = ("critica", "alta", "media", "baja")
CATEGORIAS = ("conservador", "moderado", "balanceado", "crecimiento", "agresivo")
CLAVES_NIVEL = ("cetes", "bonde_d", "bonde_f", "bpa", "udibono", "bono_m", "accion_bajo", "accion_medio", "accion_alto", "accion_sin_calificar")
CAMBIOS = ("major", "minor", "patch")
MIN_JUSTIFICACION = 10


def fusionar(actual, cambios):
    """Copia de `actual` con `cambios` encima: los objetos se mezclan y todo lo demas (numeros, listas) se reemplaza."""
    resultado = copy.deepcopy(actual)
    for clave, valor in cambios.items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = fusionar(resultado[clave], valor)
        else:
            resultado[clave] = copy.deepcopy(valor)
    return resultado


# ----------------------------------------------------------------------------- validadores
# Cada uno devuelve la lista de problemas; `validar_parametros` los junta en un solo mensaje.


def _numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _entero_positivo(valor):
    return isinstance(valor, int) and not isinstance(valor, bool) and valor > 0


def _porcentaje(parametros, campo, minimo, maximo):
    valor = parametros.get(campo)
    if not _numero(valor) or not (minimo < valor <= maximo if minimo >= 0 else minimo < valor < 0):
        return [f"{campo} debe ser un número {'mayor que 0 y hasta ' + str(maximo) if minimo >= 0 else 'negativo mayor que ' + str(minimo)}"]
    return []


def _umbrales_integracion(p):
    fallos = []
    for campo in ("tasa_fallas_degradada_pct", "tasa_fallas_caida_pct"):
        if isinstance(p[campo], bool) or not isinstance(p[campo], (int, float)) or not 0 < p[campo] <= 100:
            fallos.append(f"integraciones.{campo} debe ser un porcentaje mayor que 0 y hasta 100")
    if not fallos and p["tasa_fallas_degradada_pct"] >= p["tasa_fallas_caida_pct"]:
        fallos.append("integraciones: el umbral de degradada debe ser menor que el de caida")
    return fallos


def _integraciones(p):
    if not isinstance(p, dict) or set(p) != {"ventana_horas", "tasa_fallas_degradada_pct", "tasa_fallas_caida_pct"}:
        return ["integraciones debe traer ventana_horas, tasa_fallas_degradada_pct y tasa_fallas_caida_pct"]
    ventana = [] if _entero_positivo(p["ventana_horas"]) and p["ventana_horas"] <= 720 else ["integraciones.ventana_horas debe ser de 1 a 720 horas"]
    return ventana + _umbrales_integracion(p)


def _plazos(p):
    fallos = []
    dias = p.get("avisos_vencimiento_dias")
    if not isinstance(dias, list) or not dias or not all(_entero_positivo(d) for d in dias) or len(set(dias)) != len(dias):
        fallos.append("avisos_vencimiento_dias debe ser una lista no vacía de días enteros positivos sin repetir")
    sla = p.get("sla_horas")
    if not isinstance(sla, dict) or set(sla) != set(PRIORIDADES) or not all(_entero_positivo(h) for h in sla.values()):
        fallos.append(f"sla_horas debe traer horas enteras positivas para: {', '.join(PRIORIDADES)}")
    elif [sla[pr] for pr in PRIORIDADES] != sorted(sla[pr] for pr in PRIORIDADES):
        fallos.append("sla_horas: una prioridad más alta (critica) no puede tener más plazo que una menor")
    return fallos


def _avisos(p):
    fallos = []
    if "eventos_dias" in p and not _entero_positivo(p["eventos_dias"]):
        fallos.append("eventos_dias debe ser un número entero de días positivo")
    avisar = p.get("notificar_prioridades")
    if not isinstance(avisar, list) or not set(avisar) <= set(PRIORIDADES):
        fallos.append(f"notificar_prioridades debe ser una lista con prioridades de: {', '.join(PRIORIDADES)}")
    return fallos


def _limites(p):
    fallos = [f for campo in ("emisor_pct", "sector_pct", "divisa_extranjera_pct") for f in _porcentaje(p, campo, 0, 100)]
    fallos += _porcentaje(p, "caida_maxima_pct", -100, 0)
    return fallos + _plazos(p) + _integraciones(p.get("integraciones")) + _avisos(p)


def _fila_de_matriz(categoria, fila):
    nivel, renta = (fila.get("nivel_maximo"), fila.get("renta_variable_max_pct")) if isinstance(fila, dict) else (None, None)
    fallos = []
    if not (isinstance(nivel, int) and not isinstance(nivel, bool) and 1 <= nivel <= 5):
        fallos.append(f"matriz.{categoria}.nivel_maximo debe ser un entero de 1 a 5")
    if not (_numero(renta) and 0 <= renta <= 100):
        fallos.append(f"matriz.{categoria}.renta_variable_max_pct debe estar entre 0 y 100")
    return fallos


def _matriz(matriz):
    if not isinstance(matriz, dict) or set(matriz) != set(CATEGORIAS):
        return [f"matriz debe traer las categorías: {', '.join(CATEGORIAS)}"]
    fallos = [f for categoria in CATEGORIAS for f in _fila_de_matriz(categoria, matriz[categoria])]
    if fallos:
        return fallos
    niveles = [matriz[c]["nivel_maximo"] for c in CATEGORIAS]
    rentas = [matriz[c]["renta_variable_max_pct"] for c in CATEGORIAS]
    if niveles != sorted(niveles) or rentas != sorted(rentas):
        return ["matriz: un perfil menos agresivo no puede admitir más riesgo ni más renta variable que uno más agresivo"]
    return []


def _nivel_riesgo(niveles):
    if not isinstance(niveles, dict) or set(niveles) != set(CLAVES_NIVEL) or \
            not all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 5 for v in niveles.values()):
        return [f"nivel_riesgo debe traer un entero de 1 a 5 para: {', '.join(CLAVES_NIVEL)}"]
    return []


def _idoneidad(p):
    exigir = [] if isinstance(p.get("exigir_perfil"), bool) else ["exigir_perfil debe ser verdadero o falso"]
    return exigir + _matriz(p.get("matriz")) + _nivel_riesgo(p.get("nivel_riesgo"))


def _valoracion(p):
    fallos = [] if p.get("moneda_base") == "MXN" else ["moneda_base debe ser MXN"]
    if not _entero_positivo(p.get("antiguedad_maxima_precio_dias")):
        fallos.append("antiguedad_maxima_precio_dias debe ser un entero positivo")
    return fallos


def _rendimiento(p):
    return [] if _entero_positivo(p.get("anualiza_desde_dias")) else ["anualiza_desde_dias debe ser un entero positivo"]


def _libre(p):
    return [] if p else ["los parámetros no pueden estar vacíos"]


VALIDADORES = {"limites": _limites, "idoneidad": _idoneidad, "valoracion": _valoracion, "rendimiento": _rendimiento, "riesgo": _libre}
CLAVES = tuple(VALIDADORES)


def validar_parametros(clave, parametros):
    if clave not in VALIDADORES:
        raise ValueError(f"Metodología desconocida: {clave}")
    if not isinstance(parametros, dict):
        raise ValueError("Los parámetros deben ser un objeto")
    fallos = VALIDADORES[clave](parametros)
    if fallos:
        raise ValueError("; ".join(fallos))


# ------------------------------------------------------------------------------- version


def siguiente_version(actual, cambio):
    if cambio not in CAMBIOS:
        raise ValueError(f"El tipo de cambio debe ser uno de: {', '.join(CAMBIOS)}")
    partes = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", actual or "")
    if partes is None:
        raise ValueError(f"Versión inválida: {actual}")
    mayor, menor, parche = map(int, partes.groups())
    nueva = {"major": (mayor + 1, 0, 0), "minor": (mayor, menor + 1, 0), "patch": (mayor, menor, parche + 1)}[cambio]
    return "v%d.%d.%d" % nueva


def validar_justificacion(texto):
    if len((texto or "").strip()) < MIN_JUSTIFICACION:
        raise ValueError(f"Todo cambio exige una justificación de al menos {MIN_JUSTIFICACION} caracteres")
