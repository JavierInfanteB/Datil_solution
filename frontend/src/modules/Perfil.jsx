import { useEffect, useState } from "react";
import apiClient from "../api/client";
import { apiError } from "../utils/errors";

// Perfil de riesgo del cliente: cuestionario, perfil vigente con su vigencia e historial. Cada evaluación agrega una fila;
// la más reciente manda. Sin perfil vigente no se puede comprar (la compra lo exige).
const PREGUNTAS = [
  { id: "objetivo", texto: "¿Qué buscas con este dinero?", opciones: ["Cuidar lo que tengo", "Ganar un poco más que la inflación", "Crecer de forma moderada", "Crecer de forma importante", "Maximizar el crecimiento"] },
  { id: "tolerancia_perdida", texto: "¿Cuánto podrías ver caer tu inversión en un año sin angustiarte?", opciones: ["Nada", "Hasta 5%", "Hasta 15%", "Hasta 30%", "Más de 30%"] },
  { id: "reaccion_caida", texto: "Si tu cartera cae 20% en un mes, ¿qué harías?", opciones: ["Vendería todo", "Vendería una parte", "Esperaría sin hacer nada", "Compraría un poco más", "Compraría bastante más"] },
  { id: "estabilidad_ingresos", texto: "¿Qué tan estables son tus ingresos?", opciones: ["Muy inestables", "Inestables", "Variables", "Estables", "Muy estables"] },
  { id: "experiencia", texto: "¿Qué experiencia tienes invirtiendo?", opciones: ["Ninguna", "Poca", "Algo", "Bastante", "Profesional"] },
];
const LIQUIDEZ = { alta: "Podría necesitar el dinero pronto", media: "Podría necesitar una parte", baja: "No lo necesitaré en mucho tiempo" };
const CONOCIMIENTO = { novato: "Novato", intermedio: "Intermedio", avanzado: "Avanzado", experto: "Experto" };
const CLASES = { accion: "Acciones", cetes: "CETES", bono_m: "Bonos M", udibono: "Udibonos", bonde_d: "Bondes D", bonde_f: "Bondes F", bpa: "BPA" };
const CATEGORIA = { conservador: "Conservador", moderado: "Moderado", balanceado: "Balanceado", crecimiento: "Crecimiento", agresivo: "Agresivo" };
const TOPES = {
  HORIZONTE_MENOR_3_ANIOS: "Tu horizonte es menor a 3 años: el perfil no pasa de Moderado.",
  NECESIDAD_LIQUIDEZ_ALTA: "Podrías necesitar el dinero pronto: el perfil no pasa de Balanceado.",
  CONOCIMIENTO_NOVATO: "Tu conocimiento es de novato: el perfil no pasa de Balanceado.",
};
const VACIO = { objetivo: 3, tolerancia_perdida: 3, reaccion_caida: 3, estabilidad_ingresos: 3, experiencia: 3, horizonte_anios: 5, necesidad_liquidez: "media", conocimiento: "intermedio" };

const fecha = (iso) => (iso ? iso.slice(0, 10) : "—");

export default function Perfil() {
  const [estado, setEstado] = useState(null);
  const [historial, setHistorial] = useState([]);
  const [error, setError] = useState("");
  const [editando, setEditando] = useState(false);
  const [respuestas, setRespuestas] = useState(VACIO);
  const [clases, setClases] = useState([]);
  const [esg, setEsg] = useState(false);
  const [consentimiento, setConsentimiento] = useState(false);
  const [resultado, setResultado] = useState(null);
  const [enviando, setEnviando] = useState(false);

  const cargar = () =>
    Promise.all([apiClient.get("/api/suitability/profile"), apiClient.get("/api/suitability/profile/history")])
      .then(([actual, hist]) => {
        setEstado(actual.data);
        setHistorial(hist.data.profiles);
        setEditando(!actual.data.profile);
      })
      .catch((err) => setError(apiError(err, "No se pudo cargar tu perfil de riesgo.")));

  useEffect(() => {
    cargar();
  }, []);

  const guardar = (e) => {
    e.preventDefault();
    setError("");
    setEnviando(true);
    apiClient
      .post("/api/suitability/profile", { questionnaire: { ...respuestas, horizonte_anios: Number(respuestas.horizonte_anios) }, consent: consentimiento, restricted_classes: clases, esg_preference: esg })
      .then(({ data }) => {
        setResultado(data.scoring);
        setConsentimiento(false);
        return cargar();
      })
      .catch((err) => setError(apiError(err, "No se pudo guardar tu perfil.")))
      .finally(() => setEnviando(false));
  };

  if (!estado) return error ? <p className="datil-error" role="alert">{error}</p> : <p role="status">Cargando tu perfil...</p>;
  const perfil = estado.profile;

  return (
    <>
      <section className="datil-card">
        <h2>Mi perfil de riesgo</h2>
        <p className="datil-period-tag">
          Con tus respuestas se define qué tan arriesgadas pueden ser tus compras. Vale un año y puedes renovarlo cuando quieras.
        </p>
        {!perfil && <p className="datil-notice">Todavía no tienes perfil. Contesta el cuestionario: sin él no se pueden hacer compras.</p>}
        {perfil && (
          <>
            <div className="datil-summary-grid">
              <div>
                <span className="datil-label">Categoría</span>
                <strong>{CATEGORIA[perfil.categoria]}</strong>
              </div>
              <div>
                <span className="datil-label">Puntaje</span>
                <strong>{perfil.puntaje} / 100</strong>
              </div>
              <div>
                <span className="datil-label">Vigente hasta</span>
                <strong>{fecha(perfil.vigente_hasta)}</strong>
              </div>
              <div>
                <span className="datil-label">Evaluado por</span>
                <strong>{perfil.fuente}</strong>
              </div>
            </div>
            {estado.vencido && <p className="datil-error" role="alert">Tu perfil está vencido: renuévalo para poder comprar.</p>}
            {estado.por_renovar && !estado.vencido && <p className="datil-notice">Tu perfil vence en {estado.dias_para_vencer} días. Puedes renovarlo ahora.</p>}
            {perfil.topes_aplicados.length > 0 && (
              <ul className="datil-period-tag">
                {perfil.topes_aplicados.map((t) => <li key={t}>{TOPES[t] ?? t}</li>)}
              </ul>
            )}
            <p className="datil-period-tag">
              Metodología {perfil.metodologia.clave} {perfil.metodologia.version}. Por tu puntaje te correspondía {CATEGORIA[perfil.categoria_por_puntaje]}.
            </p>
            {!editando && (
              <div className="datil-actions">
                <button className="datil-btn datil-btn-secondary" onClick={() => setEditando(true)}>Renovar mi perfil</button>
              </div>
            )}
          </>
        )}
        {resultado && (
          <p className="datil-success" role="status">Perfil guardado: {CATEGORIA[resultado.categoria]} ({resultado.puntaje} puntos).</p>
        )}
      </section>

      {editando && (
        <section className="datil-card">
          <h2>{perfil ? "Renovar cuestionario" : "Cuestionario"}</h2>
          <form onSubmit={guardar}>
            {PREGUNTAS.map((p) => (
              <fieldset key={p.id} className="datil-field-block">
                <legend>{p.texto}</legend>
                <div className="datil-form-row">
                  {p.opciones.map((texto, i) => (
                    <label key={texto}>
                      <input type="radio" name={p.id} checked={respuestas[p.id] === i + 1} onChange={() => setRespuestas({ ...respuestas, [p.id]: i + 1 })} />
                      {texto}
                    </label>
                  ))}
                </div>
              </fieldset>
            ))}
            <div className="datil-form-row">
              <label>
                ¿En cuántos años vas a necesitar este dinero?
                <input type="number" min="1" max="60" step="1" required value={respuestas.horizonte_anios} onChange={(e) => setRespuestas({ ...respuestas, horizonte_anios: e.target.value })} />
              </label>
              <label>
                Liquidez
                <select value={respuestas.necesidad_liquidez} onChange={(e) => setRespuestas({ ...respuestas, necesidad_liquidez: e.target.value })}>
                  {Object.entries(LIQUIDEZ).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </label>
              <label>
                Conocimiento de inversiones
                <select value={respuestas.conocimiento} onChange={(e) => setRespuestas({ ...respuestas, conocimiento: e.target.value })}>
                  {Object.entries(CONOCIMIENTO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </label>
            </div>
            <fieldset className="datil-field-block">
              <legend>Instrumentos que no quieres en tu cartera (opcional)</legend>
              <div className="datil-form-row">
                {Object.entries(CLASES).map(([k, v]) => (
                  <label key={k}>
                    <input type="checkbox" checked={clases.includes(k)} onChange={(e) => setClases(e.target.checked ? [...clases, k] : clases.filter((c) => c !== k))} />
                    {v}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="datil-form-row">
              <label>
                <input type="checkbox" checked={esg} onChange={(e) => setEsg(e.target.checked)} />
                Prefiero inversiones con criterios ambientales y sociales (ESG)
              </label>
            </div>
            <div className="datil-form-row">
              <label>
                <input type="checkbox" checked={consentimiento} onChange={(e) => setConsentimiento(e.target.checked)} required />
                Confirmo que mis respuestas son ciertas y autorizo que Datil las use para evaluar la idoneidad de mis compras.
              </label>
            </div>
            <div className="datil-actions">
              <button className="datil-btn datil-btn-primary" disabled={enviando || !consentimiento}>{enviando ? "Guardando..." : "Guardar perfil"}</button>
              {perfil && <button type="button" className="datil-btn datil-btn-secondary" onClick={() => setEditando(false)}>Cancelar</button>}
            </div>
          </form>
        </section>
      )}
      {error && <p className="datil-error" role="alert">{error}</p>}

      {historial.length > 0 && (
        <section className="datil-card">
          <h2>Historial</h2>
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead>
                <tr><th>Fecha</th><th>Categoría</th><th className="datil-col-num">Puntaje</th><th>Fuente</th><th>Vigente hasta</th><th>Metodología</th></tr>
              </thead>
              <tbody>
                {historial.map((h) => (
                  <tr key={h.id}>
                    <td>{fecha(h.creado_en)}</td>
                    <td>{CATEGORIA[h.categoria]}</td>
                    <td className="datil-col-num">{h.puntaje}</td>
                    <td>{h.fuente}</td>
                    <td>{fecha(h.vigente_hasta)}</td>
                    <td>{h.metodologia.version}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
