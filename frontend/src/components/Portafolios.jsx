import { useId } from "react";
import { formatCurrency } from "../utils/format";

// Elegir portafolio y ver cuánto hay en cada uno (la lista y los ayudantes están en utils/portafolios).

const textoDe = (p, conEfectivo) => {
  if (conEfectivo) return `${p.name} · ${formatCurrency(p.cash)}`;
  return p.status === "activa" ? p.name : `${p.name} (cerrado)`;
};

/** Botones para elegir portafolio (y el total si `conTotal`). Con un solo portafolio no hay nada que elegir: no se muestra. */
export function PortafolioSelector({ portafolios, value, onChange, conTotal = true, conEfectivo = false }) {
  const id = useId();
  if (!portafolios || portafolios.length < 2) return null;
  const opciones = [
    ...(conTotal ? [{ id: null, texto: "Total" }] : []),
    ...portafolios.map((p) => ({ id: p.id, texto: textoDe(p, conEfectivo) })),
  ];
  return (
    <div className="datil-lapse-bar" role="group" aria-labelledby={id}>
      <span className="datil-label" id={id}>
        Portafolio
      </span>
      {opciones.map((o) => (
        <button
          key={o.id ?? "total"}
          type="button"
          className={o.id === value ? "datil-chip active" : "datil-chip"}
          aria-pressed={o.id === value}
          onClick={() => onChange(o.id)}
        >
          {o.texto}
        </button>
      ))}
    </div>
  );
}

/** Cuánto hay en cada portafolio, con las mismas cifras que el total. `onVer` abre uno. */
export function ResumenPortafolios({ cuentas, onVer }) {
  return (
    <>
      <h3 className="datil-subheading">Por portafolio</h3>
      <div className="datil-table-wrap" tabIndex={0}>
        <table className="datil-table">
          <thead>
            <tr>
              <th>Portafolio</th>
              <th>Objetivo</th>
              <th className="datil-col-num">Invertido</th>
              <th className="datil-col-num">Sin invertir</th>
              <th className="datil-col-num">Total</th>
              <th className="datil-col-num">Peso</th>
            </tr>
          </thead>
          <tbody>
            {cuentas.map((k) => (
              <tr key={k.id}>
                <td>
                  {onVer ? (
                    <button type="button" className="datil-link" onClick={() => onVer(k.id)}>
                      {k.name}
                    </button>
                  ) : (
                    k.name
                  )}
                  {k.incomplete && (
                    <span className="datil-period-tag" title="Alguna acción no se pudo valuar; el total no la incluye">
                      {" "}
                      · incompleto
                    </span>
                  )}
                </td>
                <td>{k.objective ?? "—"}</td>
                <td className="datil-col-num">{formatCurrency(k.invested_total)}</td>
                <td className="datil-col-num">{formatCurrency(k.cash)}</td>
                <td className="datil-col-num">{formatCurrency(k.portfolio_total)}</td>
                <td className="datil-col-num">{k.weight_percent != null ? `${k.weight_percent}%` : "N/D"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
