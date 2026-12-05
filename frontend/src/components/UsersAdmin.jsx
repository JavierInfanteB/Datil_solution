import { useCallback, useEffect, useState } from "react";
import apiClient from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { apiError } from "../utils/risk";
import { evaluar } from "../utils/passwordPolicy";
import PasswordDialog from "./PasswordDialog";
import PasswordField from "./PasswordField";
import PasswordStrength from "./PasswordStrength";

const ROLE_LABEL = { usuario: "Usuario", consultor: "Consultor", admin: "Administrador" };
const EMPTY_FORM = { username: "", name: "", password: "", role: "usuario", puesto: "" };

// Alta de usuarios y asignación de rol, puesto y consultor. Los usuarios se asignan a un consultor;
// de momento un consultor solo atiende usuarios, no a otros consultores.
export default function UsersAdmin({ users, puestos, roles, reload }) {
  const { user: me } = useAuth();
  const [form, setForm] = useState(EMPTY_FORM);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [resetting, setResetting] = useState(null); // usuario al que se le cambia la contraseña
  const [sessionCounts, setSessionCounts] = useState({}); // usuario -> sesiones abiertas

  const loadSessions = useCallback(
    () =>
      apiClient
        .get("/api/seguridad/admin/cuentas")
        .then(({ data }) => setSessionCounts(Object.fromEntries(data.accounts.map((a) => [a.username, a.sessions]))))
        .catch(() => {}), // el conteo es informativo: si falla, la tabla sigue funcionando
    []
  );

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  const consultants = users.filter((u) => u.role === "consultor");

  const run = (request, okText) => {
    setBusy(true);
    setMessage(null);
    return request()
      .then(() => {
        setMessage({ ok: true, text: okText });
        return Promise.all([reload(), loadSessions()]);
      })
      .catch((err) => setMessage({ ok: false, text: apiError(err, "No se pudo guardar el cambio.") }))
      .finally(() => setBusy(false));
  };

  const closeSessions = (u) => {
    if (window.confirm(`Cerrar todas las sesiones abiertas de ${u.username}? Tendrá que iniciar sesión de nuevo.`))
      run(() => apiClient.post(`/api/seguridad/admin/cuentas/${u.username}/cerrar-sesiones`), `Sesiones de ${u.username} cerradas.`);
  };

  // Cambia la contraseña de un usuario desde una ventana con el medidor de la política (ver PasswordDialog).
  const resetPassword = async ({ password }) => {
    await apiClient.patch(`/api/users/${resetting.username}`, { password });
    setMessage({ ok: true, text: `Contraseña de ${resetting.username} cambiada; sus sesiones abiertas se cerraron.` });
    loadSessions();
  };

  const remove = (u) => {
    if (window.confirm(`Dar de baja a ${u.username}? Solo se puede si está en cero. Puedes reactivarlo después.`))
      run(() => apiClient.delete(`/api/users/${u.username}`), `${u.username} dado de baja.`);
  };

  const update = (username, change, okText = "Cambio guardado.") =>
    run(() => apiClient.patch(`/api/users/${username}`, change), okText);

  const changeRole = (u, role) => {
    const orphans = u.role === "consultor" ? users.filter((x) => x.consultant === u.username).length : 0;
    const orphansText = orphans ? ` Sus ${orphans} cliente(s) quedan sin consultor: asígnales otro en la columna Consultor.` : "";
    if (window.confirm(`Cambiar a ${u.username} a ${ROLE_LABEL[role]}? Pierde su puesto y sus permisos, y se cierran sus asignaciones con consultores. Un cliente solo cambia de rol si está en cero.`))
      update(u.username, { role }, `Rol de ${u.username} cambiado. Asígnale el puesto de su nuevo rol.${orphansText}`);
  };

  const create = (e) => {
    e.preventDefault();
    run(() => apiClient.post("/api/users", { ...form, puesto: form.puesto || null }), `Usuario ${form.username} creado.`).then(
      () => setForm(EMPTY_FORM)
    );
  };

  const field = (name) => ({ value: form[name], onChange: (e) => setForm({ ...form, [name]: e.target.value }) });
  const passwordValid = evaluar(form.password, form.username, form.name).valida;

  return (
    <>
      <form onSubmit={create}>
        <h3 className="datil-subheading">Nuevo usuario</h3>
        <div className="datil-form-row">
          <label>
            Usuario
            <input {...field("username")} required minLength={3} maxLength={32} autoComplete="off" />
          </label>
          <label>
            Nombre
            <input {...field("name")} required autoComplete="off" />
          </label>
          <PasswordField label="Contraseña" value={form.password} onChange={(password) => setForm({ ...form, password })} />
          <label>
            Rol
            <select {...field("role")}>
              {roles.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Puesto
            <select {...field("puesto")}>
              <option value="">Sin puesto</option>
              {puestos.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </label>
        </div>
        <PasswordStrength password={form.password} username={form.username} name={form.name} />
        <div className="datil-actions">
          <button className="datil-btn datil-btn-primary" disabled={busy || !passwordValid}>
            Crear usuario
          </button>
        </div>
      </form>

      {message && <p className={message.ok ? "datil-success" : "datil-error"}>{message.text}</p>}

      <h3 className="datil-subheading">Usuarios</h3>
      <div className="datil-table-wrap" tabIndex={0}>
        <table className="datil-table">
          <thead>
            <tr>
              <th>Usuario</th>
              <th>Rol</th>
              <th>Puesto</th>
              <th>Consultor asignado</th>
              <th>Cuenta</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.username}>
                <td>
                  <strong>{u.name}</strong>
                  <span className="datil-period-tag"> {u.username}</span>
                </td>
                <td>
                  <select
                    aria-label={`Rol de ${u.username}`}
                    value={u.role}
                    disabled={busy || u.username === me.username}
                    onChange={(e) => changeRole(u, e.target.value)}
                  >
                    {roles.map((r) => (
                      <option key={r} value={r}>
                        {ROLE_LABEL[r]}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  <select
                    aria-label={`Puesto de ${u.username}`}
                    value={u.puesto ?? ""}
                    disabled={busy}
                    onChange={(e) => update(u.username, { puesto: e.target.value })}
                  >
                    <option value="">Sin puesto</option>
                    {puestos.map((p) => (
                      <option key={p}>{p}</option>
                    ))}
                  </select>
                </td>
                <td>
                  {u.role === "usuario" ? (
                    <select
                      aria-label={`Consultor de ${u.username}`}
                      value={u.consultant ?? ""}
                      disabled={busy}
                      onChange={(e) => update(u.username, { consultant: e.target.value })}
                    >
                      <option value="">Sin consultor</option>
                      {consultants.map((c) => (
                        <option key={c.username} value={c.username}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <span className="datil-period-tag">
                      {u.role === "consultor" ? `${users.filter((x) => x.consultant === u.username).length} cliente(s)` : "N/A"}
                    </span>
                  )}
                </td>
                <td>
                  <button className="datil-btn datil-btn-secondary" disabled={busy} onClick={() => setResetting(u)}>
                    Cambiar contraseña
                  </button>{" "}
                  <button
                    className="datil-btn datil-btn-secondary"
                    disabled={busy || (sessionCounts[u.username] ?? 0) <= (u.username === me.username ? 1 : 0)}
                    onClick={() => closeSessions(u)}
                    title="Cierra las sesiones abiertas en todos sus dispositivos"
                  >
                    Cerrar sesiones ({sessionCounts[u.username] ?? 0})
                  </button>{" "}
                  <button
                    className="datil-btn datil-btn-secondary"
                    disabled={busy || u.username === me.username}
                    onClick={() => update(u.username, { disabled: !u.disabled })}
                  >
                    {u.disabled ? "Reactivar" : "Suspender"}
                  </button>{" "}
                  {!u.disabled && (
                    <button className="datil-btn datil-btn-secondary" disabled={busy || u.username === me.username} onClick={() => remove(u)}>
                      Dar de baja
                    </button>
                  )}
                  {u.deleted && <span className="datil-period-tag"> dado de baja</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {resetting && (
        <PasswordDialog
          title={`Nueva contraseña para ${resetting.username}`}
          username={resetting.username}
          name={resetting.name}
          onSubmit={resetPassword}
          onClose={() => setResetting(null)}
        />
      )}
    </>
  );
}
