"""Tablero por rol (RF-08, criterio 7): que ve cada quien para decidir y operar el dia. Sin I/O.

El cliente ve su propio estado y lo que le toca hacer; el consultor y el administrador ven una fila por cliente con un
semaforo que dice a quien atender primero y por que. Todo lo que se muestra lleva la fecha de corte de la que sale.
Los valores salen del ultimo corte guardado de cada cliente (no de precios en vivo) para que el tablero de muchos clientes
sea rapido y reproducible; cada fila dice de que fecha es su corte.
"""
from utils import ciclo_alerta, perfil_riesgo
from utils.monitoreo import PRIORIDADES

SEMAFOROS = ("rojo", "amarillo", "verde")
ESTADOS_PERFIL = ("sin_perfil", "vigente", "por_vencer", "vencido")
COLUMNAS_EXPORTACION = ["fecha_corte_tablero", "usuario", "nombre", "consultor", "patrimonio_mxn", "fecha_corte_cliente", "calidad_corte",
                        "alertas_abiertas", "alertas_criticas", "alertas_vencidas_sla", "perfil", "categoria_perfil", "conciliacion",
                        "semaforo", "motivos"]


def estado_perfil(perfil, ahora):
    """Estado del perfil de riesgo: sin_perfil, vigente, por_vencer (30 dias o menos) o vencido."""
    if perfil is None:
        return {"estado": "sin_perfil", "categoria": None, "dias_para_vencer": None}
    vigente_hasta = perfil["vigente_hasta"]
    if perfil_riesgo.vencido(vigente_hasta, ahora):
        estado = "vencido"
    else:
        estado = "por_vencer" if perfil_riesgo.por_renovar(vigente_hasta, ahora) else "vigente"
    return {"estado": estado, "categoria": perfil["categoria"], "dias_para_vencer": perfil_riesgo.dias_para_vencer(vigente_hasta, ahora)}


def resumen_alertas(alertas, ahora):
    """Alertas abiertas por prioridad y cuantas ya pasaron su plazo sin atenderse."""
    por_prioridad = {p: 0 for p in PRIORIDADES}
    vencidas = 0
    for a in alertas:
        por_prioridad[a["prioridad"]] += 1
        vencidas += ciclo_alerta.estado_sla(a, ahora) == "vencida"
    return {"abiertas": len(alertas), "por_prioridad": por_prioridad, "vencidas_sla": vencidas}


def semaforo(alertas, perfil, conciliacion, corte):
    """(color, motivos): rojo si algo exige atencion ya, amarillo si hay algo por resolver, verde si no."""
    rojos, amarillos = [], []
    if alertas["por_prioridad"]["critica"]:
        rojos.append("ALERTAS_CRITICAS")
    if alertas["vencidas_sla"]:
        rojos.append("PLAZO_VENCIDO")
    if conciliacion["estado"] == "con_diferencias":
        rojos.append("DIFERENCIA_DE_CONCILIACION")
    if perfil["estado"] != "vigente":
        amarillos.append({"sin_perfil": "SIN_PERFIL", "vencido": "PERFIL_VENCIDO", "por_vencer": "PERFIL_POR_VENCER"}[perfil["estado"]])
    if alertas["abiertas"] and "ALERTAS_CRITICAS" not in rojos:
        amarillos.append("ALERTAS_ABIERTAS")
    if corte is None:
        amarillos.append("SIN_CORTE")
    elif corte["calidad"] == "parcial":
        amarillos.append("CORTE_PARCIAL")
    return ("rojo" if rojos else "amarillo" if amarillos else "verde"), rojos + amarillos


def fila_cliente(cliente, corte, alertas, perfil, conciliacion, ahora):
    """Una fila del tablero de supervision. `alertas` son las abiertas del cliente (con su plazo)."""
    resumen, estado = resumen_alertas(alertas, ahora), estado_perfil(perfil, ahora)
    color, motivos = semaforo(resumen, estado, conciliacion, corte)
    return {
        "usuario": cliente["username"], "nombre": cliente["name"], "consultor": cliente.get("consultant"),
        "patrimonio_mxn": corte["patrimonio_mxn"] if corte else None,
        "fecha_corte": corte["fecha_corte"] if corte else None, "calidad_corte": corte["calidad"] if corte else None,
        "alertas": resumen, "perfil": estado, "conciliacion": conciliacion["estado"],
        "semaforo": color, "motivos": motivos,
    }


def filtrar(filas, estado=None, perfil=None):
    """Las filas que cumplen los filtros dados (semaforo y estado del perfil); ValueError si un filtro no existe."""
    if estado is not None and estado not in SEMAFOROS:
        raise ValueError(f"estado debe ser uno de: {', '.join(SEMAFOROS)}")
    if perfil is not None and perfil not in ESTADOS_PERFIL:
        raise ValueError(f"perfil debe ser uno de: {', '.join(ESTADOS_PERFIL)}")
    return [f for f in filas if (estado is None or f["semaforo"] == estado) and (perfil is None or f["perfil"]["estado"] == perfil)]


def totales(filas):
    """Cifras de cabecera: clientes por semaforo, patrimonio al corte y alertas abiertas. Los clientes sin corte no suman patrimonio."""
    return {
        "clientes": len(filas),
        "por_semaforo": {s: sum(f["semaforo"] == s for f in filas) for s in SEMAFOROS},
        "patrimonio_mxn": sum(f["patrimonio_mxn"] for f in filas if f["patrimonio_mxn"] is not None),
        "sin_corte": sum(f["fecha_corte"] is None for f in filas),
        "alertas_abiertas": sum(f["alertas"]["abiertas"] for f in filas),
        "alertas_criticas": sum(f["alertas"]["por_prioridad"]["critica"] for f in filas),
        "alertas_vencidas_sla": sum(f["alertas"]["vencidas_sla"] for f in filas),
        "perfiles_por_atender": sum(f["perfil"]["estado"] != "vigente" for f in filas),
    }


def pendientes_cliente(perfil, alertas, conciliacion, corte):
    """Lo que le toca hacer al cliente hoy, en orden de urgencia; `destino` es el modulo donde se resuelve."""
    pendientes = []
    if perfil["estado"] == "sin_perfil":
        pendientes.append({"codigo": "SIN_PERFIL", "mensaje": "Completa tu perfil de riesgo: sin él no puedes comprar.", "destino": "perfil"})
    elif perfil["estado"] == "vencido":
        pendientes.append({"codigo": "PERFIL_VENCIDO", "mensaje": "Tu perfil de riesgo venció: renuévalo para poder comprar.", "destino": "perfil"})
    elif perfil["estado"] == "por_vencer":
        pendientes.append({"codigo": "PERFIL_POR_VENCER", "mensaje": f"Tu perfil de riesgo vence en {perfil['dias_para_vencer']} días.", "destino": "perfil"})
    if alertas["abiertas"]:
        pendientes.append({"codigo": "ALERTAS_ABIERTAS", "mensaje": f"Tienes {alertas['abiertas']} alerta(s) de cartera abierta(s)"
                           + (f", {alertas['por_prioridad']['critica']} crítica(s)." if alertas["por_prioridad"]["critica"] else "."), "destino": "monitoreo"})
    if conciliacion["estado"] == "con_diferencias":
        pendientes.append({"codigo": "DIFERENCIA_DE_CONCILIACION", "mensaje": "Una diferencia en tus registros está en revisión.", "destino": None})
    if corte is None:
        pendientes.append({"codigo": "SIN_CORTE", "mensaje": "Todavía no tienes un corte de valoración guardado.", "destino": "rendimiento"})
    return pendientes


def filas_exportables(filas, fecha_corte):
    """Las filas del tablero de supervision como registros planos para CSV o JSON; cada una lleva la fecha de corte del tablero."""
    return [{
        "fecha_corte_tablero": fecha_corte, "usuario": f["usuario"], "nombre": f["nombre"], "consultor": f["consultor"],
        "patrimonio_mxn": f["patrimonio_mxn"], "fecha_corte_cliente": f["fecha_corte"], "calidad_corte": f["calidad_corte"],
        "alertas_abiertas": f["alertas"]["abiertas"], "alertas_criticas": f["alertas"]["por_prioridad"]["critica"],
        "alertas_vencidas_sla": f["alertas"]["vencidas_sla"], "perfil": f["perfil"]["estado"], "categoria_perfil": f["perfil"]["categoria"],
        "conciliacion": f["conciliacion"], "semaforo": f["semaforo"], "motivos": ";".join(f["motivos"]),
    } for f in filas]


def ordenar(filas):
    """Lo mas urgente primero: por semaforo (rojo, amarillo, verde) y, dentro de cada uno, el mayor patrimonio."""
    return sorted(filas, key=lambda f: (SEMAFOROS.index(f["semaforo"]), -(f["patrimonio_mxn"] or 0), f["usuario"]))
