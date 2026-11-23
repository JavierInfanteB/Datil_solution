"""Politica de contrasenas robustas.

Reglas (todas obligatorias):
  * 12 caracteres o mas (maximo 128).
  * Al menos una minuscula, una mayuscula, un numero y un simbolo.
  * No contiene el usuario, una palabra del nombre ni "datil".
  * Sin repeticiones (aaa), secuencias (1234, abcd, 4321), filas de teclado (qwer, asdf) ni contrasenas comunes,
    tampoco disfrazadas (P@ssw0rd!).

La misma politica esta en frontend/src/utils/passwordPolicy.js para mostrar el avance mientras se escribe; si se
cambia una, hay que cambiar la otra. La que manda es esta: el servidor vuelve a evaluar siempre.
"""
import re
import unicodedata

MIN_LARGO = 12
MAX_LARGO = 128
LARGO_MUY_FUERTE = 16

# Palabras que no sirven como contrasena ni como base de una (se comparan sin numeros, simbolos ni mayusculas).
COMUNES = frozenset("""
password contrasena contrasenia clave secreto admin administrador administrator root usuario consultor inversionista
welcome bienvenido bienvenida login letmein iloveyou monkey dragon master sunshine princess football baseball
superman batman trustno shadow michael jennifer charlie mustang qwerty qwertyuiop asdfgh asdfghjkl zxcvbn zxcvbnm
abc abcdef abcdefgh azerty mexico mexicano guadalupe america futbol chivas pumas cruzazul soccer hola holamundo
cancun amorcito teamo tequiero mipassword mypassword miclave micontrasena pass passw0rd temporal cambiame cambiar
cambia test prueba demo default guest invitado changeme secret computer internet freedom whatever starwars
""".split())

_FILAS_TECLADO = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890")
_LEET = str.maketrans({"@": "a", "4": "a", "0": "o", "1": "i", "3": "e", "$": "s", "5": "s", "7": "t"})

# id y texto de cada requisito, en el orden en que se muestran.
REQUISITOS = (
    ("largo", f"Al menos {MIN_LARGO} caracteres"),
    ("minuscula", "Una letra minúscula"),
    ("mayuscula", "Una letra mayúscula"),
    ("numero", "Un número"),
    ("simbolo", "Un símbolo (por ejemplo ! # $ % &)"),
    ("personal", "No contiene tu usuario, tu nombre ni “datil”"),
    ("patrones", "Sin repeticiones ni secuencias (aaa, 1234, abcd, qwer) ni contraseñas comunes"),
)
ETIQUETAS_NIVEL = ("Muy débil", "Débil", "Casi lista", "Fuerte", "Muy fuerte")


def _sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _terminos_personales(usuario: str, nombre: str) -> list[str]:
    terminos = ["datil"]
    usuario = _sin_acentos(usuario or "").lower().strip()
    if len(usuario) >= 3:
        terminos.append(usuario)
    terminos += [p for p in re.split(r"[^a-z0-9]+", _sin_acentos(nombre or "").lower()) if len(p) >= 4]
    return terminos


def _solo_letras(texto: str) -> str:
    return re.sub(r"[^a-z]", "", texto)


def _es_comun(minusculas: str) -> bool:
    for base in {_solo_letras(minusculas), _solo_letras(minusculas.translate(_LEET))}:
        if len(base) < 3:
            continue
        if base in COMUNES:
            return True
        if any(len(p) >= 6 and p in base and len(base) <= len(p) + 3 for p in COMUNES):
            return True
    return False


def _tiene_patron(contrasena: str) -> bool:
    texto = contrasena.lower()
    if re.search(r"(.)\1\1", texto):
        return True
    for i in range(len(texto) - 3):
        trozo = texto[i:i + 4]
        if all(c.isalnum() and c.isascii() for c in trozo):
            pasos = {ord(b) - ord(a) for a, b in zip(trozo, trozo[1:])}
            if pasos in ({1}, {-1}):
                return True
        if any(trozo in fila or trozo[::-1] in fila for fila in _FILAS_TECLADO):
            return True
    return False


def evaluar(contrasena: str, usuario: str = "", nombre: str = "") -> dict:
    """Estado de cada requisito y un nivel de 0 a 4. `valida` solo si cumple todos y cabe en MAX_LARGO."""
    contrasena = contrasena or ""
    minusculas = _sin_acentos(contrasena).lower()
    cumple = {
        "largo": len(contrasena) >= MIN_LARGO,
        "minuscula": any(c.islower() for c in contrasena),
        "mayuscula": any(c.isupper() for c in contrasena),
        "numero": any(c.isdecimal() for c in contrasena),
        "simbolo": any(not c.isalnum() for c in contrasena),
        "personal": bool(contrasena) and not any(t in minusculas for t in _terminos_personales(usuario, nombre)),
        "patrones": bool(contrasena) and not _tiene_patron(contrasena) and not _es_comun(minusculas),
    }
    cumplidos = sum(cumple.values())
    todos = cumplidos == len(REQUISITOS)
    if not contrasena:
        nivel = 0
    elif todos:
        nivel = 4 if len(contrasena) >= LARGO_MUY_FUERTE else 3
    else:
        razon = cumplidos / len(REQUISITOS)
        nivel = 0 if razon < 0.5 else 1 if razon < 0.8 else 2
    return {
        "valida": todos and len(contrasena) <= MAX_LARGO,
        "nivel": nivel,
        "etiqueta": ETIQUETAS_NIVEL[nivel],
        "requisitos": [{"id": i, "texto": t, "cumple": cumple[i]} for i, t in REQUISITOS],
    }


def incumplidos(contrasena: str, usuario: str = "", nombre: str = "") -> list[str]:
    """Textos de lo que falta; lista vacia si la contrasena es aceptable."""
    resultado = evaluar(contrasena, usuario, nombre)
    faltan = [r["texto"] for r in resultado["requisitos"] if not r["cumple"]]
    if len(contrasena or "") > MAX_LARGO:
        faltan.append(f"Máximo {MAX_LARGO} caracteres")
    return faltan


def mensaje(faltan: list[str]) -> str:
    return "La contraseña no cumple la política. Falta: " + "; ".join(faltan) + "."
