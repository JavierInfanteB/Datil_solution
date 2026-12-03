import { useEffect, useRef, useState } from "react";
import apiClient from "../api/client";
import { apiError } from "../utils/errors";
import { formatDateTime } from "../utils/format";

// Operación del administrador: cargas de archivos (RF-02), conciliación (RF-03), catálogos versionados (RF-09/RF-12)
// y bitácora de auditoría con exportación (RF-11).
const dia = (iso) => (iso ? iso.slice(0, 10) : "—");
const TIPO_CARGA = { precios: "Precios de mercado", movimientos: "Depósitos y retiros", posiciones: "Posiciones del custodio", eventos: "Eventos corporativos" };
const ESTADO_CARGA = { procesada: "Procesada", rechazada: "Rechazada" };
const ORIGEN = { libro: "Libro de operaciones", custodio: "Custodio", efectivo: "Efectivo" };
const METODOLOGIA = {
  valoracion: "Valoración", rendimiento: "Rendimiento", idoneidad: "Idoneidad", limites: "Límites y alertas",
};

// ------------------------------------------------------------------------------------------------- cargas

function Cargas() {
  const [tipo, setTipo] = useState("precios");
  const [archivo, setArchivo] = useState(null);
  const [resultado, setResultado] = useState(null);
  const [historial, setHistorial] = useState([]);
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const entrada = useRef(null);

  const cargar = () => apiClient.get("/api/ingestion/uploads").then(({ data }) => setHistorial(data.uploads)).catch(() => {});
  useEffect(() => {
    cargar();
  }, []);

  const enviar = (e) => {
    e.preventDefault();
    if (!archivo) return;
    setError("");
    setResultado(null);
    setEnviando(true);
    const forma = new FormData();
    forma.append("type", tipo);
    forma.append("file", archivo);
    apiClient
      .post("/api/ingestion/uploads", forma)
      .then(({ data }) => setResultado(data))
      // Un archivo rechazado (422) trae su detalle con los errores fila por fila: se muestra, no es una falla del servidor.
      .catch((err) => (err.response?.status === 422 ? setResultado(err.response.data) : setError(apiError(err, "No se pudo enviar el archivo."))))
      .finally(() => {
        setEnviando(false);
        setArchivo(null);
        if (entrada.current) entrada.current.value = "";
        cargar();
      });
  };

  return (
    <>
      <section className="datil-card">
        <h2>Cargar un archivo</h2>
        <p className="datil-period-tag">
          Acepta .csv o .json de hasta 2 MB. Si el archivo trae errores no se guarda nada y se te dice qué fila y qué campo corregir. Un archivo repetido no se vuelve a procesar.
        </p>
        <form onSubmit={enviar}>
          <div className="datil-form-row">
            <label>
              Qué contiene
              <select value={tipo} onChange={(e) => setTipo(e.target.value)}>
                {Object.entries(TIPO_CARGA).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label>
              Archivo
              <input ref={entrada} type="file" accept=".csv,.json" required onChange={(e) => setArchivo(e.target.files[0] ?? null)} />
            </label>
          </div>
          <div className="datil-actions"><button className="datil-btn datil-btn-primary" disabled={enviando || !archivo}>{enviando ? "Enviando..." : "Cargar"}</button></div>
        </form>
        {error && <p className="datil-error" role="alert">{error}</p>}
        {resultado && (
          <div role="status">
            {resultado.repetida && <p className="datil-notice">Este archivo ya se había cargado antes: no se procesó otra vez.</p>}
            <p className={resultado.estado === "procesada" ? "datil-success" : "datil-error"}>
              {ESTADO_CARGA[resultado.estado] ?? resultado.estado}: {resultado.filas_total} filas leídas, {resultado.filas_aceptadas} aceptadas, {resultado.filas_duplicadas} duplicadas, {resultado.errores_total} errores encontrados.
            </p>
            {resultado.errores?.length > 0 && (
              <div className="datil-table-wrap" tabIndex={0}>
                <table className="datil-table">
                  <thead><tr><th className="datil-col-num">Fila</th><th>Campo</th><th>Problema</th></tr></thead>
                  <tbody>{resultado.errores.map((x, i) => <tr key={i}><td className="datil-col-num">{x.fila || "Archivo"}</td><td>{x.campo ?? "—"}</td><td>{x.mensaje}</td></tr>)}</tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>
      <section className="datil-card">
        <h2>Historial de cargas</h2>
        {historial.length === 0 ? <p>Todavía no hay cargas.</p> : (
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Fecha</th><th>Contenido</th><th>Archivo</th><th>Estado</th><th className="datil-col-num">Filas</th><th className="datil-col-num">Aceptadas</th><th className="datil-col-num">Errores</th><th>Enviada por</th></tr></thead>
              <tbody>
                {historial.map((h) => (
                  <tr key={h.id}>
                    <td>{formatDateTime(h.creado_en)}</td><td>{TIPO_CARGA[h.tipo] ?? h.tipo}</td><td>{h.nombre_archivo}</td><td>{ESTADO_CARGA[h.estado] ?? h.estado}</td>
                    <td className="datil-col-num">{h.filas_total}</td><td className="datil-col-num">{h.filas_aceptadas}</td><td className="datil-col-num">{h.errores_total}</td><td>{h.enviado_por ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

// ------------------------------------------------------------------------------------------------- conciliación

function Conciliacion() {
  const [corrida, setCorrida] = useState(null);
  const [historial, setHistorial] = useState([]);
  const [error, setError] = useState("");
  const [corriendo, setCorriendo] = useState(false);

  const cargar = () => apiClient.get("/api/reconciliation/runs").then(({ data }) => setHistorial(data.runs)).catch(() => {});
  useEffect(() => {
    cargar();
  }, []);

  const correr = () => {
    setError("");
    setCorriendo(true);
    apiClient
      .post("/api/reconciliation/runs")
      .then(({ data }) => setCorrida(data))
      .catch((err) => setError(apiError(err, "No se pudo conciliar.")))
      .finally(() => {
        setCorriendo(false);
        cargar();
      });
  };
  const abrir = (id) => apiClient.get(`/api/reconciliation/runs/${id}`).then(({ data }) => setCorrida(data)).catch((err) => setError(apiError(err, "No se pudo abrir la conciliación.")));

  return (
    <>
      <section className="datil-card">
        <h2>Conciliación</h2>
        <p className="datil-period-tag">
          Compara el libro de operaciones contra las posiciones guardadas, las posiciones contra el último estado del custodio cargado y el efectivo contra sus movimientos. Cada corrida queda guardada con lo que encontró.
        </p>
        <div className="datil-actions"><button className="datil-btn datil-btn-primary" disabled={corriendo} onClick={correr}>{corriendo ? "Conciliando..." : "Conciliar ahora"}</button></div>
        {error && <p className="datil-error" role="alert">{error}</p>}
      </section>

      {corrida && (
        <section className="datil-card">
          <h2>Conciliación #{corrida.id}</h2>
          <div className="datil-summary-grid">
            <div><span className="datil-label">Ejecutada</span><strong>{formatDateTime(corrida.ejecutada_en)}</strong></div>
            <div><span className="datil-label">Estado del custodio al</span><strong>{dia(corrida.fecha_corte_custodio)}</strong></div>
            <div><span className="datil-label">Revisadas</span><strong>{corrida.revisadas}</strong></div>
            <div><span className="datil-label">Coinciden</span><strong>{corrida.coinciden}</strong></div>
            <div><span className="datil-label">Críticas</span><strong className={corrida.criticas ? "datil-down" : "datil-up"}>{corrida.criticas}</strong></div>
          </div>
          {corrida.excepciones.length === 0 ? <p className="datil-success">Todo coincide.</p> : (
            <div className="datil-table-wrap" tabIndex={0}>
              <table className="datil-table">
                <thead><tr><th>Origen</th><th>Cliente</th><th>Instrumento</th><th>Excepción</th><th className="datil-col-num">Esperado</th><th className="datil-col-num">Encontrado</th><th>Detalle</th></tr></thead>
                <tbody>
                  {corrida.excepciones.map((x, i) => (
                    <tr key={i}>
                      <td>{ORIGEN[x.origen] ?? x.origen}</td><td>{x.usuario}</td><td>{x.simbolo ?? "—"}</td><td>{x.tipo}</td>
                      <td className="datil-col-num">{x.esperado ?? "—"}</td><td className="datil-col-num">{x.encontrado ?? "—"}</td><td>{x.mensaje}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <section className="datil-card">
        <h2>Conciliaciones anteriores</h2>
        {historial.length === 0 ? <p>Todavía no hay conciliaciones.</p> : (
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Fecha</th><th>Ejecutada por</th><th className="datil-col-num">Revisadas</th><th className="datil-col-num">Críticas</th><th></th></tr></thead>
              <tbody>
                {historial.map((h) => (
                  <tr key={h.id}>
                    <td>{formatDateTime(h.ejecutada_en)}</td><td>{h.ejecutada_por ?? "—"}</td>
                    <td className="datil-col-num">{h.revisadas}</td><td className="datil-col-num">{h.criticas}</td>
                    <td><button className="datil-btn datil-btn-secondary" onClick={() => abrir(h.id)}>Ver</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

// ------------------------------------------------------------------------------------------------- catálogos

function Calendario() {
  const [anio, setAnio] = useState(new Date().getFullYear());
  const [dias, setDias] = useState([]);
  const [nuevo, setNuevo] = useState({ date: "", description: "" });
  const [error, setError] = useState("");
  const cargar = () => apiClient.get("/api/catalogs/calendar", { params: { year: anio } }).then(({ data }) => setDias(data.holidays)).catch((err) => setError(apiError(err, "No se pudo cargar el calendario.")));
  useEffect(() => {
    cargar();
  }, [anio]);

  const agregar = (e) => {
    e.preventDefault();
    setError("");
    apiClient
      .post("/api/catalogs/calendar", nuevo)
      .then(() => {
        setNuevo({ date: "", description: "" });
        return cargar();
      })
      .catch((err) => setError(apiError(err, "No se pudo agregar el día.")));
  };

  return (
    <section className="datil-card">
      <h2>Calendario de días inhábiles</h2>
      <div className="datil-form-row">
        <label>Año<input type="number" min="2000" max="2100" value={anio} onChange={(e) => setAnio(Number(e.target.value) || anio)} /></label>
      </div>
      {dias.length === 0 ? <p>No hay días inhábiles registrados en {anio}.</p> : <ul>{dias.map((d) => <li key={d.fecha}>{dia(d.fecha)}: {d.descripcion}</li>)}</ul>}
      <form onSubmit={agregar}>
        <div className="datil-form-row">
          <label>Fecha<input type="date" required value={nuevo.date} onChange={(e) => setNuevo({ ...nuevo, date: e.target.value })} /></label>
          <label>Descripción<input required maxLength={100} value={nuevo.description} onChange={(e) => setNuevo({ ...nuevo, description: e.target.value })} /></label>
        </div>
        <div className="datil-actions"><button className="datil-btn datil-btn-secondary">Agregar día inhábil</button></div>
      </form>
      {error && <p className="datil-error" role="alert">{error}</p>}
    </section>
  );
}

function NuevaVersion({ metodologia, onListo }) {
  const [cambios, setCambios] = useState("{\n  \n}");
  const [cambio, setCambio] = useState("minor");
  const [justificacion, setJustificacion] = useState("");
  const [error, setError] = useState("");
  const [exito, setExito] = useState("");

  const enviar = (e) => {
    e.preventDefault();
    setError("");
    setExito("");
    let parametros;
    try {
      parametros = JSON.parse(cambios);
    } catch {
      setError("Los parámetros que cambian deben ser un JSON válido, por ejemplo {\"emisor_pct\": 12}.");
      return;
    }
    apiClient
      .post(`/api/catalogs/methodologies/${metodologia.clave}`, { parameters: parametros, change: cambio, justification: justificacion })
      .then(({ data }) => {
        setExito(`Versión ${data.version} vigente desde ahora.`);
        setJustificacion("");
        onListo();
      })
      .catch((err) => setError(apiError(err, "No se pudo crear la versión.")));
  };

  return (
    <form onSubmit={enviar}>
      <h4>Nueva versión de {METODOLOGIA[metodologia.clave] ?? metodologia.clave}</h4>
      <label className="datil-field-block">
        Solo los parámetros que cambian (JSON; el resto se conserva)
        <textarea className="datil-json" rows={4} value={cambios} onChange={(e) => setCambios(e.target.value)} />
      </label>
      <div className="datil-form-row">
        <label>
          Tipo de cambio
          <select value={cambio} onChange={(e) => setCambio(e.target.value)}>
            <option value="patch">Corrección menor (patch)</option><option value="minor">Ajuste de valores (minor)</option><option value="major">Cambio de criterio (major)</option>
          </select>
        </label>
      </div>
      <label className="datil-field-block">
        Justificación (obligatoria)
        <textarea rows={2} value={justificacion} onChange={(e) => setJustificacion(e.target.value)} />
      </label>
      <div className="datil-actions"><button className="datil-btn datil-btn-primary" disabled={justificacion.trim().length < 10}>Publicar versión</button></div>
      {error && <p className="datil-error" role="alert">{error}</p>}
      {exito && <p className="datil-success" role="status">{exito}</p>}
    </form>
  );
}

const MONEDA_VACIA = { code: "", name: "", decimals: 2, active: true, justification: "" };

function Monedas() {
  const [monedas, setMonedas] = useState(null);
  const [form, setForm] = useState(MONEDA_VACIA);
  const [historial, setHistorial] = useState([]);
  const [error, setError] = useState("");
  const [exito, setExito] = useState("");

  const cargar = () => apiClient.get("/api/catalogs/currencies").then(({ data }) => setMonedas(data.currencies)).catch((err) => setError(apiError(err, "No se pudo cargar el catálogo de monedas.")));
  useEffect(() => {
    cargar();
  }, []);

  const editar = (m) => {
    setError("");
    setExito("");
    setForm({ code: m.codigo, name: m.nombre, decimals: m.decimales, active: m.activa, justification: "" });
    apiClient.get(`/api/catalogs/currencies/${m.codigo}`).then(({ data }) => setHistorial(data.versions)).catch(() => setHistorial([]));
  };
  const poner = (campo, valor) => setForm((f) => ({ ...f, [campo]: valor }));

  const enviar = (e) => {
    e.preventDefault();
    setError("");
    setExito("");
    apiClient
      .post("/api/catalogs/currencies", { ...form, decimals: Number(form.decimals) })
      .then(({ data }) => {
        setExito(`${data.codigo} queda ${data.activa ? "activa" : "dada de baja"} desde ahora.`);
        setForm(MONEDA_VACIA);
        setHistorial([]);
        cargar();
      })
      .catch((err) => setError(apiError(err, "No se pudo guardar el cambio.")));
  };

  return (
    <section className="datil-card">
      <h2>Monedas</h2>
      <p className="datil-period-tag">Las acciones solo se compran en monedas activas. Cada cambio abre una versión nueva con su justificación; la moneda base (MXN) y las que usan instrumentos del catálogo no se dan de baja.</p>
      {monedas === null ? <p role="status">Cargando...</p> : (
        <div className="datil-table-wrap" tabIndex={0}>
          <table className="datil-table">
            <thead><tr><th>Código</th><th>Nombre</th><th>Decimales</th><th>Estado</th><th>Vigente desde</th><th>Responsable</th><th></th></tr></thead>
            <tbody>
              {monedas.map((m) => (
                <tr key={m.codigo}>
                  <td>{m.codigo}</td><td>{m.nombre}</td><td>{m.decimales}</td><td>{m.activa ? "Activa" : "Dada de baja"}</td><td>{dia(m.vigente_desde)}</td><td>{m.creada_por ?? "Origen"}</td>
                  <td><button type="button" className="datil-btn datil-btn-secondary" onClick={() => editar(m)}>Cambiar</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form onSubmit={enviar}>
        <h3>{form.code && monedas?.some((m) => m.codigo === form.code) ? `Cambiar ${form.code}` : "Alta de moneda"}</h3>
        <div className="datil-form-row">
          <label>Código (3 letras)<input value={form.code} maxLength={3} onChange={(e) => poner("code", e.target.value.toUpperCase())} /></label>
          <label>Nombre<input value={form.name} maxLength={60} onChange={(e) => poner("name", e.target.value)} /></label>
          <label>Decimales<input type="number" min={0} max={6} value={form.decimals} onChange={(e) => poner("decimals", e.target.value)} /></label>
          <label>Estado<select value={form.active ? "si" : "no"} onChange={(e) => poner("active", e.target.value === "si")}><option value="si">Activa</option><option value="no">Dada de baja</option></select></label>
        </div>
        <label className="datil-field-block">
          Justificación (obligatoria)
          <textarea rows={2} value={form.justification} onChange={(e) => poner("justification", e.target.value)} />
        </label>
        <div className="datil-actions"><button className="datil-btn datil-btn-primary" disabled={form.code.length !== 3 || !form.name.trim() || form.justification.trim().length < 10}>Guardar versión</button></div>
        {error && <p className="datil-error" role="alert">{error}</p>}
        {exito && <p className="datil-success" role="status">{exito}</p>}
      </form>
      {historial.length > 0 && (
        <>
          <h3>Historial de {historial[0].codigo}</h3>
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Desde</th><th>Hasta</th><th>Nombre</th><th>Decimales</th><th>Estado</th><th>Responsable</th><th>Justificación</th></tr></thead>
              <tbody>
                {historial.map((v, i) => (
                  <tr key={i}><td>{dia(v.vigente_desde)}</td><td>{v.vigente_hasta ? dia(v.vigente_hasta) : "Vigente"}</td><td>{v.nombre}</td><td>{v.decimales}</td><td>{v.activa ? "Activa" : "Dada de baja"}</td><td>{v.creada_por ?? "Origen"}</td><td>{v.justificacion}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function Catalogos() {
  const [vigentes, setVigentes] = useState(null);
  const [elegida, setElegida] = useState(null);
  const [versiones, setVersiones] = useState([]);
  const [error, setError] = useState("");

  const cargar = () => apiClient.get("/api/catalogs/methodologies").then(({ data }) => setVigentes(data.methodologies)).catch((err) => setError(apiError(err, "No se pudieron cargar las metodologías.")));
  useEffect(() => {
    cargar();
  }, []);
  useEffect(() => {
    if (!elegida) return;
    apiClient.get(`/api/catalogs/methodologies/${elegida.clave}`).then(({ data }) => setVersiones(data.versions)).catch(() => setVersiones([]));
  }, [elegida, vigentes]);

  return (
    <>
      <section className="datil-card">
        <h2>Metodologías vigentes</h2>
        <p className="datil-period-tag">Los números y umbrales que usa el sistema viven aquí. Cada cambio crea una versión nueva y deja la anterior intacta; los cortes y las alertas guardan con qué versión se hicieron.</p>
        {error && <p className="datil-error" role="alert">{error}</p>}
        {vigentes === null ? <p role="status">Cargando...</p> : (
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Metodología</th><th>Versión</th><th>Vigente desde</th><th>Descripción</th><th></th></tr></thead>
              <tbody>
                {vigentes.map((m) => (
                  <tr key={m.id}>
                    <td>{METODOLOGIA[m.clave] ?? m.clave}</td><td>{m.version}</td><td>{dia(m.vigente_desde)}</td><td>{m.descripcion}</td>
                    <td><button className="datil-btn datil-btn-secondary" aria-pressed={elegida?.clave === m.clave} onClick={() => setElegida(m)}>Abrir</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {elegida && (
        <section className="datil-card">
          <h2>{METODOLOGIA[elegida.clave] ?? elegida.clave}</h2>
          <h3>Parámetros vigentes</h3>
          <pre className="datil-json">{JSON.stringify(vigentes?.find((m) => m.clave === elegida.clave)?.parametros ?? elegida.parametros, null, 2)}</pre>
          <NuevaVersion metodologia={elegida} onListo={cargar} />
          <h3>Historial de versiones</h3>
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Versión</th><th>Desde</th><th>Hasta</th><th>Creada por</th><th>Aprobada por</th></tr></thead>
              <tbody>
                {versiones.map((v) => <tr key={v.id}><td>{v.version}</td><td>{dia(v.vigente_desde)}</td><td>{v.vigente_hasta ? dia(v.vigente_hasta) : "Vigente"}</td><td>{v.creada_por ?? "—"}</td><td>{v.aprobada_por ?? "—"}</td></tr>)}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <Monedas />
      <Calendario />
    </>
  );
}

// ------------------------------------------------------------------------------------------------- integraciones

const ESTADO_FUENTE = { sin_datos: "Sin llamadas", operativa: "Operativa", degradada: "Degradada", caida: "Caída" };
const FUENTE = { banxico: "Banxico (tasas)", yahoo: "Yahoo Finance (precios)" };
const CLASE_FUENTE = { operativa: "datil-up", degradada: "datil-prio datil-prio-media", caida: "datil-prio datil-prio-critica" };
const GRAVEDAD = { degradada: "degradada", caida: "caída" };
const TIPO_INCIDENTE = { apertura: "Se abrió", escalada: "Empeoró", cierre: "Se cerró" };

function Integraciones() {
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState("");
  const cargar = () =>
    apiClient
      .get("/api/integrations/status")
      .then(({ data }) => setDatos(data))
      .catch((err) => setError(apiError(err, "No se pudo consultar el estado de las integraciones.")));
  useEffect(() => {
    cargar();
  }, []);

  return (
    <section className="datil-card">
      <h2>Estado de las integraciones</h2>
      <p className="datil-period-tag">
        Cada consulta a Banxico y a Yahoo Finance se reintenta una vez si falla por algo pasajero (red, servicio saturado) y queda registrada. El estado sale de la tasa de fallas de las últimas {datos?.ventana_horas ?? 24} horas, con los umbrales de la metodología de límites {datos?.metodologia ?? ""}.
      </p>
      <div className="datil-actions"><button className="datil-btn datil-btn-secondary" onClick={cargar}>Actualizar</button></div>
      {error && <p className="datil-error" role="alert">{error}</p>}
      {datos && (
        <>
          {datos.incidentes_abiertos.length === 0 ? (
            <p className="datil-success" role="status">No hay incidentes abiertos.</p>
          ) : (
            <div className="datil-error" role="alert">
              {datos.incidentes_abiertos.map((i) => (
                <p key={i.fuente}>
                  Incidente abierto: {FUENTE[i.fuente] ?? i.fuente} está {GRAVEDAD[i.gravedad]} desde {formatDateTime(i.desde)} ({i.tasa_fallas_pct}% de fallas al registrarse; el estado actual está en la tabla). Los administradores con Telegram enlazado reciben el aviso (ver «Avisados» abajo).
                </p>
              ))}
            </div>
          )}
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Fuente</th><th>Estado</th><th className="datil-col-num">Llamadas</th><th className="datil-col-num">Fallidas</th><th className="datil-col-num">% de fallas</th><th className="datil-col-num">Con reintento</th><th className="datil-col-num">Latencia prom. (ms)</th><th>Última exitosa</th></tr></thead>
              <tbody>
                {datos.fuentes.map((f) => (
                  <tr key={f.fuente}>
                    <td>{FUENTE[f.fuente] ?? f.fuente}</td>
                    <td><span className={CLASE_FUENTE[f.estado]}>{ESTADO_FUENTE[f.estado] ?? f.estado}</span></td>
                    <td className="datil-col-num">{f.llamadas}</td><td className="datil-col-num">{f.fallidas}</td>
                    <td className="datil-col-num">{f.tasa_fallas_pct == null ? "N/D" : `${f.tasa_fallas_pct}%`}</td>
                    <td className="datil-col-num">{f.con_reintento}</td><td className="datil-col-num">{f.latencia_prom_ms ?? "N/D"}</td>
                    <td>{f.ultima_exitosa ? formatDateTime(f.ultima_exitosa) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3>Últimas fallas</h3>
          {datos.fallas.length === 0 ? <p>No hubo fallas en la ventana.</p> : (
            <div className="datil-table-wrap" tabIndex={0}>
              <table className="datil-table">
                <thead><tr><th>Fecha</th><th>Fuente</th><th>Operación</th><th className="datil-col-num">Intentos</th><th>Error</th></tr></thead>
                <tbody>
                  {datos.fallas.map((x, i) => (
                    <tr key={i}><td>{formatDateTime(x.creado_en)}</td><td>{FUENTE[x.fuente] ?? x.fuente}</td><td>{x.operacion}</td><td className="datil-col-num">{x.intentos}</td><td>{x.error}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <h3>Historial de incidentes</h3>
          {datos.incidentes.length === 0 ? <p>Todavía no hubo incidentes.</p> : (
            <div className="datil-table-wrap" tabIndex={0}>
              <table className="datil-table">
                <thead><tr><th>Fecha</th><th>Fuente</th><th>Qué pasó</th><th className="datil-col-num">% de fallas</th><th className="datil-col-num">Avisados</th></tr></thead>
                <tbody>
                  {datos.incidentes.map((x) => (
                    <tr key={x.id}>
                      <td>{formatDateTime(x.creado_en)}</td><td>{FUENTE[x.fuente] ?? x.fuente}</td>
                      <td>{TIPO_INCIDENTE[x.tipo]}{x.gravedad ? ` (${GRAVEDAD[x.gravedad]})` : ""}</td>
                      <td className="datil-col-num">{x.tasa_fallas_pct}%</td><td className="datil-col-num">{x.notificados}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------- auditoría

const POR_PAGINA = 25;
const FILTROS_VACIOS = { source: "changes", from: "", to: "", action: "", user: "", client: "", result: "" };

function Auditoria() {
  const [filtros, setFiltros] = useState(FILTROS_VACIOS);
  const [aplicados, setAplicados] = useState(FILTROS_VACIOS);
  const [pagina, setPagina] = useState(0);
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState("");
  const [exportado, setExportado] = useState(null);

  const parametros = (f) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ""));

  useEffect(() => {
    apiClient
      .get("/api/audit/events", { params: { ...parametros(aplicados), limit: POR_PAGINA, offset: pagina * POR_PAGINA } })
      .then(({ data }) => {
        setError("");
        setDatos(data);
      })
      .catch((err) => setError(apiError(err, "No se pudo consultar la bitácora.")));
  }, [aplicados, pagina]);

  const buscar = (e) => {
    e.preventDefault();
    setPagina(0);
    setAplicados(filtros);
  };

  // La exportación se baja con el token de la sesión; el servidor devuelve la huella SHA-256 del contenido para verificarlo después.
  const exportar = (formato) => {
    setError("");
    apiClient
      .get("/api/audit/export", { params: { ...parametros(aplicados), format: formato }, responseType: "blob" })
      .then(({ data, headers }) => {
        const nombre = /filename="([^"]+)"/.exec(headers["content-disposition"] ?? "")?.[1] ?? `auditoria.${formato}`;
        const enlace = document.createElement("a");
        enlace.href = URL.createObjectURL(data);
        enlace.download = nombre;
        enlace.click();
        URL.revokeObjectURL(enlace.href);
        setExportado({ nombre, huella: headers["x-content-sha256"], filas: headers["x-row-count"] });
      })
      .catch(async (err) => {
        // Con responseType blob el mensaje del servidor llega como Blob: se lee para mostrarlo.
        let texto = apiError(err, "No se pudo exportar.");
        try {
          const cuerpo = JSON.parse(await err.response.data.text());
          if (cuerpo.error) texto = cuerpo.error;
        } catch { /* se queda con el mensaje general */ }
        setError(texto);
      });
  };

  const campo = (id, texto, tipo = "text") => <label>{texto}<input type={tipo} value={filtros[id]} onChange={(e) => setFiltros({ ...filtros, [id]: e.target.value })} /></label>;
  const total = datos?.total ?? 0;
  const paginas = Math.max(1, Math.ceil(total / POR_PAGINA));

  return (
    <section className="datil-card">
      <h2>Bitácora de auditoría</h2>
      <p className="datil-period-tag">Cada cambio y cada acceso queda registrado y no se puede modificar ni borrar. La exportación trae una huella SHA-256 para comprobar que el archivo no cambió.</p>
      <form onSubmit={buscar}>
        <div className="datil-form-row">
          <label>
            Qué ver
            <select value={filtros.source} onChange={(e) => setFiltros({ ...filtros, source: e.target.value })}>
              <option value="changes">Cambios y acciones</option><option value="access">Accesos (inicios de sesión)</option>
            </select>
          </label>
          {campo("from", "Desde", "date")}{campo("to", "Hasta", "date")}{campo("action", "Acción")}{campo("user", "Usuario")}{campo("client", "Cliente")}
          <label>
            Resultado
            <select value={filtros.result} onChange={(e) => setFiltros({ ...filtros, result: e.target.value })}>
              <option value="">Todos</option><option value="exito">Éxito</option><option value="error">Error</option>
            </select>
          </label>
        </div>
        <div className="datil-actions">
          <button className="datil-btn datil-btn-primary">Buscar</button>
          <button type="button" className="datil-btn datil-btn-secondary" onClick={() => exportar("csv")}>Exportar CSV</button>
          <button type="button" className="datil-btn datil-btn-secondary" onClick={() => exportar("json")}>Exportar JSON</button>
        </div>
      </form>
      {error && <p className="datil-error" role="alert">{error}</p>}
      {exportado && (
        <p className="datil-success" role="status">
          Se descargó {exportado.nombre} con {exportado.filas} filas. Huella SHA-256: <span className="datil-hash">{exportado.huella}</span>
        </p>
      )}
      {datos && (
        <>
          <p className="datil-period-tag">{total} registros. Página {pagina + 1} de {paginas}.</p>
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Fecha</th><th>Usuario</th><th>Cliente</th><th>Acción</th><th>Objeto</th><th>Resultado</th><th>Motivo / detalle</th><th>IP</th></tr></thead>
              <tbody>
                {datos.events.length === 0 && <tr><td colSpan={8}>No hay registros con esos filtros.</td></tr>}
                {datos.events.map((v) => (
                  <tr key={`${v.id}-${v.accion}`}>
                    <td>{formatDateTime(v.fecha_hora)}</td><td>{v.usuario ?? "—"}</td><td>{v.cliente ?? "—"}</td><td>{v.accion}</td>
                    <td>{v.objeto_tipo}{v.objeto_id ? ` ${v.objeto_id}` : ""}</td><td>{v.resultado}</td>
                    <td>{v.motivo ?? (v.despues ? JSON.stringify(v.despues) : "—")}</td><td>{v.ip ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="datil-actions">
            <button className="datil-btn datil-btn-secondary" disabled={pagina === 0} onClick={() => setPagina(pagina - 1)}>Anterior</button>
            <button className="datil-btn datil-btn-secondary" disabled={pagina + 1 >= paginas} onClick={() => setPagina(pagina + 1)}>Siguiente</button>
          </div>
        </>
      )}
    </section>
  );
}

export default function Operaciones({ section }) {
  switch (section?.id) {
    case "conciliacion": return <Conciliacion />;
    case "catalogos": return <Catalogos />;
    case "auditoria": return <Auditoria />;
    case "integraciones": return <Integraciones />;
    default: return <Cargas />;
  }
}

