import { useEffect, useState } from "react";
import apiClient from "../api/client";
import { PortafolioSelector } from "../components/Portafolios";
import { usePortafolios } from "../utils/portafolios";
import { formatCurrency, trendClass } from "../utils/format";
import { apiError } from "../utils/errors";

// Valoración por fecha de corte (RF-04), rendimiento de un periodo (RF-05) y comparación de dos periodos (RF-10).
// `client`: solo cuando el consultor o el admin miran la cartera de un cliente.
// El rendimiento y la comparación se miden del total o de un portafolio (`account`); el corte es del cliente, con su desglose.
const dia = (iso) => (iso ? iso.slice(0, 10) : "—");
const hoy = () => new Date().toISOString().slice(0, 10);
const haceDias = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);
const porcentaje = (fraccion) => (fraccion == null ? "N/D" : `${(fraccion * 100).toFixed(2)}%`);
const TIPOS = { deposito: "Depósitos", retiro: "Retiros", cupon: "Cupones", vencimiento: "Vencimientos", compra: "Compras", venta: "Ventas" };
const CALIDAD = { completa: "Completa", parcial: "Parcial (revisa la nota)" };

function Valoracion({ params }) {
  const [cortes, setCortes] = useState(null);
  const [detalle, setDetalle] = useState(null);
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const [generando, setGenerando] = useState(false);

  const cargar = () =>
    apiClient
      .get("/api/valuation/cuts", { params })
      .then(({ data }) => setCortes(data.cuts))
      .catch((err) => setError(apiError(err, "No se pudieron cargar los cortes.")));
  useEffect(() => {
    cargar();
  }, [params?.client]);

  const generar = () => {
    setError("");
    setAviso("");
    setGenerando(true);
    apiClient
      .post("/api/valuation/cut", null, { params })
      .then(({ data }) => {
        setDetalle(data);
        setAviso(`Corte del ${dia(data.fecha_corte)} guardado.`);
        return cargar();
      })
      .catch((err) => setError(apiError(err, "No se pudo generar el corte.")))
      .finally(() => setGenerando(false));
  };
  const ver = (id) =>
    apiClient
      .get(`/api/valuation/cuts/${id}`, { params })
      .then(({ data }) => setDetalle(data))
      .catch((err) => setError(apiError(err, "No se pudo abrir el corte.")));
  // Un corte de un cliente con varios portafolios dice cuánto había en cada uno.
  const varios = detalle?.portafolios?.length > 1;

  return (
    <>
      <section className="datil-card">
        <h2>Valoración por fecha de corte</h2>
        <p className="datil-period-tag">
          Un corte guarda cuánto valía la cartera ese día, con qué precios y con qué metodología. No se puede modificar después.
        </p>
        <div className="datil-actions">
          <button className="datil-btn datil-btn-primary" disabled={generando} onClick={generar}>
            {generando ? "Generando..." : "Generar corte de hoy"}
          </button>
        </div>
        {aviso && <p className="datil-success" role="status">{aviso}</p>}
        {error && <p className="datil-error" role="alert">{error}</p>}
      </section>

      {detalle && (
        <section className="datil-card">
          <h2>Corte del {dia(detalle.fecha_corte)}</h2>
          <div className="datil-summary-grid">
            <div><span className="datil-label">Patrimonio</span><strong>{formatCurrency(detalle.patrimonio_mxn)}</strong></div>
            <div><span className="datil-label">Invertido</span><strong>{formatCurrency(detalle.invertido_mxn)}</strong></div>
            <div><span className="datil-label">Efectivo</span><strong>{formatCurrency(detalle.efectivo_mxn)}</strong></div>
            <div><span className="datil-label">Metodología</span><strong>{detalle.metodologia.clave} {detalle.metodologia.version}</strong></div>
          </div>
          <p className="datil-period-tag">Calidad de los datos: {CALIDAD[detalle.calidad] ?? detalle.calidad}.{detalle.nota ? ` ${detalle.nota}.` : ""}</p>
          {varios && (
            <>
              <h3 className="datil-subheading">Por portafolio</h3>
              <div className="datil-table-wrap" tabIndex={0}>
                <table className="datil-table">
                  <thead><tr><th>Portafolio</th><th className="datil-col-num">Patrimonio</th><th className="datil-col-num">Invertido</th><th className="datil-col-num">Efectivo</th></tr></thead>
                  <tbody>
                    {detalle.portafolios.map((k) => (
                      <tr key={k.cuenta_id}>
                        <td>{k.nombre}</td>
                        <td className="datil-col-num">{formatCurrency(k.patrimonio_mxn)}</td>
                        <td className="datil-col-num">{formatCurrency(k.invertido_mxn)}</td>
                        <td className="datil-col-num">{formatCurrency(k.efectivo_mxn)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <h3 className="datil-subheading">Posiciones</h3>
            </>
          )}
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead>
                <tr><th>Instrumento</th>{varios && <th>Portafolio</th>}<th>Tipo</th><th className="datil-col-num">Cantidad</th><th className="datil-col-num">Precio</th><th>Moneda</th><th className="datil-col-num">Tipo de cambio</th><th className="datil-col-num">Valor (MXN)</th><th>Fuente</th></tr>
              </thead>
              <tbody>
                {detalle.posiciones.length === 0 && <tr><td colSpan={varios ? 9 : 8}>La cartera no tenía posiciones ese día.</td></tr>}
                {detalle.posiciones.map((p, i) => (
                  <tr key={`${p.simbolo}-${i}`}>
                    <td>{p.simbolo}</td>{varios && <td>{p.portafolio}</td>}<td>{p.tipo}</td>
                    <td className="datil-col-num">{p.cantidad}</td><td className="datil-col-num">{p.precio}</td>
                    <td>{p.moneda}</td><td className="datil-col-num">{p.tipo_cambio}</td>
                    <td className="datil-col-num">{formatCurrency(p.valor_mxn)}</td><td>{p.fuente_precio}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="datil-card">
        <h2>Cortes guardados</h2>
        {cortes === null ? <p role="status">Cargando...</p> : cortes.length === 0 ? <p>Todavía no hay cortes.</p> : (
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Fecha de corte</th><th className="datil-col-num">Patrimonio</th><th>Calidad</th><th>Metodología</th><th></th></tr></thead>
              <tbody>
                {cortes.map((k) => (
                  <tr key={k.id}>
                    <td>{dia(k.fecha_corte)}</td>
                    <td className="datil-col-num">{formatCurrency(k.patrimonio_mxn)}</td>
                    <td>{k.calidad}</td>
                    <td>{k.metodologia.version}</td>
                    <td><button className="datil-btn datil-btn-secondary" onClick={() => ver(k.id)}>Ver</button></td>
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

function Periodo({ params, selector }) {
  const [desde, setDesde] = useState(haceDias(30));
  const [hasta, setHasta] = useState(hoy());
  const [calculo, setCalculo] = useState(null); // { cuenta, datos }: el resultado y de qué portafolio es
  const [error, setError] = useState("");
  const r = calculo && calculo.cuenta === params.account ? calculo.datos : null;

  const calcular = (e) => {
    e.preventDefault();
    setError("");
    apiClient
      .get("/api/valuation/performance", { params: { ...params, from: desde, to: hasta } })
      .then(({ data }) => setCalculo({ cuenta: params.account, datos: data }))
      .catch((err) => {
        setCalculo(null);
        setError(apiError(err, "No se pudo calcular el rendimiento."));
      });
  };

  return (
    <section className="datil-card">
      <h2>Rendimiento de un periodo</h2>
      <p className="datil-period-tag">
        La ganancia no cuenta como ganancia el dinero que depositas o retiras. El rendimiento ponderado por tiempo (TWR) mide cómo se portaron las inversiones; el ponderado por dinero (MWR) toma en cuenta cuándo pusiste y sacaste dinero.
      </p>
      {selector}
      <form onSubmit={calcular}>
        <div className="datil-form-row">
          <label>Desde<input type="date" required value={desde} max={hasta} onChange={(e) => setDesde(e.target.value)} /></label>
          <label>Hasta<input type="date" required value={hasta} min={desde} onChange={(e) => setHasta(e.target.value)} /></label>
        </div>
        <div className="datil-actions"><button className="datil-btn datil-btn-primary">Calcular</button></div>
      </form>
      {error && <p className="datil-error" role="alert">{error}</p>}
      {r && (
        <>
          <div className="datil-summary-grid">
            <div><span className="datil-label">Valor inicial</span><strong>{formatCurrency(r.valor_inicial)}</strong></div>
            <div><span className="datil-label">Valor final</span><strong>{formatCurrency(r.valor_final)}</strong></div>
            <div><span className="datil-label">Aportaciones</span><strong>{formatCurrency(r.aportaciones)}</strong></div>
            <div><span className="datil-label">Retiros</span><strong>{formatCurrency(r.retiros)}</strong></div>
            <div><span className="datil-label">Ganancia</span><strong className={trendClass(r.ganancia)}>{formatCurrency(r.ganancia)}</strong></div>
            <div><span className="datil-label">TWR del periodo</span><strong className={trendClass(r.twr)}>{porcentaje(r.twr)}</strong></div>
            <div><span className="datil-label">TWR anualizado</span><strong className={trendClass(r.twr_anualizado)}>{porcentaje(r.twr_anualizado)}</strong></div>
            <div><span className="datil-label">MWR anualizado</span><strong className={trendClass(r.mwr)}>{porcentaje(r.mwr)}</strong></div>
          </div>
          <p className="datil-period-tag">
            {r.dias} días ({dia(r.desde)} a {dia(r.hasta)}). {r.metodologia ? `Metodología ${r.metodologia.clave} ${r.metodologia.version}.` : ""}
            {r.twr == null && " No hay suficientes datos de patrimonio para calcular el TWR en este periodo."}
          </p>
        </>
      )}
    </section>
  );
}

const Celda = ({ valor, formato = formatCurrency }) => <td className={`datil-col-num ${trendClass(valor)}`}>{valor == null ? "N/D" : formato(valor)}</td>;

function Comparar({ params, selector }) {
  const [p, setP] = useState({ from_a: haceDias(60), to_a: haceDias(30), from_b: haceDias(30), to_b: hoy() });
  const [comparacion, setComparacion] = useState(null); // { cuenta, datos }: la comparación y de qué portafolio es
  const [error, setError] = useState("");
  const c = comparacion && comparacion.cuenta === params.account ? comparacion.datos : null;
  const campo = (id, texto) => <label>{texto}<input type="date" required value={p[id]} onChange={(e) => setP({ ...p, [id]: e.target.value })} /></label>;

  const comparar = (e) => {
    e.preventDefault();
    setError("");
    apiClient
      .get("/api/valuation/compare", { params: { ...params, ...p } })
      .then(({ data }) => setComparacion({ cuenta: params.account, datos: data }))
      .catch((err) => {
        setComparacion(null);
        setError(apiError(err, "No se pudieron comparar los periodos."));
      });
  };

  const filas = [
    ["Valor final", "valor_final", formatCurrency], ["Ganancia", "ganancia", formatCurrency],
    ["Aportaciones", "aportaciones", formatCurrency], ["Retiros", "retiros", formatCurrency],
    ["TWR del periodo", "twr", porcentaje], ["MWR anualizado", "mwr", porcentaje],
  ];
  const tabla = (titulo, items, monto) => items.length > 0 && (
    <>
      <h3>{titulo}</h3>
      <div className="datil-table-wrap" tabIndex={0}>
        <table className="datil-table">
          <thead><tr><th>Tipo</th><th className="datil-col-num">Núm. A</th><th className="datil-col-num">Monto A</th><th className="datil-col-num">Núm. B</th><th className="datil-col-num">Monto B</th><th className="datil-col-num">Dif. monto</th></tr></thead>
          <tbody>
            {items.map((f) => (
              <tr key={f.tipo}>
                <td>{TIPOS[f.tipo] ?? f.tipo}</td>
                <td className="datil-col-num">{f.a.n}</td><td className="datil-col-num">{formatCurrency(f.a.monto)}</td>
                <td className="datil-col-num">{f.b.n}</td><td className="datil-col-num">{formatCurrency(f.b.monto)}</td>
                <Celda valor={f.dif_monto} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {monto}
    </>
  );

  return (
    <section className="datil-card">
      <h2>Comparar dos periodos</h2>
      {selector}
      <form onSubmit={comparar}>
        <div className="datil-form-row">{campo("from_a", "Periodo A desde")}{campo("to_a", "Periodo A hasta")}</div>
        <div className="datil-form-row">{campo("from_b", "Periodo B desde")}{campo("to_b", "Periodo B hasta")}</div>
        <div className="datil-actions"><button className="datil-btn datil-btn-primary">Comparar</button></div>
      </form>
      {error && <p className="datil-error" role="alert">{error}</p>}
      {c && (
        <>
          <div className="datil-table-wrap" tabIndex={0}>
            <table className="datil-table">
              <thead><tr><th>Concepto</th><th className="datil-col-num">A ({dia(c.a.desde)} a {dia(c.a.hasta)})</th><th className="datil-col-num">B ({dia(c.b.desde)} a {dia(c.b.hasta)})</th><th className="datil-col-num">B menos A</th></tr></thead>
              <tbody>
                {filas.map(([texto, k, fmt]) => (
                  <tr key={k}>
                    <td>{texto}</td>
                    <td className="datil-col-num">{c.a[k] == null ? "N/D" : fmt(c.a[k])}</td>
                    <td className="datil-col-num">{c.b[k] == null ? "N/D" : fmt(c.b[k])}</td>
                    <Celda valor={c.diferencias[k]} formato={fmt} />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {tabla("Movimientos de efectivo", c.movimientos)}
          {tabla("Compras y ventas", c.operaciones)}
          <h3>Cartera al final de cada periodo</h3>
          {!c.cartera.comparable ? (
            <p className="datil-period-tag">No hay un corte de valoración en los dos periodos, así que no se compara la cartera. Genera cortes en «Valoración».</p>
          ) : (
            <>
              <p className="datil-period-tag">Cortes usados: A {dia(c.cartera.fecha_corte_a)}, B {dia(c.cartera.fecha_corte_b)}. Sin cambio: {c.cartera.sin_cambio} posiciones.</p>
              {c.cartera.agregadas.length > 0 && <p>Nuevas en B: {c.cartera.agregadas.map((x) => x.simbolo).join(", ")}</p>}
              {c.cartera.eliminadas.length > 0 && <p>Ya no están en B: {c.cartera.eliminadas.map((x) => x.simbolo).join(", ")}</p>}
              {c.cartera.cambiadas.length > 0 && (
                <div className="datil-table-wrap" tabIndex={0}>
                  <table className="datil-table">
                    <thead><tr><th>Instrumento</th><th className="datil-col-num">Cantidad A</th><th className="datil-col-num">Cantidad B</th><th className="datil-col-num">Valor A</th><th className="datil-col-num">Valor B</th><th className="datil-col-num">Diferencia</th></tr></thead>
                    <tbody>
                      {c.cartera.cambiadas.map((x) => (
                        <tr key={`${x.simbolo}-${x.tipo}`}>
                          <td>{x.simbolo}</td><td className="datil-col-num">{x.cantidad_a}</td><td className="datil-col-num">{x.cantidad_b}</td>
                          <td className="datil-col-num">{formatCurrency(x.valor_a)}</td><td className="datil-col-num">{formatCurrency(x.valor_b)}</td>
                          <Celda valor={x.dif_valor} />
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}

export default function Rendimiento({ section, client }) {
  const [portafolios] = usePortafolios(client);
  const [cuentaId, setCuentaId] = useState(null); // null = el total del cliente
  const params = client ? { client } : undefined;
  const deLaCuenta = { ...params, account: cuentaId ?? undefined };
  const selector = <PortafolioSelector portafolios={portafolios} value={cuentaId} onChange={setCuentaId} />;
  if (section?.id === "periodo") return <Periodo params={deLaCuenta} selector={selector} />;
  if (section?.id === "comparar") return <Comparar params={deLaCuenta} selector={selector} />;
  return <Valoracion params={params} />;
}
