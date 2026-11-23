import { useCallback, useEffect, useState } from "react";
import apiClient from "../api/client";
import { apiError } from "../utils/errors";
import PasswordField from "./PasswordField";

// Correo de recuperación: es donde llega el código si se pierde la app autenticadora. Se guarda hasta comprobar con un
// código enviado a ese mismo correo que la persona lo controla.
export default function RecoveryEmail() {
  const [status, setStatus] = useState(null); // { email (enmascarado) | null, method }
  const [step, setStep] = useState("idle"); // idle | form | code
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [challenge, setChallenge] = useState("");
  const [sentTo, setSentTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  const load = useCallback(
    () =>
      apiClient
        .get("/api/seguridad/2fa")
        .then(({ data }) => setStatus({ email: data.email, method: data.method }))
        .catch((err) => setMessage({ ok: false, text: apiError(err, "No se pudo leer tu correo de recuperación.") })),
    []
  );

  useEffect(() => {
    load();
  }, [load]);

  const act = async (request, onOk) => {
    setBusy(true);
    setMessage(null);
    try {
      onOk((await request()).data);
    } catch (err) {
      setMessage({ ok: false, text: apiError(err, "No se pudo completar la acción.") });
    } finally {
      setBusy(false);
    }
  };

  const send = (e) => {
    e.preventDefault();
    act(
      () => apiClient.post("/api/seguridad/correo/iniciar", { password, email }),
      (data) => {
        setChallenge(data.challenge);
        setSentTo(data.email);
        setPassword("");
        setCode("");
        setStep("code");
      }
    );
  };

  const confirm = (e) => {
    e.preventDefault();
    act(
      () => apiClient.post("/api/seguridad/correo/confirmar", { challenge, code }),
      (data) => {
        setMessage({ ok: true, text: "Correo de recuperación guardado." });
        setStep("idle");
        setEmail("");
        setStatus((s) => ({ ...s, email: data.email }));
      }
    );
  };

  const cancel = () => {
    setStep("idle");
    setMessage(null);
    setPassword("");
    setCode("");
  };

  return (
    <>
      <h4 className="datil-subheading">Correo de recuperación</h4>
      <p className="datil-muted">
        Si pierdes tu app autenticadora, te enviaremos aquí un código para registrar una nueva. Sin este correo solo un administrador puede reiniciar tu
        verificación.
      </p>

      {status === null ? (
        <p className="datil-muted">Cargando...</p>
      ) : status.method === "correo" ? (
        <p className="datil-muted">Tu correo ({status.email}) es tu segundo paso de verificación.</p>
      ) : (
        <>
          <p>{status.email ? <span className="datil-period-tag">{status.email}</span> : <span className="datil-muted">Aún no registras uno.</span>}</p>

          {step === "idle" && (
            <div className="datil-actions">
              <button className="datil-btn datil-btn-secondary" onClick={() => setStep("form")}>
                {status.email ? "Cambiar correo" : "Registrar correo"}
              </button>
            </div>
          )}

          {step === "form" && (
            <form className="datil-pw-form" onSubmit={send}>
              <label className="datil-pw-field">
                Correo
                <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" autoFocus required maxLength={150} />
              </label>
              <PasswordField label="Tu contraseña actual" value={password} onChange={setPassword} autoComplete="current-password" />
              <div className="datil-actions">
                <button className="datil-btn datil-btn-primary" disabled={busy || !email.trim() || !password}>
                  {busy ? "Enviando..." : "Enviar código"}
                </button>
                <button type="button" className="datil-link" onClick={cancel}>
                  Cancelar
                </button>
              </div>
            </form>
          )}

          {step === "code" && (
            <form className="datil-pw-form" onSubmit={confirm}>
              <p className="datil-muted">Escribe el código de 6 dígitos que enviamos a {sentTo}.</p>
              <label className="datil-pw-field">
                Código
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={8}
                  placeholder="123456"
                  autoFocus
                />
              </label>
              <div className="datil-actions">
                <button className="datil-btn datil-btn-primary" disabled={busy || !code.trim()}>
                  {busy ? "Verificando..." : "Confirmar correo"}
                </button>
                <button type="button" className="datil-link" onClick={cancel}>
                  Cancelar
                </button>
              </div>
            </form>
          )}
        </>
      )}

      {message && (
        <p className={message.ok ? "datil-success" : "datil-error"} role={message.ok ? "status" : "alert"}>
          {message.text}
        </p>
      )}
    </>
  );
}
