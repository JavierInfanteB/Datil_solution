import { useState } from "react";
import { createPortal } from "react-dom";
import { evaluar } from "../utils/passwordPolicy";
import { apiError } from "../utils/errors";
import PasswordField from "./PasswordField";
import PasswordStrength from "./PasswordStrength";

// Ventana para poner una contraseña nueva con el medidor de la política. `onSubmit({ current, password })` debe
// lanzar si falla (el mensaje se muestra aquí) y resolver si salió bien; entonces se cierra sola.
// `askCurrent`: pide la contraseña actual (cambio propio); el admin que la restablece a otra persona no la necesita.
export default function PasswordDialog({ title, username, name, askCurrent = false, submitLabel = "Guardar contraseña", onSubmit, onClose }) {
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const valida = evaluar(password, username, name).valida;
  const coincide = password === repeat;
  const puede = valida && coincide && (!askCurrent || current) && !busy;

  const submit = async (e) => {
    e.preventDefault();
    if (!puede) return;
    setBusy(true);
    setError("");
    try {
      await onSubmit({ current, password });
      onClose();
    } catch (err) {
      setError(apiError(err, "No se pudo cambiar la contraseña."));
      setBusy(false);
    }
  };

  return createPortal(
    <div className="datil-modal-overlay">
      <form
        className="datil-modal datil-modal-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="pw-titulo"
        onSubmit={submit}
        onKeyDown={(e) => e.key === "Escape" && !busy && onClose()}
      >
        <h3 id="pw-titulo">{title}</h3>
        {askCurrent && <PasswordField label="Contraseña actual" value={current} onChange={setCurrent} autoComplete="current-password" autoFocus />}
        <PasswordField label="Contraseña nueva" value={password} onChange={setPassword} autoFocus={!askCurrent} />
        <PasswordStrength password={password} username={username} name={name} />
        <PasswordField label="Repite la contraseña nueva" value={repeat} onChange={setRepeat} />
        {repeat && !coincide && <p className="datil-error" role="alert">Las contraseñas no coinciden.</p>}
        {error && <p className="datil-error" role="alert">{error}</p>}
        <div className="datil-actions">
          <button className="datil-btn datil-btn-primary" type="submit" disabled={!puede}>
            {busy ? "Guardando..." : submitLabel}
          </button>
          <button className="datil-btn datil-btn-secondary" type="button" onClick={onClose} disabled={busy}>
            Cancelar
          </button>
        </div>
      </form>
    </div>,
    document.body
  );
}
