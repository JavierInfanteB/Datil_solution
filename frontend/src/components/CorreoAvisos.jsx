import { useEffect, useState } from "react";
import apiClient from "../api/client";
import { apiError } from "../utils/errors";

// Recibir por correo los mismos avisos de la bandeja. Usa el correo ya comprobado de Mi cuenta (el de recuperación):
// aquí solo se enciende o se apaga. Si el servidor no tiene correo configurado, no se muestra.
export default function CorreoAvisos() {
  const [pref, setPref] = useState(null); // { correo, correo_registrado, correo_enmascarado, correo_disponible }
  const [error, setError] = useState("");

  useEffect(() => {
    apiClient.get("/api/notifications/preferences").then(({ data }) => setPref(data)).catch(() => {});
  }, []);

  if (!pref?.correo_disponible) return null;

  const cambiar = async (e) => {
    setError("");
    try {
      const { data } = await apiClient.put("/api/notifications/preferences", { correo: e.target.checked });
      setPref(data);
    } catch (err) {
      setError(apiError(err, "No se pudo guardar tu preferencia."));
    }
  };

  return (
    <section className="datil-card" aria-labelledby="correo-titulo">
      <h2 id="correo-titulo">Avisos por correo</h2>
      {pref.correo_registrado ? (
        <>
          <p>Las alertas y avisos de tu bandeja te llegan también a {pref.correo_enmascarado}.</p>
          <label>
            <input type="checkbox" checked={pref.correo} onChange={cambiar} />
            Quiero recibir mis avisos por correo (la bandeja siempre los guarda)
          </label>
        </>
      ) : (
        <p>
          Para recibir avisos por correo, registra y comprueba tu correo en <strong>Mi cuenta</strong> (correo de
          recuperación). Mientras tanto los avisos llegan a esta bandeja.
        </p>
      )}
      {error && <p className="datil-error" role="alert">{error}</p>}
    </section>
  );
}
