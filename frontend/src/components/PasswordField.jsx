import { useState } from "react";
import { MAX_LARGO } from "../utils/passwordPolicy";

// Campo de contraseña con botón para mostrarla u ocultarla. `onChange` recibe el texto.
export default function PasswordField({ label, value, onChange, autoComplete = "new-password", autoFocus = false, required = true }) {
  const [visible, setVisible] = useState(false);
  return (
    <label className="datil-pw-field">
      {label}
      <span className="datil-pw-wrap">
        <input
          type={visible ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          autoComplete={autoComplete}
          autoFocus={autoFocus}
          required={required}
          maxLength={MAX_LARGO}
          spellCheck={false}
        />
        <button type="button" className="datil-pw-toggle" onClick={() => setVisible((v) => !v)} aria-pressed={visible}>
          {visible ? "Ocultar" : "Mostrar"}
        </button>
      </span>
    </label>
  );
}
