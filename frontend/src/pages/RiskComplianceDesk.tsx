import { useMemo, useState } from "react";
import { Gauge } from "lucide-react";
import AlertExplainModal from "../components/AlertExplainModal";
import AlertModal from "../components/AlertModal";
import KPICard from "../components/KPICard";
import { usePortfolios } from "../components/PortfolioSelect";
import {
  Badge,
  Button,
  Empty,
  ErrorNote,
  Field,
  inputClass,
  Loading,
  PageHeader,
  Panel,
  StatusBadge,
  Table,
  td,
} from "../components/ui";
import { apiRequest, errorMessage, toQuery } from "../lib/api";
import { formatCountdown, formatDateTime, humanize, toNumber } from "../lib/format";
import { useAsync, useNow } from "../lib/hooks";
import type {
  Alert,
  AlertSeverity,
  AlertStatus,
  AlertSummary,
  AlertType,
  Page,
  RiskEvaluation,
  ScopedPortfolio,
} from "../lib/types";
import { useAuthStore } from "../store/auth";

type Action = { kind: "resolve" | "override"; alert: Alert };

const ALERT_TYPES: AlertType[] = [
  "SUITABILITY_BREACH",
  "CONCENTRATION_LIMIT",
  "DRAWDOWN_THRESHOLD",
  "EXPIRATION_MATURITY",
  "RECONCILIATION_EXCEPTION",
  "PROFILE_EXPIRING",
];
const STATUSES: AlertStatus[] = ["OPEN", "ACKNOWLEDGED", "RESOLVED", "OVERRIDDEN"];
const SEVERITIES: AlertSeverity[] = ["CRITICAL", "WARNING", "INFO"];

/** Heat colour from utilisation of the limit (actual / limit). */
function heat(limit: number, actual: number): string {
  if (limit <= 0) return actual > 0 ? "bg-red-200 text-red-900" : "bg-slate-100 text-slate-700";
  const ratio = actual / limit;
  if (ratio > 1) return "bg-red-200 text-red-900";
  if (ratio >= 0.85) return "bg-amber-200 text-amber-900";
  if (ratio >= 0.6) return "bg-yellow-100 text-yellow-900";
  return "bg-emerald-100 text-emerald-900";
}

function ruleKey(rule: string, subject: string | null): string {
  return subject ? `${humanize(rule)} · ${subject}` : humanize(rule);
}

function SlaCell({ alert, now }: { alert: Alert; now: number }) {
  const closed = alert.status === "RESOLVED" || alert.status === "OVERRIDDEN";
  if (closed) {
    return alert.sla_breached ? <Badge tone="red">Fuera de SLA</Badge> : <Badge tone="green">En SLA</Badge>;
  }
  const { text, overdue } = formatCountdown(alert.sla_due_at, now);
  return <Badge tone={overdue ? "red" : "slate"}>{text}</Badge>;
}

export default function RiskComplianceDesk() {
  const role = useAuthStore((s) => s.user?.role);
  const now = useNow();
  const portfolios = usePortfolios();
  const [filters, setFilters] = useState<{ status: string; severity: string; type: string }>({
    status: "",
    severity: "",
    type: "",
  });
  const alerts = useAsync(
    () =>
      apiRequest<Page<Alert>>(
        `/alerts${toQuery({
          status: filters.status,
          severity: filters.severity,
          alert_type: filters.type,
          limit: 200,
        })}`,
      ),
    [filters.status, filters.severity, filters.type],
  );
  const summary = useAsync(() => apiRequest<AlertSummary>("/alerts/summary"), []);

  const [evaluations, setEvaluations] = useState<RiskEvaluation[]>([]);
  const [evalBusy, setEvalBusy] = useState(false);
  const [evalNote, setEvalNote] = useState<string | null>(null);

  const [explain, setExplain] = useState<Alert | null>(null);
  const [action, setAction] = useState<Action | null>(null);
  const [notes, setNotes] = useState("");
  const [consent, setConsent] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);

  const list: ScopedPortfolio[] = portfolios.data?.items ?? [];
  const canOverride = role === "RISK_COMPLIANCE" || role === "SYSTEM_ADMIN";
  const portfolioName = useMemo(() => new Map(list.map((p) => [p.id, p.portfolio_code])), [list]);

  const heatRules = useMemo(() => {
    const keys = new Set<string>();
    for (const ev of evaluations) for (const l of ev.limits) keys.add(ruleKey(l.rule, l.subject));
    return [...keys].sort();
  }, [evaluations]);

  const suitabilityLog = useMemo(
    () => (alerts.data?.items ?? []).filter((a) => a.alert_type === "SUITABILITY_BREACH"),
    [alerts.data],
  );

  async function evaluateAll() {
    setEvalBusy(true);
    setEvalNote(null);
    const results: RiskEvaluation[] = [];
    let skipped = 0;
    for (const p of list) {
      try {
        results.push(await apiRequest<RiskEvaluation>(`/risk/evaluate/${p.id}`, { method: "POST", body: "{}" }));
      } catch {
        skipped++; // typically a portfolio without a valuation snapshot yet
      }
    }
    setEvaluations(results);
    setEvalNote(skipped > 0 ? `${skipped} portafolio(s) omitidos por no tener valuación disponible.` : null);
    setEvalBusy(false);
    alerts.reload();
    summary.reload();
  }

  async function acknowledge(alert: Alert) {
    setRowError(null);
    try {
      await apiRequest<Alert>(`/alerts/${alert.id}/acknowledge`, { method: "POST" });
      alerts.reload();
      summary.reload();
    } catch (e) {
      setRowError(errorMessage(e));
    }
  }

  function openAction(kind: Action["kind"], alert: Alert) {
    setNotes("");
    setConsent(false);
    setActionError(null);
    setAction({ kind, alert });
  }

  async function submitAction() {
    if (!action) return;
    setActionBusy(true);
    setActionError(null);
    try {
      const body =
        action.kind === "resolve"
          ? { resolution_notes: notes.trim() }
          : { justification: notes.trim(), client_consent_acknowledged: consent };
      await apiRequest<Alert>(`/alerts/${action.alert.id}/${action.kind}`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setAction(null);
      alerts.reload();
      summary.reload();
    } catch (e) {
      setActionError(errorMessage(e));
    } finally {
      setActionBusy(false);
    }
  }

  const minLength = action?.kind === "override" ? 20 : 5;
  const valid = notes.trim().length >= minLength && (action?.kind !== "override" || consent);
  const s = summary.data;

  return (
    <div>
      <PageHeader
        title="Riesgos y cumplimiento"
        subtitle="Límites de concentración, incumplimientos de idoneidad y centro de alertas con SLA."
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KPICard label="Alertas activas" value={s?.active ?? "—"} />
        <KPICard label="Críticas activas" value={s?.by_severity.CRITICAL ?? 0} />
        <KPICard label="SLA incumplido" value={s?.sla_breached ?? 0} />
        <KPICard label="Incumplimientos de idoneidad" value={s?.by_type.SUITABILITY_BREACH ?? 0} hint="Alertas activas" />
      </div>

      <Panel
        title="Mapa de calor de límites de concentración"
        className="mt-6"
        actions={
          <Button onClick={() => void evaluateAll()} disabled={evalBusy || list.length === 0}>
            <Gauge className="h-4 w-4" aria-hidden="true" />
            {evalBusy ? "Evaluando…" : "Evaluar portafolios"}
          </Button>
        }
      >
        <p className="mb-3 text-xs text-slate-500">
          La evaluación usa la última valuación de cada portafolio y puede crear, actualizar o cerrar alertas. Color según
          utilización del límite: verde &lt; 60 %, amarillo 60–85 %, ámbar 85–100 %, rojo en incumplimiento.
        </p>
        {evalNote ? <ErrorNote message={evalNote} /> : null}
        {evaluations.length === 0 ? (
          <Empty>Ejecute una evaluación para ver la utilización de límites por portafolio.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full border-separate border-spacing-1 text-xs">
              <thead>
                <tr>
                  <th scope="col" className="px-2 py-1 text-left font-medium text-slate-500">Portafolio</th>
                  {heatRules.map((rule) => (
                    <th key={rule} scope="col" className="px-2 py-1 text-left font-medium text-slate-500">{rule}</th>
                  ))}
                  <th scope="col" className="px-2 py-1 text-left font-medium text-slate-500">Drawdown</th>
                </tr>
              </thead>
              <tbody>
                {evaluations.map((ev) => (
                  <tr key={ev.portfolio_id}>
                    <th scope="row" className="whitespace-nowrap px-2 py-1 text-left font-medium text-slate-800">
                      {portfolioName.get(ev.portfolio_id) ?? ev.portfolio_id.slice(0, 8)}
                    </th>
                    {heatRules.map((rule) => {
                      const check = ev.limits.find((l) => ruleKey(l.rule, l.subject) === rule);
                      if (!check) return <td key={rule} className="rounded bg-slate-50 px-2 py-1.5 text-center text-slate-400">—</td>;
                      const limit = toNumber(check.limit_pct);
                      const actual = toNumber(check.actual_pct);
                      return (
                        <td
                          key={rule}
                          className={`rounded px-2 py-1.5 text-center tabular-nums ${heat(limit, actual)}`}
                          title={`${rule}: ${actual.toFixed(2)}% de ${limit.toFixed(2)}%`}
                        >
                          {actual.toFixed(1)}% / {limit.toFixed(0)}%
                        </td>
                      );
                    })}
                    <td
                      className={`rounded px-2 py-1.5 text-center tabular-nums ${
                        ev.drawdown ? (ev.drawdown.status === "BREACH" ? "bg-red-200 text-red-900" : "bg-emerald-100 text-emerald-900") : "bg-slate-50 text-slate-400"
                      }`}
                    >
                      {ev.drawdown ? `${toNumber(ev.drawdown.drawdown_pct).toFixed(1)}%` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel
        title="Centro de alertas"
        className="mt-6"
        actions={
          <div className="flex flex-wrap gap-2">
            <select
              aria-label="Estatus"
              value={filters.status}
              onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            >
              <option value="">Todos los estatus</option>
              {STATUSES.map((v) => <option key={v} value={v}>{humanize(v)}</option>)}
            </select>
            <select
              aria-label="Severidad"
              value={filters.severity}
              onChange={(e) => setFilters((f) => ({ ...f, severity: e.target.value }))}
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            >
              <option value="">Todas las severidades</option>
              {SEVERITIES.map((v) => <option key={v} value={v}>{humanize(v)}</option>)}
            </select>
            <select
              aria-label="Tipo"
              value={filters.type}
              onChange={(e) => setFilters((f) => ({ ...f, type: e.target.value }))}
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            >
              <option value="">Todos los tipos</option>
              {ALERT_TYPES.map((v) => <option key={v} value={v}>{humanize(v)}</option>)}
            </select>
          </div>
        }
      >
        {rowError ? <ErrorNote message={rowError} /> : null}
        {alerts.loading ? <Loading /> : alerts.error ? <ErrorNote message={alerts.error} /> : (alerts.data?.items.length ?? 0) === 0 ? (
          <Empty>No hay alertas con los filtros seleccionados.</Empty>
        ) : (
          <Table head={["Severidad", "Estatus", "Tipo", "Portafolio", "Título", "Creada", "SLA", "Acciones"]}>
            {alerts.data?.items.map((alert) => {
              const active = alert.status === "OPEN" || alert.status === "ACKNOWLEDGED";
              return (
                <tr key={alert.id}>
                  <td className={td}><StatusBadge value={alert.severity} /></td>
                  <td className={td}><StatusBadge value={alert.status} /></td>
                  <td className={td}>{humanize(alert.alert_type)}</td>
                  <td className={td}>{portfolioName.get(alert.portfolio_id) ?? "—"}</td>
                  <td className={`${td} max-w-64 truncate`} title={alert.title}>{alert.title}</td>
                  <td className={td}>{formatDateTime(alert.created_at)}</td>
                  <td className={td}><SlaCell alert={alert} now={now} /></td>
                  <td className={td}>
                    <div className="flex gap-2">
                      <Button variant="secondary" onClick={() => setExplain(alert)}>Explicar</Button>
                      {alert.status === "OPEN" ? (
                        <Button variant="secondary" onClick={() => void acknowledge(alert)}>Reconocer</Button>
                      ) : null}
                      {active ? (
                        <Button variant="secondary" onClick={() => openAction("resolve", alert)}>Resolver</Button>
                      ) : null}
                      {active && canOverride ? (
                        <Button variant="secondary" onClick={() => openAction("override", alert)}>Excepción</Button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              );
            })}
          </Table>
        )}
      </Panel>

      <Panel title="Bitácora de incumplimientos de idoneidad" className="mt-6">
        {suitabilityLog.length === 0 ? (
          <Empty>Sin incumplimientos de idoneidad en los filtros actuales.</Empty>
        ) : (
          <Table head={["Fecha", "Portafolio", "Severidad", "Estatus", "Detalle", "Resolución"]}>
            {suitabilityLog.map((a) => (
              <tr key={a.id}>
                <td className={td}>{formatDateTime(a.created_at)}</td>
                <td className={td}>{portfolioName.get(a.portfolio_id) ?? "—"}</td>
                <td className={td}><StatusBadge value={a.severity} /></td>
                <td className={td}><StatusBadge value={a.status} /></td>
                <td className={`${td} max-w-72 truncate`} title={a.description ?? a.title}>{a.description ?? a.title}</td>
                <td className={`${td} max-w-64 truncate`} title={a.resolution_notes ?? ""}>{a.resolution_notes ?? "—"}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>

      <AlertExplainModal alert={explain} audience="ADVISOR" onClose={() => setExplain(null)} />

      <AlertModal
        open={action !== null}
        onClose={() => setAction(null)}
        title={action?.kind === "override" ? "Registrar excepción" : "Resolver alerta"}
        footer={
          <>
            <Button variant="secondary" onClick={() => setAction(null)}>Cancelar</Button>
            <Button onClick={() => void submitAction()} disabled={!valid || actionBusy}>
              {actionBusy ? "Guardando…" : action?.kind === "override" ? "Aprobar excepción" : "Resolver"}
            </Button>
          </>
        }
      >
        {action ? (
          <div className="space-y-4">
            <div>
              <p className="text-sm font-medium text-slate-900">{action.alert.title}</p>
              <div className="mt-1 flex gap-2"><StatusBadge value={action.alert.severity} /><StatusBadge value={action.alert.status} /></div>
            </div>
            <Field
              label={action.kind === "override" ? "Justificación escrita (mín. 20 caracteres)" : "Notas de resolución (mín. 5 caracteres)"}
            >
              <textarea
                rows={4}
                maxLength={2000}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className={inputClass}
              />
            </Field>
            {action.kind === "override" ? (
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1" />
                El cliente fue informado y otorgó su consentimiento a esta excepción. Quedará registrada en la bitácora de auditoría.
              </label>
            ) : null}
            {actionError ? <ErrorNote message={actionError} /> : null}
          </div>
        ) : null}
      </AlertModal>
    </div>
  );
}
