import { useEffect, useState } from "react";
import apiClient from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { apiError } from "../utils/errors";
import { formatCurrency, formatDateTime, pct, trendClass } from "../utils/format";

// Tablero por rol (RF-08). Cada quien ve lo suyo y la fecha de corte de la que salen sus cifras:
//  - Cliente: su patrimonio, su rendimiento de 30 días y lo que le toca hacer hoy.
//  - Consultor: sus clientes con semáforo (a quién atender primero y por qué), con filtros y exportación.
//  - Administrador: todos los clientes y, además, la salud de la operación.
const SEMAFORO = { rojo: "Atender ya", amarillo: "Por resolver", verde: "Al día" };
const PERFIL = { sin_perfil: "Sin perfil", vigente: "Vigente", por_vencer: "Por vencer", vencido: "Vencido" };
const CONCILIACION = { sin_conciliar: "Sin conciliar", conciliada: "Conciliada", con_diferencias: "Con diferencias" };
const MOTIVO = {
  ALERTAS_CRITICAS: "Alertas críticas", PLAZO_VENCIDO: "Plazo de una alerta vencido", DIFERENCIA_DE_CONCILIACION: "Diferencia de conciliación",
  SIN_PERFIL: "Sin perfil de riesgo", PERFIL_VENCIDO: "Perfil vencido", PERFIL_POR_VENCER: "Perfil por vencer",
  ALERTAS_ABIERTAS: "Alertas abiertas", SIN_CORTE: "Sin corte de valoración", CORTE_PARCIAL: "Corte con precios faltantes",
};
const EVENTO = { dividendo: "Dividendo", split: "Split", otro: "Otro" };
const ESTADO_FUENTE = { sin_datos: "Sin llamadas", operativa: "Operativa", degradada: "Degradada", caida: "Caída" };
const FUENTE = { banxico: "Banxico (tasas)", yahoo: "Yahoo Finance (precios)" };
const CLASE_FUENTE = { operativa: "datil-up", degradada: "datil-prio datil-prio-media", caida: "datil-prio datil-prio-critica" };

const criticas = (n) => `${n} ${n === 1 ? "crítica" : "críticas"}`;
const Semaforo = ({ valor }) => <span className={`datil-semaforo datil-semaforo-${valor}`}>{SEMAFORO[valor]}</span>;
const Celda = ({ texto, valor, clase }) => (
  <div><span className="datil-label">{texto}</span><strong className={clase}>{valor}</strong></div>
);

// ------------------------------------------------------------------------------------------------- cliente

function VistaCliente({ goToModule }) {
  const [t, setT] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    apiClient.get("/api/tablero").then(({ data }) => setT(data)).catch((err) => setError(apiError(err, "No se pudo cargar tu tablero.")));
  }, []);
  if (error) return <p className="datil-error" role="alert">{error}</p>;
  if (!t) return <p role="status">Cargando tu tablero...</p>;
  const r = t.rendimiento_30d;
  return (
    <>
      <section className="datil-card">
        <h2>Mi tablero</h2>
        <p className="datil-period-tag">
          Fecha de corte: {t.fecha_corte}. Tu cartera se valúa con los precios de hoy
          {t.ultimo_corte ? `; tu último corte guardado es del ${t.ultimo_corte.fecha_corte}.` : "; todavía no tienes un corte guardado."}
        </p>
        <div className="datil-summary-grid">
          <Celda texto="Patrimonio" valor={formatCurrency(t.patrimonio.total)} />
          <Celda texto="Invertido" valor={formatCurrency(t.patrimonio.invertido)} />
          <Celda texto="Efectivo" valor={formatCurrency(t.patrimonio.efectivo)} />
          <Celda texto="Posiciones" valor={t.patrimonio.posiciones} />
        </div>
        {t.patrimonio.incompleto && <p className="datil-notice">Faltan precios de algunas posiciones: el patrimonio puede no estar completo.</p>}
      </section>

      <section className="datil-card">
        <h2>Rendimiento de los últimos 30 días</h2>
        {r ? (
          <>
            <p className="datil-period-tag">Del {r.desde} al {r.hasta}. Son resultados ya ocurridos; no indican que vayan a repetirse.</p>
            <div className="datil-summary-grid">
              <Celda texto="Ganancia o pérdida" valor={formatCurrency(r.ganancia)} clase={trendClass(r.ganancia)} />
              <Celda texto="Rendimiento ponderado por tiempo" valor={pct(r.twr == null ? null : r.twr * 100)} clase={trendClass(r.twr)} />
              <Celda texto="Aportaciones" valor={formatCurrency(r.aportaciones)} />
              <Celda texto="Retiros" valor={formatCurrency(r.retiros)} />
            </div>
          </>
        ) : (
          <p>Todavía no hay suficientes cortes guardados para calcular tu rendimiento.</p>
        )}
      </section>

      {t.eventos.length > 0 && (
        <section className="datil-card">
          <h2>Eventos corporativos de lo que tienes</h2>
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Fecha ex</th><th>Instrumento</th><th>Evento</th><th>Detalle</th></tr></thead>
              <tbody>
                {t.eventos.map((e) => (
                  <tr key={e.id}>
                    <td>{e.fecha_ex}</td><td>{e.simbolo}</td><td>{EVENTO[e.evento]}</td>
                    <td>{e.evento === "dividendo" ? `${e.monto} ${e.moneda} por título` : e.evento === "split" ? `${e.factor} títulos por cada uno` : e.nota}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="datil-card">
        <h2>Lo que te toca hoy</h2>
        {t.pendientes.length === 0 ? (
          <p className="datil-success" role="status">Estás al día: no tienes pendientes.</p>
        ) : (
          <ul className="datil-pendientes">
            {t.pendientes.map((p) => (
              <li key={p.codigo}>
                {p.mensaje}{" "}
                {p.destino && <button className="datil-btn datil-btn-secondary" onClick={() => goToModule(p.destino)}>Ir</button>}
              </li>
            ))}
          </ul>
        )}
        <p className="datil-period-tag">
          Conciliación de tus registros: {CONCILIACION[t.conciliacion.estado]}
          {t.conciliacion.ejecutada_en ? ` (${formatDateTime(t.conciliacion.ejecutada_en)})` : ""}.
        </p>
      </section>
    </>
  );
}

// ------------------------------------------------------------------------------------------------- supervisión

function Operacion({ op }) {
  const sla = op.sla;
  const celdas = [["Alertas con plazo", sla.total], ["Atendidas a tiempo", sla.cumplidas], ["Atendidas tarde", sla.incumplidas], ["Vencidas sin atender", sla.vencidas]];
  return (
    <section className="datil-card">
      <h2>Salud de la operación</h2>
      <div className="datil-summary-grid">
        {celdas.map(([texto, valor]) => <Celda key={texto} texto={texto} valor={valor} />)}
        <Celda texto="Atención oportuna" valor={sla.porcentaje_oportuno == null ? "N/D" : `${sla.porcentaje_oportuno}%`} />
      </div>
      <p className="datil-period-tag">
        Última conciliación: {op.ultima_conciliacion ? `${formatDateTime(op.ultima_conciliacion.ejecutada_en)}, ${op.ultima_conciliacion.criticas} ${op.ultima_conciliacion.criticas === 1 ? "diferencia crítica" : "diferencias críticas"} de ${op.ultima_conciliacion.revisadas} revisadas` : "nunca se ha corrido"}.
        {" "}Última carga: {op.ultima_carga ? `${formatDateTime(op.ultima_carga.creado_en)} (${op.ultima_carga.tipo}, ${op.ultima_carga.estado})` : "ninguna"}.
      </p>
      {op.incidentes_abiertos.length > 0 && (
        <div className="datil-error" role="alert">
          {op.incidentes_abiertos.map((i) => (
            <p key={i.fuente}>
              Incidente abierto: {FUENTE[i.fuente] ?? i.fuente} está {i.gravedad === "caida" ? "caída" : "degradada"} desde {formatDateTime(i.desde)} ({i.tasa_fallas_pct}% de fallas al registrarse; el estado actual está en la tabla).
            </p>
          ))}
        </div>
      )}
      {op.integraciones && (
        <div className="datil-table-wrap" tabIndex={0}>
          <table className="datil-table">
            <thead><tr><th>Fuente de datos</th><th>Estado</th><th className="datil-col-num">% de fallas ({op.integraciones.ventana_horas} h)</th><th>Última exitosa</th></tr></thead>
            <tbody>
              {op.integraciones.fuentes.map((f) => (
                <tr key={f.fuente}>
                  <td>{FUENTE[f.fuente] ?? f.fuente}</td>
                  <td><span className={CLASE_FUENTE[f.estado]}>{ESTADO_FUENTE[f.estado] ?? f.estado}</span></td>
                  <td className="datil-col-num">{f.tasa_fallas_pct == null ? "N/D" : `${f.tasa_fallas_pct}%`}</td>
                  <td>{f.ultima_exitosa ? formatDateTime(f.ultima_exitosa) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="datil-period-tag">
        Metodologías vigentes: {op.metodologias.map((m) => `${m.clave} ${m.version}`).join(", ")}.
      </p>
    </section>
  );
}

function Exportar({ filtros, onError }) {
  const [huella, setHuella] = useState(null);
  const bajar = (formato) => {
    onError("");
    apiClient
      .get("/api/tablero/export", { params: { ...filtros, format: formato }, responseType: "blob" })
      .then((resp) => {
        const nombre = /filename="([^"]+)"/.exec(resp.headers["content-disposition"] ?? "")?.[1] ?? `tablero.${formato}`;
        const url = URL.createObjectURL(resp.data);
        const enlace = Object.assign(document.createElement("a"), { href: url, download: nombre });
        document.body.appendChild(enlace);
        enlace.click();
        enlace.remove();
        URL.revokeObjectURL(url);
        setHuella({ nombre, sha: resp.headers["x-content-sha256"], filas: resp.headers["x-row-count"] });
      })
      .catch((err) => onError(apiError(err, "No se pudo exportar el tablero.")));
  };
  return (
    <>
      <div className="datil-actions">
        <button className="datil-btn datil-btn-secondary" onClick={() => bajar("csv")}>Exportar CSV</button>
        <button className="datil-btn datil-btn-secondary" onClick={() => bajar("json")}>Exportar JSON</button>
      </div>
      {huella && (
        <p className="datil-success" role="status">
          {huella.nombre}: {huella.filas} filas. Huella SHA-256: <span className="datil-hash">{huella.sha}</span>
        </p>
      )}
    </>
  );
}

function VistaSupervision({ esAdmin }) {
  const [filtros, setFiltros] = useState({ state: "", profile: "", client: "", consultant: "" });
  const [aplicados, setAplicados] = useState(filtros);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelado = false;
    const params = Object.fromEntries(Object.entries(aplicados).filter(([, v]) => v));
    apiClient
      .get("/api/tablero", { params })
      .then(({ data }) => !cancelado && (setData(data), setError("")))
      .catch((err) => !cancelado && setError(apiError(err, "No se pudo cargar el tablero.")));
    return () => {
      cancelado = true;
    };
  }, [aplicados]);

  const cambiar = (campo) => (e) => setFiltros({ ...filtros, [campo]: e.target.value.trim() });
  const aplicar = (e) => {
    e.preventDefault();
    setAplicados(filtros);
  };
  const usados = Object.fromEntries(Object.entries(aplicados).filter(([k, v]) => v && (esAdmin || k !== "consultant")));

  if (!data) return error ? <p className="datil-error" role="alert">{error}</p> : <p role="status">Cargando el tablero...</p>;
  const t = data.totales;
  return (
    <>
      <section className="datil-card">
        <h2>{esAdmin ? "Tablero de la operación" : "Tablero de mis clientes"}</h2>
        <p className="datil-period-tag">
          Fecha de corte: {data.fecha_corte}. Cada cliente se muestra con su último corte de valoración guardado y la fecha de ese corte.
        </p>
        <div className="datil-summary-grid">
          <Celda texto="Clientes" valor={t.clientes} />
          <Celda texto="Atender ya" valor={t.por_semaforo.rojo} />
          <Celda texto="Por resolver" valor={t.por_semaforo.amarillo} />
          <Celda texto="Al día" valor={t.por_semaforo.verde} />
          <Celda texto="Patrimonio al corte" valor={formatCurrency(t.patrimonio_mxn)} />
          <Celda texto="Alertas abiertas" valor={`${t.alertas_abiertas} (${criticas(t.alertas_criticas)})`} />
          <Celda texto="Plazos vencidos" valor={t.alertas_vencidas_sla} />
          <Celda texto="Perfiles por atender" valor={t.perfiles_por_atender} />
        </div>
      </section>

      {data.operacion && <Operacion op={data.operacion} />}

      <section className="datil-card">
        <h2>Clientes</h2>
        <form className="datil-form-row" onSubmit={aplicar}>
          <label>
            Semáforo
            <select value={filtros.state} onChange={cambiar("state")}>
              <option value="">Todos</option>
              {Object.entries(SEMAFORO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label>
            Perfil de riesgo
            <select value={filtros.profile} onChange={cambiar("profile")}>
              <option value="">Todos</option>
              {Object.entries(PERFIL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label>
            Usuario del cliente
            <input value={filtros.client} onChange={cambiar("client")} autoComplete="off" />
          </label>
          {esAdmin && (
            <label>
              Usuario del consultor
              <input value={filtros.consultant} onChange={cambiar("consultant")} autoComplete="off" />
            </label>
          )}
          <button className="datil-btn datil-btn-primary">Aplicar filtros</button>
        </form>
        {error && <p className="datil-error" role="alert">{error}</p>}
        <p className="datil-period-tag">Mostrando {data.mostrando} de {t.clientes}. Primero los que piden atención, y entre ellos el mayor patrimonio.</p>
        {data.clientes.length === 0 ? (
          <p>Ningún cliente coincide con los filtros.</p>
        ) : (
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead>
                <tr>
                  <th>Semáforo</th><th>Cliente</th>{esAdmin && <th>Consultor</th>}
                  <th className="datil-col-num">Patrimonio</th><th>Corte</th><th className="datil-col-num">Alertas</th>
                  <th>Perfil</th><th>Conciliación</th><th>Por qué</th>
                </tr>
              </thead>
              <tbody>
                {data.clientes.map((c) => (
                  <tr key={c.usuario}>
                    <td><Semaforo valor={c.semaforo} /></td>
                    <td>{c.nombre}<span className="datil-period-tag"> {c.usuario}</span></td>
                    {esAdmin && <td>{c.consultor ?? <span className="datil-period-tag">Sin consultor</span>}</td>}
                    <td className="datil-col-num">{formatCurrency(c.patrimonio_mxn)}</td>
                    <td>{c.fecha_corte ?? "—"}{c.calidad_corte === "parcial" ? " (parcial)" : ""}</td>
                    <td className="datil-col-num">
                      {c.alertas.abiertas}{c.alertas.por_prioridad.critica ? ` (${criticas(c.alertas.por_prioridad.critica)})` : ""}
                      {c.alertas.vencidas_sla ? `, ${c.alertas.vencidas_sla} ${c.alertas.vencidas_sla === 1 ? "vencida" : "vencidas"}` : ""}
                    </td>
                    <td>{PERFIL[c.perfil.estado]}{c.perfil.categoria ? ` · ${c.perfil.categoria}` : ""}</td>
                    <td>{CONCILIACION[c.conciliacion]}</td>
                    <td>{c.motivos.length ? c.motivos.map((m) => MOTIVO[m] ?? m).join(", ") : "Nada pendiente"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Exportar filtros={usados} onError={setError} />
      </section>
    </>
  );
}

export default function Tablero({ goToModule }) {
  const { user } = useAuth();
  if (user?.role === "usuario") return <VistaCliente goToModule={goToModule} />;
  return <VistaSupervision esAdmin={user?.role === "admin"} />;
}
