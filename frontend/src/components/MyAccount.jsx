import { useCallback, useEffect, useState } from "react";
import apiClient from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { apiError } from "../utils/errors";
import PasswordDialog from "./PasswordDialog";
import RecoveryEmail from "./RecoveryEmail";

const fecha = (iso) => new Date(iso).toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" });

function haceCuanto(iso) {
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (min < 1) return "justo ahora";
  return min === 1 ? "hace 1 min" : `hace ${min} min`;
}

// "Mi cuenta": cambiar la contraseña y ver/cerrar las sesiones abiertas en otros dispositivos.
export default function MyAccount({ onClose }) {
  const { user, logout } = useAuth();
  const [sessions, setSessions] = useState(null);
  const [timeout, setTimeoutSeconds] = useState(null);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [changing, setChanging] = useState(false);

  const load = useCallback(
    () =>
      apiClient
        .get("/api/seguridad/sesiones")
        .then(({ data }) => {
          setSessions(data.sessions);
          setTimeoutSeconds(data.timeout_seconds);
        })
        .catch((err) => setMessage({ ok: false, text: apiError(err, "No se pudieron cargar tus sesiones.") })),
    []
  );

  useEffect(() => {
    load();
  }, [load]);

  const run = async (request, okText) => {
    setBusy(true);
    setMessage(null);
    try {
      const { data } = await request();
      setMessage({ ok: true, text: typeof okText === "function" ? okText(data) : okText });
      if (data?.current) return logout(); // cerró la sesión desde la que está conectado
      await load();
    } catch (err) {
      setMessage({ ok: false, text: apiError(err, "No se pudo completar la acción.") });
    } finally {
      setBusy(false);
    }
  };

  const others = (sessions ?? []).filter((s) => !s.current);

  return (
    <>
      <div className="datil-modal-overlay">
        <div
          className="datil-modal datil-modal-wide"
          role="dialog"
          aria-modal="true"
          aria-labelledby="mc-titulo"
          onKeyDown={(e) => e.key === "Escape" && !changing && onClose()}
        >
          <h3 id="mc-titulo">Mi cuenta</h3>
          <p className="datil-muted">
            {user?.name} · <span className="datil-period-tag">{user?.username}</span>
          </p>

          <h4 className="datil-subheading">Contraseña</h4>
          <p className="datil-muted">Al cambiarla se cierran tus sesiones en los demás dispositivos.</p>
          <div className="datil-actions">
            <button className="datil-btn datil-btn-secondary" onClick={() => setChanging(true)} autoFocus>
              Cambiar contraseña
            </button>
          </div>

          <RecoveryEmail />

          <h4 className="datil-subheading">Sesiones abiertas</h4>
          <p className="datil-muted">
            Cada sesión se cierra sola tras {timeout ? Math.round(timeout / 60) : "—"} min sin actividad. Si no reconoces una, ciérrala y cambia tu contraseña.
          </p>
          {sessions === null ? (
            <p className="datil-muted">Cargando...</p>
          ) : (
            <ul className="datil-sessions">
              {sessions.map((s) => (
                <li key={s.id}>
                  <div>
                    <strong>{s.device}</strong>
                    {s.current && <span className="datil-badge datil-badge-inline">Esta sesión</span>}
                    <span className="datil-period-tag">
                      IP {s.ip} · inició {fecha(s.started)} · activa {haceCuanto(s.last_activity)}
                    </span>
                  </div>
                  {!s.current && (
                    <button
                      className="datil-btn datil-btn-secondary"
                      disabled={busy}
                      onClick={() => run(() => apiClient.delete(`/api/seguridad/sesiones/${s.id}`), "Sesión cerrada.")}
                    >
                      Cerrar
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {others.length > 0 && (
            <div className="datil-actions">
              <button
                className="datil-btn datil-btn-secondary"
                disabled={busy}
                onClick={() => run(() => apiClient.post("/api/seguridad/sesiones/cerrar-otras"), (d) => d.message)}
              >
                Cerrar todas las demás ({others.length})
              </button>
            </div>
          )}

          {message && (
            <p className={message.ok ? "datil-success" : "datil-error"} role={message.ok ? "status" : "alert"}>
              {message.text}
            </p>
          )}
          <div className="datil-actions">
            <button className="datil-btn datil-btn-primary" onClick={onClose}>
              Listo
            </button>
          </div>
        </div>
      </div>

      {changing && (
        <PasswordDialog
          title="Cambiar contraseña"
          username={user?.username}
          name={user?.name}
          askCurrent
          onClose={() => setChanging(false)}
          onSubmit={async ({ current, password }) => {
            const { data } = await apiClient.post("/api/seguridad/contrasena", { current, new: password });
            setMessage({
              ok: true,
              text: data.closed_sessions ? `Contraseña actualizada. Se cerraron ${data.closed_sessions} sesión(es) en otros dispositivos.` : "Contraseña actualizada.",
            });
            load();
          }}
        />
      )}
    </>
  );
}
