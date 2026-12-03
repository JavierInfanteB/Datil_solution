import { useState, type FormEvent } from "react";
import { LogIn } from "lucide-react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import RoleBadge from "../components/RoleBadge";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";
import { apiRequest, errorMessage } from "../lib/api";
import { DEMO_ACCOUNTS, ROLE_META, canAccess, homeFor } from "../lib/roles";
import { useAuthStore, type UserRole } from "../store/auth";

interface LoginResponse {
  access_token: string;
  user: { id: string; email: string; full_name: string; role: UserRole };
}

export default function LoginPage() {
  const user = useAuthStore((s) => s.user);
  const setSession = useAuthStore((s) => s.setSession);
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("asesor.demo@datil.example");
  const [password, setPassword] = useState("123");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={homeFor(user.role)} replace />;

  async function signIn(nextEmail: string, nextPassword: string) {
    setBusy(true);
    setError(null);
    try {
      const result = await apiRequest<LoginResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: nextEmail.trim(), password: nextPassword }),
      });
      setSession(
        {
          id: result.user.id,
          email: result.user.email,
          fullName: result.user.full_name,
          role: result.user.role,
        },
        result.access_token,
      );
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from && canAccess(result.user.role, from) ? from : homeFor(result.user.role), { replace: true });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void signIn(email, password || "123");
  }

  /** Quick switch: fills the demo e-mail and signs in right away. */
  function pickDemo(demoEmail: string) {
    setEmail(demoEmail);
    const pwd = password || "123";
    setPassword(pwd);
    void signIn(demoEmail, pwd);
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
      <div className="w-full max-w-3xl rounded-xl border border-slate-200 bg-white p-6 shadow-sm md:p-8">
        {new URLSearchParams(location.search).get("reason") === "inactivity" && (
          <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
            🔒 Tu sesión ha expirado automáticamente tras 5 minutos de inactividad por motivos de seguridad bancaria.
          </div>
        )}
        <h1 className="text-xl font-semibold text-slate-900">Plataforma de Cartera de Inversión</h1>
        <p className="mt-1 text-sm text-slate-600">Dátil Solutions · Inicie sesión para acceder a su espacio de trabajo.</p>

        <div className="mt-6 grid gap-8 md:grid-cols-2">
          <form onSubmit={onSubmit} className="space-y-4" aria-label="Inicio de sesión">
            <Field label="Correo electrónico">
              <input
                type="email"
                autoComplete="username"
                required
                maxLength={255}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field label="Contraseña">
              <input
                type="password"
                autoComplete="current-password"
                required
                maxLength={72}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={inputClass}
              />
            </Field>
            {error ? <ErrorNote message={error} /> : null}
            <Button type="submit" disabled={busy || !email || !password} className="w-full">
              <LogIn className="h-4 w-4" aria-hidden="true" />
              {busy ? "Ingresando…" : "Ingresar"}
            </Button>
          </form>

          <div>
            <h2 className="text-sm font-semibold text-slate-900">Acceso rápido por rol (demo)</h2>
            <p className="mt-1 text-xs text-slate-500">
              Cuentas creadas por el script de seed. Escriba la contraseña de demo una vez y cambie de rol con un clic;
              la contraseña no se almacena.
            </p>
            <ul className="mt-3 space-y-2">
              {DEMO_ACCOUNTS.map(({ role, email: demoEmail }) => (
                <li key={role}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => pickDemo(demoEmail)}
                    className="flex w-full items-center justify-between gap-3 rounded-md border border-slate-200 px-3 py-2 text-left hover:bg-slate-50 disabled:opacity-50"
                  >
                    <span>
                      <span className="block text-sm font-medium text-slate-900">{ROLE_META[role].label}</span>
                      <span className="block text-xs text-slate-500">{ROLE_META[role].description}</span>
                    </span>
                    <RoleBadge role={role} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
