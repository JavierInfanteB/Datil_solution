import { Fragment, useEffect, useState } from "react";
import apiClient from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { apiError } from "../utils/errors";
import { formatDateTime } from "../utils/format";

// Monitoreo de la cartera y alertas con ciclo de atención y plazo (RF-08).
//  - Cliente: revisa su cartera y ve sus alertas.
//  - Consultor y administrador: bandeja ordenada por prioridad, resumen de plazos y atención con nota de evidencia.
const PRIORIDAD = { critica: "Crítica", alta: "Alta", media: "Media", baja: "Baja" };
const ESTADO = { abierta: "Abierta", en_atencion: "En atención", resuelta: "Resuelta", descartada: "Descartada" };
const PLAZO = { en_plazo: "En plazo", vencida: "Vencida", cumplida: "Atendida a tiempo", incumplida: "Atendida tarde" };
const REGLA = {
  CONCENTRACION_EMISOR: "Concentración en un emisor", LIMITE_DIVISA: "Exposición a moneda extranjera", DESVIACION_PERFIL: "Fuera del perfil de riesgo",
  SIN_PERFIL: "Sin perfil de riesgo", PERFIL_VENCIDO: "Perfil de riesgo vencido", PERFIL_POR_VENCER: "Perfil por vencer", CAIDA_MAXIMA: "Caída del patrimonio",
  VENCIMIENTO_BONO: "Bono por vencer", EVENTO_CORPORATIVO: "Evento corporativo próximo",
};
const MIN_NOTA = 10;

const Prioridad = ({ valor }) => <span className={`datil-prio datil-prio-${valor}`}>{PRIORIDAD[valor] ?? valor}</span>;
const plazoTexto = (a) => `${PLAZO[a.sla] ?? a.sla}${["en_plazo", "vencida"].includes(a.sla) ? ` · vence ${formatDateTime(a.vence_sla_en)}` : ""}`;

function Historial({ id }) {
  const [alerta, setAlerta] = useState(null);
  useEffect(() => {
    apiClient.get(`/api/monitoring/alerts/${id}`).then(({ data }) => setAlerta(data)).catch(() => setAlerta({ eventos: [] }));
  }, [id]);
  if (!alerta) return <p role="status">Cargando historial...</p>;
  if (alerta.eventos.length === 0) return <p className="datil-period-tag">Todavía no se atiende.</p>;
  return (
    <ul>
      {alerta.eventos.map((e, i) => (
        <li key={i}>
          {formatDateTime(e.creado_en)}: {ESTADO[e.estado_anterior] ?? "Nueva"} → {ESTADO[e.estado_nuevo]} por {e.por ?? "sistema"}{e.nota ? ` — ${e.nota}` : ""}
        </li>
      ))}
    </ul>
  );
}

function TablaAlertas({ alertas, gestion, onCambio }) {
  const [abierta, setAbierta] = useState(null);
  const [nota, setNota] = useState("");
  const [error, setError] = useState("");

  const cambiar = (id, status) => {
    setError("");
    apiClient
      .post(`/api/monitoring/alerts/${id}/status`, { status, note: nota.trim() || undefined })
      .then(() => {
        setNota("");
        setAbierta(null);
        onCambio();
      })
      .catch((err) => setError(apiError(err, "No se pudo cambiar el estado.")));
  };

  if (alertas.length === 0) return <p>No hay alertas.</p>;
  return (
    <>
      {error && <p className="datil-error" role="alert">{error}</p>}
      <div className="datil-table-wrap" tabIndex={0}>
        <table className="datil-table">
          <thead>
            <tr><th>Prioridad</th>{gestion && <th>Cliente</th>}<th>Alerta</th><th>Estado</th><th>Plazo</th><th></th></tr>
          </thead>
          <tbody>
            {alertas.map((a) => {
              const cerrada = a.estado === "resuelta" || a.estado === "descartada";
              return (
                <Fragment key={a.id}>
                  <tr>
                    <td><Prioridad valor={a.prioridad} /></td>
                    {gestion && <td>{a.cliente}</td>}
                    <td><strong>{REGLA[a.regla] ?? a.regla}</strong><br />{a.mensaje}</td>
                    <td>{ESTADO[a.estado]}</td>
                    <td>{plazoTexto(a)}</td>
                    <td>
                      <button className="datil-btn datil-btn-secondary" aria-expanded={abierta === a.id} onClick={() => { setAbierta(abierta === a.id ? null : a.id); setNota(""); }}>
                        {gestion && !cerrada ? "Atender" : "Historial"}
                      </button>
                    </td>
                  </tr>
                  {abierta === a.id && (
                    <tr>
                      <td colSpan={gestion ? 6 : 5}>
                        <Historial id={a.id} />
                        {gestion && !cerrada && (
                          <>
                            <label className="datil-field-block">
                              Nota de evidencia (mínimo {MIN_NOTA} caracteres; obligatoria para cerrar)
                              <textarea rows={2} value={nota} onChange={(e) => setNota(e.target.value)} />
                            </label>
                            <div className="datil-actions">
                              {a.estado === "abierta" && <button className="datil-btn datil-btn-secondary" onClick={() => cambiar(a.id, "en_atencion")}>Tomar</button>}
                              <button className="datil-btn datil-btn-primary" disabled={nota.trim().length < MIN_NOTA} onClick={() => cambiar(a.id, "resuelta")}>Resolver</button>
                              <button className="datil-btn datil-btn-secondary" disabled={nota.trim().length < MIN_NOTA} onClick={() => cambiar(a.id, "descartada")}>Descartar</button>
                            </div>
                          </>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Escaneo({ cliente, onListo }) {
  const [resultado, setResultado] = useState(null);
  const [error, setError] = useState("");
  const [buscando, setBuscando] = useState(false);

  const revisar = () => {
    setError("");
    setResultado(null);
    setBuscando(true);
    apiClient
      .post("/api/monitoring/scan", cliente ? { client: cliente } : {})
      .then(({ data }) => {
        setResultado(data);
        onListo();
      })
      .catch((err) => setError(apiError(err, "No se pudo revisar la cartera.")))
      .finally(() => setBuscando(false));
  };

  return (
    <>
      <div className="datil-actions">
        <button className="datil-btn datil-btn-primary" disabled={buscando || (cliente !== undefined && !cliente)} onClick={revisar}>
          {buscando ? "Revisando..." : "Revisar cartera ahora"}
        </button>
      </div>
      {resultado && (
        <p className="datil-success" role="status">
          Se evaluaron {resultado.evaluadas} condiciones; {resultado.nuevas.length === 0 ? "no hay alertas nuevas." : `${resultado.nuevas.length} alertas nuevas.`}
        </p>
      )}
      {error && <p className="datil-error" role="alert">{error}</p>}
    </>
  );
}

function Resumen({ sla }) {
  if (!sla) return null;
  const celdas = [["Alertas con plazo", sla.total], ["Atendidas a tiempo", sla.cumplidas], ["Atendidas tarde", sla.incumplidas], ["Vencidas sin atender", sla.vencidas], ["En plazo", sla.en_plazo]];
  return (
    <>
      <div className="datil-summary-grid">
        {celdas.map(([texto, valor]) => <div key={texto}><span className="datil-label">{texto}</span><strong>{valor}</strong></div>)}
        <div><span className="datil-label">Atención oportuna</span><strong>{sla.porcentaje_oportuno == null ? "N/D" : `${sla.porcentaje_oportuno}%`}</strong></div>
      </div>
    </>
  );
}

function VistaCliente() {
  const [estado, setEstado] = useState("abiertas");
  const [alertas, setAlertas] = useState(null);
  const [error, setError] = useState("");
  const cargar = () =>
    apiClient
      .get("/api/monitoring/alerts", { params: { state: estado } })
      .then(({ data }) => setAlertas(data.alerts))
      .catch((err) => setError(apiError(err, "No se pudieron cargar las alertas.")));
  useEffect(() => {
    cargar();
  }, [estado]);

  return (
    <section className="datil-card">
      <h2>Alertas de mi cartera</h2>
      <p className="datil-period-tag">Se revisa si tu cartera se concentra demasiado, se sale de tu perfil, cae mucho o tiene bonos por vencer.</p>
      <Escaneo onListo={cargar} />
      <div className="datil-form-row">
        <label>
          Mostrar
          <select value={estado} onChange={(e) => setEstado(e.target.value)}>
            <option value="abiertas">Abiertas</option><option value="cerradas">Cerradas</option><option value="todas">Todas</option>
          </select>
        </label>
      </div>
      {error && <p className="datil-error" role="alert">{error}</p>}
      {alertas === null ? <p role="status">Cargando...</p> : <TablaAlertas alertas={alertas} gestion={false} onCambio={cargar} />}
    </section>
  );
}

function VistaGestion() {
  const [alertas, setAlertas] = useState(null);
  const [sla, setSla] = useState(null);
  const [cliente, setCliente] = useState("");
  const [error, setError] = useState("");
  const cargar = () =>
    Promise.all([apiClient.get("/api/monitoring/inbox"), apiClient.get("/api/monitoring/sla")])
      .then(([bandeja, plazos]) => {
        setAlertas(bandeja.data.alerts);
        setSla(plazos.data);
      })
      .catch((err) => setError(apiError(err, "No se pudo cargar la bandeja.")));
  useEffect(() => {
    cargar();
  }, []);

  return (
    <>
      <section className="datil-card">
        <h2>Cumplimiento de plazos</h2>
        <Resumen sla={sla} />
      </section>
      <section className="datil-card">
        <h2>Bandeja de alertas abiertas</h2>
        <p className="datil-period-tag">Ordenadas por prioridad y por el vencimiento de su plazo.</p>
        {error && <p className="datil-error" role="alert">{error}</p>}
        {alertas === null ? <p role="status">Cargando...</p> : <TablaAlertas alertas={alertas} gestion onCambio={cargar} />}
      </section>
      <section className="datil-card">
        <h2>Revisar la cartera de un cliente</h2>
        <div className="datil-form-row">
          <label>
            Usuario del cliente
            <input value={cliente} onChange={(e) => setCliente(e.target.value.trim())} autoComplete="off" />
          </label>
        </div>
        <Escaneo cliente={cliente} onListo={cargar} />
      </section>
    </>
  );
}

export default function Monitoreo() {
  const { user } = useAuth();
  return user?.role === "usuario" ? <VistaCliente /> : <VistaGestion />;
}
