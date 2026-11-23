// Política de contraseñas robustas. Es la MISMA que seguridad/contrasenas.py: aquí solo sirve para mostrar el avance
// mientras se escribe; el servidor vuelve a evaluar siempre. Si se cambia una regla, hay que cambiarla en los dos.

export const MIN_LARGO = 12;
export const MAX_LARGO = 128;
const LARGO_MUY_FUERTE = 16;

const COMUNES = new Set(
  `password contrasena contrasenia clave secreto admin administrador administrator root usuario consultor inversionista
welcome bienvenido bienvenida login letmein iloveyou monkey dragon master sunshine princess football baseball
superman batman trustno shadow michael jennifer charlie mustang qwerty qwertyuiop asdfgh asdfghjkl zxcvbn zxcvbnm
abc abcdef abcdefgh azerty mexico mexicano guadalupe america futbol chivas pumas cruzazul soccer hola holamundo
cancun amorcito teamo tequiero mipassword mypassword miclave micontrasena pass passw0rd temporal cambiame cambiar
cambia test prueba demo default guest invitado changeme secret computer internet freedom whatever starwars`
    .split(/\s+/)
    .filter(Boolean)
);
const FILAS_TECLADO = ["qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890"];
const LEET = { "@": "a", 4: "a", 0: "o", 1: "i", 3: "e", $: "s", 5: "s", 7: "t" };

export const REQUISITOS = [
  { id: "largo", texto: `Al menos ${MIN_LARGO} caracteres` },
  { id: "minuscula", texto: "Una letra minúscula" },
  { id: "mayuscula", texto: "Una letra mayúscula" },
  { id: "numero", texto: "Un número" },
  { id: "simbolo", texto: "Un símbolo (por ejemplo ! # $ % &)" },
  { id: "personal", texto: "No contiene tu usuario, tu nombre ni “datil”" },
  { id: "patrones", texto: "Sin repeticiones ni secuencias (aaa, 1234, abcd, qwer) ni contraseñas comunes" },
];
export const ETIQUETAS_NIVEL = ["Muy débil", "Débil", "Casi lista", "Fuerte", "Muy fuerte"];

const sinAcentos = (texto) => texto.normalize("NFD").replace(/\p{Mn}/gu, "");
const soloLetras = (texto) => texto.replace(/[^a-z]/g, "");
const traducirLeet = (texto) => Array.from(texto, (c) => LEET[c] ?? c).join("");

function terminosPersonales(usuario, nombre) {
  const terminos = ["datil"];
  const u = sinAcentos(usuario || "").toLowerCase().trim();
  if (u.length >= 3) terminos.push(u);
  return terminos.concat(sinAcentos(nombre || "").toLowerCase().split(/[^a-z0-9]+/).filter((p) => p.length >= 4));
}

function esComun(minusculas) {
  for (const base of new Set([soloLetras(minusculas), soloLetras(traducirLeet(minusculas))])) {
    if (base.length < 3) continue;
    if (COMUNES.has(base)) return true;
    for (const palabra of COMUNES) {
      if (palabra.length >= 6 && base.includes(palabra) && base.length <= palabra.length + 3) return true;
    }
  }
  return false;
}

function tienePatron(contrasena) {
  const texto = contrasena.toLowerCase();
  if (/(.)\1\1/u.test(texto)) return true;
  const letras = Array.from(texto);
  for (let i = 0; i + 3 < letras.length; i++) {
    const trozo = letras.slice(i, i + 4);
    if (trozo.every((c) => /^[a-z0-9]$/.test(c))) {
      const pasos = trozo.slice(1).map((c, k) => c.charCodeAt(0) - trozo[k].charCodeAt(0));
      if (pasos.every((p) => p === 1) || pasos.every((p) => p === -1)) return true;
    }
    const corrido = trozo.join("");
    const alReves = trozo.reverse().join("");
    if (FILAS_TECLADO.some((fila) => fila.includes(corrido) || fila.includes(alReves))) return true;
  }
  return false;
}

// { valida, nivel (0 a 4), etiqueta, requisitos: [{ id, texto, cumple }] }
export function evaluar(contrasena, usuario = "", nombre = "") {
  const pass = contrasena || "";
  const largo = Array.from(pass).length;
  const minusculas = sinAcentos(pass).toLowerCase();
  const cumple = {
    largo: largo >= MIN_LARGO,
    minuscula: /\p{Ll}/u.test(pass),
    mayuscula: /\p{Lu}/u.test(pass),
    numero: /\p{Nd}/u.test(pass),
    simbolo: /[^\p{L}\p{N}]/u.test(pass),
    personal: pass !== "" && !terminosPersonales(usuario, nombre).some((t) => minusculas.includes(t)),
    patrones: pass !== "" && !tienePatron(pass) && !esComun(minusculas),
  };
  const cumplidos = Object.values(cumple).filter(Boolean).length;
  const todos = cumplidos === REQUISITOS.length;
  let nivel;
  if (!pass) nivel = 0;
  else if (todos) nivel = largo >= LARGO_MUY_FUERTE ? 4 : 3;
  else {
    const razon = cumplidos / REQUISITOS.length;
    nivel = razon < 0.5 ? 0 : razon < 0.8 ? 1 : 2;
  }
  return {
    valida: todos && largo <= MAX_LARGO,
    nivel,
    etiqueta: ETIQUETAS_NIVEL[nivel],
    requisitos: REQUISITOS.map((r) => ({ ...r, cumple: cumple[r.id] })),
  };
}
