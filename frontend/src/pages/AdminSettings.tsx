import { useState, type FormEvent } from "react";
import { Plus } from "lucide-react";
import { Badge, Button, Empty, ErrorNote, Field, inputClass, Loading, PageHeader, Panel, StatusBadge, Table, td } from "../components/ui";
import { apiRequest, errorMessage, toQuery } from "../lib/api";
import { formatDate, formatDateTime, formatNumber, humanize } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { ALL_ROLES, ROLE_META } from "../lib/roles";
import type { AssetClassCatalog, Currency, ExchangeRate, Instrument, Page, Sector } from "../lib/types";
import { useAuthStore, type UserRole } from "../store/auth";

interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

type TabId = "catalogs" | "rates" | "instruments" | "users";

const TABS: { id: TabId; label: string }[] = [
  { id: "catalogs", label: "Catálogos" },
  { id: "rates", label: "Tipos de cambio" },
  { id: "instruments", label: "Instrumentos" },
  { id: "users", label: "Usuarios" },
];

const ASSET_CLASSES = [
  "EQUITY",
  "FIXED_INCOME_GOV",
  "FIXED_INCOME_CORP",
  "MUTUAL_FUND",
  "ETF",
  "CASH_EQUIVALENT",
  "DERIVATIVE",
];

function ActiveToggle({ active, busy, onToggle }: { active: boolean; busy: boolean; onToggle: () => void }) {
  return (
    <Button variant="secondary" disabled={busy} onClick={onToggle}>
      {active ? "Desactivar" : "Activar"}
    </Button>
  );
}

/** Runs a mutation, surfaces a generic error and refreshes the list. */
function useMutation(reload: () => void) {
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function run(key: string, request: () => Promise<unknown>) {
    setBusyKey(key);
    setError(null);
    try {
      await request();
      reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusyKey(null);
    }
  }
  return { busyKey, error, run };
}

function CatalogsTab() {
  const currencies = useAsync(() => apiRequest<Currency[]>("/catalogs/currencies"), []);
  const sectors = useAsync(() => apiRequest<Sector[]>("/catalogs/sectors"), []);
  const classes = useAsync(() => apiRequest<AssetClassCatalog[]>("/catalogs/asset-classes"), []);
  const currencyOps = useMutation(currencies.reload);
  const sectorOps = useMutation(sectors.reload);
  const classOps = useMutation(classes.reload);

  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [symbol, setSymbol] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  async function addCurrency(event: FormEvent) {
    event.preventDefault();
    const upper = code.trim().toUpperCase();
    if (!/^[A-Z]{3}$/.test(upper)) {
      setFormError("El código debe tener 3 letras (ISO 4217).");
      return;
    }
    setFormError(null);
    await currencyOps.run("create", () =>
      apiRequest("/catalogs/currencies", {
        method: "POST",
        body: JSON.stringify({ code: upper, name: name.trim(), symbol: symbol.trim() || null, decimals: 2, is_active: true }),
      }),
    );
    setCode("");
    setName("");
    setSymbol("");
  }

  return (
    <div className="space-y-6">
      <Panel title="Divisas">
        {currencyOps.error ? <ErrorNote message={currencyOps.error} /> : null}
        {currencies.loading ? <Loading /> : currencies.error ? <ErrorNote message={currencies.error} /> : (
          <Table head={["Código", "Nombre", "Símbolo", "Decimales", "Estatus", ""]}>
            {currencies.data?.map((c) => (
              <tr key={c.code}>
                <td className={`${td} font-mono`}>{c.code}</td>
                <td className={td}>{c.name}</td>
                <td className={td}>{c.symbol ?? "—"}</td>
                <td className={td}>{c.decimals}</td>
                <td className={td}><StatusBadge value={c.is_active ? "ACTIVE" : "INACTIVE"} /></td>
                <td className={td}>
                  <ActiveToggle
                    active={c.is_active}
                    busy={currencyOps.busyKey === c.code}
                    onToggle={() =>
                      void currencyOps.run(c.code, () =>
                        apiRequest(`/catalogs/currencies/${c.code}`, { method: "PATCH", body: JSON.stringify({ is_active: !c.is_active }) }),
                      )
                    }
                  />
                </td>
              </tr>
            ))}
          </Table>
        )}
        <form onSubmit={(e) => void addCurrency(e)} className="mt-4 grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
          <Field label="Código">
            <input value={code} maxLength={3} required onChange={(e) => setCode(e.target.value)} className={inputClass} />
          </Field>
          <Field label="Nombre">
            <input value={name} maxLength={100} required onChange={(e) => setName(e.target.value)} className={inputClass} />
          </Field>
          <Field label="Símbolo">
            <input value={symbol} maxLength={8} onChange={(e) => setSymbol(e.target.value)} className={inputClass} />
          </Field>
          <div className="flex items-end">
            <Button type="submit" disabled={currencyOps.busyKey === "create"}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Agregar divisa
            </Button>
          </div>
        </form>
        {formError ? <div className="mt-3"><ErrorNote message={formError} /></div> : null}
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Sectores">
          {sectorOps.error ? <ErrorNote message={sectorOps.error} /> : null}
          {sectors.loading ? <Loading /> : sectors.error ? <ErrorNote message={sectors.error} /> : (
            <Table head={["Código", "Nombre", "Estatus", ""]}>
              {sectors.data?.map((s) => (
                <tr key={s.code}>
                  <td className={`${td} font-mono text-xs`}>{s.code}</td>
                  <td className={td}>{s.name}</td>
                  <td className={td}><StatusBadge value={s.is_active ? "ACTIVE" : "INACTIVE"} /></td>
                  <td className={td}>
                    <ActiveToggle
                      active={s.is_active}
                      busy={sectorOps.busyKey === s.code}
                      onToggle={() =>
                        void sectorOps.run(s.code, () =>
                          apiRequest(`/catalogs/sectors/${s.code}`, { method: "PATCH", body: JSON.stringify({ is_active: !s.is_active }) }),
                        )
                      }
                    />
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Panel>

        <Panel title="Clases de activo">
          {classOps.error ? <ErrorNote message={classOps.error} /> : null}
          {classes.loading ? <Loading /> : classes.error ? <ErrorNote message={classes.error} /> : (
            <Table head={["Código", "Nombre", "Riesgo base", "Estatus", ""]}>
              {classes.data?.map((c) => (
                <tr key={c.code}>
                  <td className={`${td} font-mono text-xs`}>{c.code}</td>
                  <td className={td}>{c.name}</td>
                  <td className={td}>Nivel {c.default_risk_tier}</td>
                  <td className={td}><StatusBadge value={c.is_active ? "ACTIVE" : "INACTIVE"} /></td>
                  <td className={td}>
                    <ActiveToggle
                      active={c.is_active}
                      busy={classOps.busyKey === c.code}
                      onToggle={() =>
                        void classOps.run(c.code, () =>
                          apiRequest(`/catalogs/asset-classes/${c.code}`, { method: "PATCH", body: JSON.stringify({ is_active: !c.is_active }) }),
                        )
                      }
                    />
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Panel>
      </div>
    </div>
  );
}

function RatesTab() {
  const rates = useAsync(() => apiRequest<Page<ExchangeRate>>("/portal/exchange-rates?limit=100"), []);
  return (
    <Panel title="Tipos de cambio recientes">
      <p className="mb-3 text-xs text-slate-500">
        Los tipos de cambio se cargan por archivo desde la consola de operaciones; aquí se consultan los más recientes.
      </p>
      {rates.loading ? <Loading /> : rates.error ? <ErrorNote message={rates.error} /> : (rates.data?.items.length ?? 0) === 0 ? (
        <Empty>No hay tipos de cambio registrados.</Empty>
      ) : (
        <Table head={["Fecha", "Par", "Tipo de cambio", "Fuente"]}>
          {rates.data?.items.map((r) => (
            <tr key={r.id}>
              <td className={td}>{formatDate(r.rate_date)}</td>
              <td className={`${td} font-mono`}>{r.base_currency}/{r.quote_currency}</td>
              <td className={`${td} tabular-nums`}>{formatNumber(r.rate, 6)}</td>
              <td className={td}><Badge>{r.source}</Badge></td>
            </tr>
          ))}
        </Table>
      )}
    </Panel>
  );
}

function InstrumentsTab() {
  const [assetClass, setAssetClass] = useState("");
  const [search, setSearch] = useState("");
  const instruments = useAsync(
    () => apiRequest<Page<Instrument>>(`/instruments${toQuery({ asset_class: assetClass, limit: 200 })}`),
    [assetClass],
  );
  const ops = useMutation(instruments.reload);
  const term = search.trim().toLowerCase();
  const items = (instruments.data?.items ?? []).filter(
    (i) => term === "" || i.ticker.toLowerCase().includes(term) || i.name.toLowerCase().includes(term),
  );

  return (
    <Panel
      title="Directorio de instrumentos"
      actions={
        <div className="flex flex-wrap gap-2">
          <input
            type="search"
            aria-label="Buscar instrumento"
            placeholder="Buscar ticker o nombre"
            value={search}
            maxLength={100}
            onChange={(e) => setSearch(e.target.value)}
            className="rounded-md border border-slate-300 px-2 py-1.5 text-sm"
          />
          <select
            aria-label="Clase de activo"
            value={assetClass}
            onChange={(e) => setAssetClass(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">Todas las clases</option>
            {ASSET_CLASSES.map((a) => <option key={a} value={a}>{humanize(a)}</option>)}
          </select>
        </div>
      }
    >
      {ops.error ? <ErrorNote message={ops.error} /> : null}
      {instruments.loading ? <Loading /> : instruments.error ? <ErrorNote message={instruments.error} /> : items.length === 0 ? (
        <Empty>Sin instrumentos.</Empty>
      ) : (
        <Table head={["Ticker", "Nombre", "Clase", "Divisa", "Emisor", "Riesgo", "Liquidez", "Vencimiento", "Estatus", ""]}>
          {items.map((i) => (
            <tr key={i.id}>
              <td className={`${td} font-mono font-medium`}>{i.ticker}</td>
              <td className={`${td} max-w-56 truncate`} title={i.name}>{i.name}</td>
              <td className={td}>{humanize(i.asset_class)}</td>
              <td className={td}>{i.currency}</td>
              <td className={`${td} max-w-40 truncate`} title={i.issuer ?? ""}>{i.issuer ?? "—"}</td>
              <td className={td}>{i.risk_tier}</td>
              <td className={td}>{humanize(i.liquidity_tier)}</td>
              <td className={td}>{i.maturity_date ? formatDate(i.maturity_date) : "—"}</td>
              <td className={td}><StatusBadge value={i.is_active ? "ACTIVE" : "INACTIVE"} /></td>
              <td className={td}>
                <ActiveToggle
                  active={i.is_active}
                  busy={ops.busyKey === i.id}
                  onToggle={() =>
                    void ops.run(i.id, () =>
                      apiRequest(`/instruments/${i.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !i.is_active }) }),
                    )
                  }
                />
              </td>
            </tr>
          ))}
        </Table>
      )}
      <p className="mt-3 text-xs text-slate-500">
        Mostrando {items.length} de {instruments.data?.total ?? 0}. Los instrumentos con historial no se eliminan; se desactivan.
      </p>
    </Panel>
  );
}

function UsersTab() {
  const me = useAuthStore((s) => s.user);
  const users = useAsync(() => apiRequest<Page<AdminUser>>("/admin/users?limit=200"), []);
  const ops = useMutation(users.reload);

  return (
    <Panel title="Usuarios y roles">
      <p className="mb-3 text-xs text-slate-500">
        Los cambios de rol y activación quedan registrados en la bitácora de auditoría. No puede desactivar ni degradar su propia cuenta.
      </p>
      {ops.error ? <ErrorNote message={ops.error} /> : null}
      {users.loading ? <Loading /> : users.error ? <ErrorNote message={users.error} /> : (
        <Table head={["Usuario", "Correo", "Rol", "Estatus", "Alta", ""]}>
          {users.data?.items.map((u) => {
            const self = u.id === me?.id;
            return (
              <tr key={u.id}>
                <td className={td}>{u.full_name}</td>
                <td className={td}>{u.email}</td>
                <td className={td}>
                  <select
                    aria-label={`Rol de ${u.full_name}`}
                    value={u.role}
                    disabled={self || ops.busyKey === u.id}
                    onChange={(e) =>
                      void ops.run(u.id, () =>
                        apiRequest(`/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ role: e.target.value }) }),
                      )
                    }
                    className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm disabled:opacity-60"
                  >
                    {ALL_ROLES.map((r) => <option key={r} value={r}>{ROLE_META[r].label}</option>)}
                  </select>
                </td>
                <td className={td}><StatusBadge value={u.is_active ? "ACTIVE" : "INACTIVE"} /></td>
                <td className={td}>{formatDateTime(u.created_at)}</td>
                <td className={td}>
                  <ActiveToggle
                    active={u.is_active}
                    busy={self || ops.busyKey === u.id}
                    onToggle={() =>
                      void ops.run(u.id, () =>
                        apiRequest(`/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !u.is_active }) }),
                      )
                    }
                  />
                </td>
              </tr>
            );
          })}
        </Table>
      )}
    </Panel>
  );
}

export default function AdminSettings() {
  const [tab, setTab] = useState<TabId>("catalogs");
  return (
    <div>
      <PageHeader title="Administración del sistema" subtitle="Catálogos maestros, tipos de cambio, instrumentos y usuarios." />
      <div role="tablist" aria-label="Secciones de administración" className="mb-5 flex gap-1 border-b border-slate-200">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${
              tab === t.id ? "border-brand-600 text-brand-700" : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === "catalogs" ? <CatalogsTab /> : null}
        {tab === "rates" ? <RatesTab /> : null}
        {tab === "instruments" ? <InstrumentsTab /> : null}
        {tab === "users" ? <UsersTab /> : null}
      </div>
    </div>
  );
}
