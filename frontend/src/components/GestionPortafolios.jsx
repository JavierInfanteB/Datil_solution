import { useState } from "react";
import apiClient from "../api/client";
import { apiError } from "../utils/errors";
import { formatCurrency } from "../utils/format";
import { activos } from "../utils/portafolios";

// Abrir un portafolio y pasar efectivo entre los del cliente. `onCambio` avisa para recargar la cartera y la lista.
export default function GestionPortafolios({ client, portafolios, onCambio }) {
  const params = client ? { client } : undefined;
  const abiertos = activos(portafolios);
  const cerrados = (portafolios ?? []).filter((p) => p.status !== "activa");
  const [nuevo, setNuevo] = useState({ nombre: "", objetivo: "" });
  const [traspaso, setTraspaso] = useState({ de: "", a: "", monto: "" });
  const [mensaje, setMensaje] = useState(null); // { donde: "abrir" | "traspaso", ok, texto }
  const [ocupado, setOcupado] = useState(false);

  // Origen y destino elegidos; mientras no se elijan, el primero y el siguiente distinto.
  const de = abiertos.find((p) => String(p.id) === traspaso.de) ?? abiertos[0];
  const destinos = abiertos.filter((p) => p.id !== de?.id);
  const a = destinos.find((p) => String(p.id) === traspaso.a) ?? destinos[0];

  const enviar = async (donde, peticion, exito, respaldo) => {
    setOcupado(true);
    setMensaje(null);
    try {
      const { data } = await peticion();
      setMensaje({ donde, ok: true, texto: exito(data) });
      onCambio();
    } catch (err) {
      setMensaje({ donde, ok: false, texto: apiError(err, respaldo) });
    } finally {
      setOcupado(false);
    }
  };

  const abrir = (e) => {
    e.preventDefault();
    enviar(
      "abrir",
      () => apiClient.post("/api/portfolios", { name: nuevo.nombre, objective: nuevo.objetivo }, { params }),
      (data) => {
        setNuevo({ nombre: "", objetivo: "" });
        return `Portafolio «${data.name}» abierto. Traspásale efectivo para empezar a invertir en él.`;
      },
      "No se pudo abrir el portafolio.",
    );
  };

  const traspasar = (e) => {
    e.preventDefault();
    enviar(
      "traspaso",
      () => apiClient.post("/api/portfolios/transfer", { from_account: de.id, to_account: a.id, amount_mxn: Number(traspaso.monto) }, { params }),
      (data) => {
        setTraspaso({ ...traspaso, monto: "" });
        return `Traspaso hecho: ${formatCurrency(data.amount_mxn)} de «${data.from.name}» a «${data.to.name}».`;
      },
      "No se pudo hacer el traspaso.",
    );
  };

  const aviso = (donde) =>
    mensaje?.donde === donde && (
      <p className={mensaje.ok ? "datil-success" : "datil-error"} role={mensaje.ok ? "status" : "alert"}>
        {mensaje.texto}
      </p>
    );

  return (
    <section className="datil-card">
      <h2>Portafolios</h2>
      <p className="datil-period-tag">
        Separa el dinero por objetivo, por ejemplo el retiro o un viaje. Cada portafolio tiene su propio efectivo y sus propias
        posiciones; la cartera total es la suma de todos.
      </p>

      <h3 className="datil-subheading">Abrir un portafolio</h3>
      <form onSubmit={abrir}>
        <div className="datil-form-row">
          <label className="datil-field-wide">
            Nombre
            <input required maxLength={60} placeholder="Ej. Retiro" value={nuevo.nombre} onChange={(e) => setNuevo({ ...nuevo, nombre: e.target.value })} />
          </label>
          <label className="datil-field-wide">
            <span>
              Objetivo <span className="datil-period-tag">opcional</span>
            </span>
            <input maxLength={200} placeholder="Ej. Ahorro para el retiro" value={nuevo.objetivo} onChange={(e) => setNuevo({ ...nuevo, objetivo: e.target.value })} />
          </label>
        </div>
        <div className="datil-actions">
          <button className="datil-btn datil-btn-primary" disabled={ocupado}>
            Abrir portafolio
          </button>
        </div>
      </form>
      {aviso("abrir")}

      {de && a && (
        <>
          <h3 className="datil-subheading">Traspasar efectivo</h3>
          <form onSubmit={traspasar}>
            <div className="datil-form-row">
              <label>
                De
                <select value={de.id} onChange={(e) => setTraspaso({ ...traspaso, de: e.target.value })}>
                  {abiertos.map((p) => (
                    <option key={p.id} value={p.id}>{`${p.name} · ${formatCurrency(p.cash)}`}</option>
                  ))}
                </select>
              </label>
              <label>
                A
                <select value={a.id} onChange={(e) => setTraspaso({ ...traspaso, a: e.target.value })}>
                  {destinos.map((p) => (
                    <option key={p.id} value={p.id}>{`${p.name} · ${formatCurrency(p.cash)}`}</option>
                  ))}
                </select>
              </label>
              <label>
                Monto (MXN)
                <input
                  type="number"
                  required
                  min="0.01"
                  step="0.01"
                  max={de.cash}
                  value={traspaso.monto}
                  onChange={(e) => setTraspaso({ ...traspaso, monto: e.target.value })}
                />
              </label>
            </div>
            <div className="datil-actions">
              <button className="datil-btn datil-btn-primary" disabled={ocupado || !(de.cash > 0)}>
                Traspasar efectivo
              </button>
            </div>
            {!(de.cash > 0) && <p className="datil-period-tag">{`«${de.name}» no tiene efectivo para traspasar.`}</p>}
          </form>
          {aviso("traspaso")}
        </>
      )}

      {cerrados.length > 0 && <p className="datil-period-tag">{`Portafolios cerrados: ${cerrados.map((p) => p.name).join(", ")}.`}</p>}
    </section>
  );
}
