"""Entrega de notificaciones (RF-11), sin I/O: a que canales va un aviso segun las preferencias del usuario y como se asienta
el resultado de cada envio. La bandeja web es el registro oficial del aviso y no se apaga; los canales externos (Telegram y correo)
solo se usan si el usuario los tiene (Telegram enlazado, correo registrado) y no los desactivo."""
CANALES_CONFIGURABLES = ("telegram", "correo")
MAX_ERROR = 300


def canales(preferencias, tiene_telegram, tiene_correo=False):
    """Canales a los que se manda un aviso. `preferencias` es {canal: True|False|None}; sin preferencia guardada el canal esta activo."""
    usados = ["web"]
    if tiene_telegram and preferencias.get("telegram") is not False:
        usados.append("telegram")
    if tiene_correo and preferencias.get("correo") is not False:
        usados.append("correo")
    return usados


def resultado(ok, error=None):
    """(estado, error) que se asienta en envios_aviso."""
    if ok:
        return "enviado", None
    return "fallido", (error or "Sin detalle del canal")[:MAX_ERROR]


def validar_preferencias(cuerpo):
    """{canal: bool} de lo que el usuario quiere cambiar; ValueError si trae canales desconocidos o valores que no son booleanos."""
    if not isinstance(cuerpo, dict) or not cuerpo:
        raise ValueError("Indica los canales que cambian, por ejemplo {\"correo\": false}")
    desconocidos = set(cuerpo) - set(CANALES_CONFIGURABLES)
    if desconocidos:
        raise ValueError(f"Canal no configurable: {', '.join(sorted(desconocidos))}. La bandeja web siempre está activa")
    if not all(isinstance(v, bool) for v in cuerpo.values()):
        raise ValueError("Cada canal debe ser verdadero o falso")
    return dict(cuerpo)
