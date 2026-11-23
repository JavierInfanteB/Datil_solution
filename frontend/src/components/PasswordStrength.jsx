import { useMemo } from "react";
import { evaluar } from "../utils/passwordPolicy";

// Barra de fuerza y lista de requisitos de la política de contraseñas; cada requisito se marca al cumplirse.
export default function PasswordStrength({ password, username = "", name = "" }) {
  const resultado = useMemo(() => evaluar(password, username, name), [password, username, name]);
  const { nivel, etiqueta, requisitos } = resultado;

  return (
    <div className="datil-pw-strength">
      <div className="datil-pw-meter-row">
        <div
          className={`datil-pw-meter nivel-${nivel}`}
          role="meter"
          aria-label="Seguridad de la contraseña"
          aria-valuemin={0}
          aria-valuemax={4}
          aria-valuenow={nivel}
          aria-valuetext={password ? etiqueta : "Sin contraseña"}
        >
          {[1, 2, 3, 4].map((n) => (
            <span key={n} className={password && nivel >= n ? "on" : ""} />
          ))}
        </div>
        <span className="datil-pw-label">{password ? etiqueta : "Escribe una contraseña"}</span>
      </div>
      <ul className="datil-pw-reqs">
        {requisitos.map((r) => (
          <li key={r.id} className={r.cumple ? "ok" : ""}>
            <span aria-hidden="true">{r.cumple ? "✓" : "○"}</span> {r.texto}
            <span className="datil-sr-only">{r.cumple ? " (cumple)" : " (falta)"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
