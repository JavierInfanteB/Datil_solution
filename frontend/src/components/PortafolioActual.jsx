import { useState } from "react";
import apiClient from "../api/client";
import { apiError } from "../utils/errors";

// El portafolio que se está viendo en Cartera: su objetivo, y editarlo o cerrarlo ahí mismo.
// `vacio`: sin efectivo ni posiciones (solo así se puede cerrar). `onCambio(cerrado)` avisa para recargar.
export default function PortafolioActual({ cuenta, client, vacio, onCambio }) {
  const [paso, setPaso] = useState(null); // null | "editar" | "cerrar"
  const [nombre, setNombre] = useState(cuenta.name);
  const [objetivo, setObjetivo] = useState(cuenta.objective ?? "");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState("");
  const params = client ? { client } : undefined;

  const abrir = (siguiente) => {
    setError("");
    setNombre(cuenta.name);
    setObjetivo(cuenta.objective ?? "");
    setPaso(siguiente);
  };

  const enviar = (peticion, cerrado, respaldo) => {
    setOcupado(true);
    setError("");
    peticion()
      .then(() => {
        setPaso(null);
        onCambio(cerrado);
      })
      .catch((err) => setError(apiError(err, respaldo)))
      .finally(() => setOcupado(false));
  };

  const guardar = (e) => {
    e.preventDefault();
    enviar(
      () => apiClient.patch(`/api/portfolios/${cuenta.id}`, { name: nombre, objective: objetivo }, { params }),
      false,
      "No se pudieron guardar los cambios del portafolio.",
    );
  };

  const cerrar = () =>
    enviar(() => apiClient.post(`/api/portfolios/${cuenta.id}/close`, null, { params }), true, "No se pudo cerrar el portafolio.");

  if (paso === "editar") {
    return (
      <form className="datil-portafolio-actual" onSubmit={guardar}>
        <div className="datil-form-row">
          <label className="datil-field-wide">
            Nombre
            <input required maxLength={60} value={nombre} onChange={(e) => setNombre(e.target.value)} />
          </label>
          <label className="datil-field-wide">
            <span>
              Objetivo <span className="datil-period-tag">opcional</span>
            </span>
            <input maxLength={200} value={objetivo} onChange={(e) => setObjetivo(e.target.value)} />
          </label>
        </div>
        <div className="datil-actions">
          <button className="datil-btn datil-btn-primary" disabled={ocupado}>
            {ocupado ? "Guardando..." : "Guardar cambios"}
          </button>
          <button type="button" className="datil-btn datil-btn-secondary" onClick={() => setPaso(null)}>
            Cancelar
          </button>
        </div>
        {error && <p className="datil-error" role="alert">{error}</p>}
      </form>
    );
  }

  return (
    <div className="datil-portafolio-actual">
      <p className={cuenta.objective ? undefined : "datil-period-tag"}>
        {cuenta.objective ? `Objetivo: ${cuenta.objective}` : "Sin objetivo escrito."}
      </p>
      <div className="datil-actions">
        <button type="button" className="datil-btn datil-btn-secondary" onClick={() => abrir("editar")}>
          Editar nombre y objetivo
        </button>
        {!cuenta.principal && (
          <button type="button" className="datil-btn datil-btn-secondary" onClick={() => abrir("cerrar")}>
            Cerrar portafolio
          </button>
        )}
      </div>
      {paso === "cerrar" && (
        <div className="datil-notice" role="alert">
          {vacio ? (
            <>
              <p>{`¿Cerrar «${cuenta.name}»? Ya no se podrá operar en él ni volver a abrirlo; su historial se conserva.`}</p>
              <div className="datil-actions">
                <button type="button" className="datil-btn datil-btn-primary" disabled={ocupado} onClick={cerrar}>
                  {ocupado ? "Cerrando..." : "Sí, cerrar portafolio"}
                </button>
                <button type="button" className="datil-btn datil-btn-secondary" onClick={() => setPaso(null)}>
                  Cancelar
                </button>
              </div>
            </>
          ) : (
            <>
              <p>{`«${cuenta.name}» todavía tiene efectivo o posiciones. Traspasa su efectivo a otro portafolio y vende sus posiciones; después podrás cerrarlo.`}</p>
              <div className="datil-actions">
                <button type="button" className="datil-btn datil-btn-secondary" onClick={() => setPaso(null)}>
                  Entendido
                </button>
              </div>
            </>
          )}
        </div>
      )}
      {error && <p className="datil-error" role="alert">{error}</p>}
    </div>
  );
}
