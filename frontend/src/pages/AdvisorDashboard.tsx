import { useMemo, useState } from "react";
import { ClipboardList } from "lucide-react";
import AIInsightsCard from "../components/AIInsightsCard";
import AlertExplainModal from "../components/AlertExplainModal";
import CurrencyDisplay from "../components/CurrencyDisplay";
import KPICard from "../components/KPICard";
import PercentageDisplay from "../components/PercentageDisplay";
import RiskQuestionnaireModal from "../components/RiskQuestionnaireModal";
import { Badge, Button, Empty, ErrorNote, Loading, PageHeader, Panel, StatusBadge, Table, td, type Tone } from "../components/ui";
import { ApiError, apiRequest, errorMessage } from "../lib/api";
import { formatDate, formatDateTime, humanize } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type {
  Alert,
  ClientSummary,
  Page,
  PortfolioCommentary,
  RiskProfile,
  RiskProfileHistory,
  ScopedPortfolio,
  ValuationSummary,
} from "../lib/types";

interface ClientRow {
  client: ClientSummary;
  portfolios: ScopedPortfolio[];
  profile: RiskProfile | null;
  valuations: ValuationSummary[];
  activeAlerts: Alert[];
}

interface Overview {
  rows: ClientRow[];
  alerts: Alert[];
}

async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 422)) return null;
    throw e;
  }
}

async function loadOverview(): Promise<Overview> {
  const [clients, portfolios, alerts] = await Promise.all([
    apiRequest<Page<ClientSummary>>("/portal/clients?limit=200"),
    apiRequest<Page<ScopedPortfolio>>("/portal/portfolios?limit=200"),
    apiRequest<Page<Alert>>("/alerts?limit=200"),
  ]);
  const active = alerts.items.filter((a) => a.status === "OPEN" || a.status === "ACKNOWLEDGED");
  const rows = await Promise.all(
    clients.items.map(async (client): Promise<ClientRow> => {
      const owned = portfolios.items.filter((p) => p.client_id === client.id);
      const [history, valuations] = await Promise.all([
        optional(apiRequest<RiskProfileHistory>(`/clients/${client.id}/risk-profile`)),
        Promise.all(
          owned.map((p) => optional(apiRequest<ValuationSummary>(`/valuation/portfolio/${p.id}/summary`))),
        ),
      ]);
      const ids = new Set(owned.map((p) => p.id));
      return {
        client,
        portfolios: owned,
        profile: history?.current ?? null,
        valuations: valuations.filter((v): v is ValuationSummary => v !== null),
        activeAlerts: active.filter((a) => ids.has(a.portfolio_id)),
      };
    }),
  );
  return { rows, alerts: active };
}

function suitability(profile: RiskProfile | null): { label: string; tone: Tone } {
  if (!profile) return { label: "Sin perfil", tone: "red" };
  if (profile.is_expired) return { label: "Perfil vencido", tone: "red" };
  if (profile.days_to_expiry !== null && profile.days_to_expiry <= 30) {
    return { label: `Vence en ${profile.days_to_expiry} d`, tone: "amber" };
  }
  return { label: "Vigente", tone: "green" };
}

function health(row: ClientRow): { label: string; tone: Tone } {
  if (row.activeAlerts.some((a) => a.severity === "CRITICAL")) return { label: "Crítica", tone: "red" };
  if (row.activeAlerts.some((a) => a.severity === "WARNING")) return { label: "Atención", tone: "amber" };
  return { label: "Saludable", tone: "green" };
}

export default function AdvisorDashboard() {
  const overview = useAsync(loadOverview, []);
  const [questionnaire, setQuestionnaire] = useState<ClientSummary | null>(null);
  const [explain, setExplain] = useState<Alert | null>(null);
  const [focusPortfolio, setFocusPortfolio] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const rows = overview.data?.rows ?? [];
  const alerts = overview.data?.alerts ?? [];
  const portfolioId = focusPortfolio ?? rows.find((r) => r.portfolios.length > 0)?.portfolios[0]?.id ?? null;

  const commentary = useAsync(
    () =>
      portfolioId
        ? apiRequest<PortfolioCommentary>("/ai/portfolio-commentary", {
            method: "POST",
            body: JSON.stringify({ portfolio_id: portfolioId, period: "MTD", audience: "ADVISOR", language: "es" }),
          })
        : Promise.resolve(null),
    [portfolioId],
  );

  const portfolioLabel = useMemo(() => {
    const map = new Map<string, string>();
    for (const r of rows) for (const p of r.portfolios) map.set(p.id, `${p.portfolio_code} · ${r.client.last_name}`);
    return map;
  }, [rows]);

  const kpis = useMemo(() => {
    const aum = rows.reduce(
      (sum, r) => sum + r.valuations.reduce((s, v) => s + Number(v.total_portfolio_value || 0), 0),
      0,
    );
    return {
      clients: rows.length,
      aum,
      pending: alerts.length,
      profileIssues: rows.filter((r) => suitability(r.profile).tone !== "green").length,
    };
  }, [rows, alerts]);

  async function acknowledge(alert: Alert) {
    setActionError(null);
    try {
      await apiRequest<Alert>(`/alerts/${alert.id}/acknowledge`, { method: "POST" });
      overview.reload();
    } catch (e) {
      setActionError(errorMessage(e));
    }
  }

  const c = commentary.data;

  return (
    <div>
      <PageHeader
        title="Mis clientes"
        subtitle="Idoneidad, salud de portafolio y alertas pendientes de los clientes asignados."
      />

      {overview.loading ? <Loading /> : null}
      {overview.error ? <ErrorNote message={overview.error} /> : null}
      {actionError ? <ErrorNote message={actionError} /> : null}

      {!overview.loading && !overview.error ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KPICard label="Clientes asignados" value={kpis.clients} />
            <KPICard label="Activos bajo asesoría" value={<CurrencyDisplay value={kpis.aum} />} hint="Suma de valuaciones más recientes" />
            <KPICard label="Alertas pendientes" value={kpis.pending} />
            <KPICard label="Perfiles por atender" value={kpis.profileIssues} hint="Sin perfil, vencidos o por vencer" />
          </div>

          <Panel title="Clientes" className="mt-6">
            {rows.length === 0 ? (
              <Empty>No tiene clientes asignados.</Empty>
            ) : (
              <Table head={["Cliente", "Segmento", "Perfil de riesgo", "Idoneidad", "Valor", "TWR YTD", "Salud", "Alertas", ""]}>
                {rows.map((row) => {
                  const suit = suitability(row.profile);
                  const h = health(row);
                  const total = row.valuations.reduce((s, v) => s + Number(v.total_portfolio_value || 0), 0);
                  const twr = row.valuations[0]?.twr_ytd ?? null;
                  const currency = row.valuations[0]?.base_currency ?? "MXN";
                  return (
                    <tr key={row.client.id}>
                      <td className={td}>
                        <span className="font-medium text-slate-900">
                          {row.client.first_name} {row.client.last_name}
                        </span>
                        <span className="block text-xs text-slate-500">{row.client.client_code}</span>
                      </td>
                      <td className={td}>{humanize(row.client.segment)}</td>
                      <td className={td}>{row.profile ? humanize(row.profile.profile_category) : "—"}</td>
                      <td className={td}>
                        <Badge tone={suit.tone}>{suit.label}</Badge>
                      </td>
                      <td className={td}>
                        <CurrencyDisplay value={total} currency={currency} />
                      </td>
                      <td className={td}>
                        <PercentageDisplay value={twr} signed />
                      </td>
                      <td className={td}>
                        <Badge tone={h.tone}>{h.label}</Badge>
                      </td>
                      <td className={`${td} tabular-nums`}>{row.activeAlerts.length}</td>
                      <td className={`${td} text-right`}>
                        <div className="flex justify-end gap-2">
                          {row.portfolios[0] ? (
                            <Button variant="secondary" onClick={() => setFocusPortfolio(row.portfolios[0].id)}>
                              Ver análisis
                            </Button>
                          ) : null}
                          <Button variant="secondary" onClick={() => setQuestionnaire(row.client)}>
                            <ClipboardList className="h-4 w-4" aria-hidden="true" />
                            Cuestionario
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </Table>
            )}
          </Panel>

          <div className="mt-6 grid gap-4 xl:grid-cols-2">
            <Panel title="Alertas pendientes">
              {alerts.length === 0 ? (
                <Empty>Sin alertas pendientes.</Empty>
              ) : (
                <ul className="divide-y divide-slate-100">
                  {alerts.map((alert) => (
                    <li key={alert.id} className="flex flex-wrap items-start justify-between gap-3 py-3 text-sm">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge value={alert.severity} />
                          <StatusBadge value={alert.status} />
                          <span className="text-xs text-slate-500">{portfolioLabel.get(alert.portfolio_id) ?? ""}</span>
                        </div>
                        <p className="mt-1 font-medium text-slate-900">{alert.title}</p>
                        <p className="text-xs text-slate-500">
                          {formatDateTime(alert.created_at)} · SLA {formatDate(alert.sla_due_at)}
                        </p>
                      </div>
                      <div className="flex gap-2">
                        <Button variant="secondary" onClick={() => setExplain(alert)}>
                          Explicar
                        </Button>
                        {alert.status === "OPEN" ? (
                          <Button variant="secondary" onClick={() => void acknowledge(alert)}>
                            Reconocer
                          </Button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>

            <AIInsightsCard
              title={`Análisis del portafolio${portfolioId ? ` · ${portfolioLabel.get(portfolioId) ?? ""}` : ""}`}
              loading={commentary.loading}
              error={portfolioId ? commentary.error : null}
              source={c?.source}
              model={c?.model}
              generatedAt={c?.generated_at}
              disclaimer={c?.disclaimer}
              sections={
                c
                  ? [
                      { heading: "Resumen", text: c.review_summary },
                      { heading: "Desempeño", text: c.performance_narrative },
                      { heading: "Riesgo y concentración", text: c.risk_and_concentration_brief },
                      { heading: "Puntos clave", items: c.key_points },
                    ]
                  : []
              }
            />
          </div>
        </>
      ) : null}

      <RiskQuestionnaireModal
        clientId={questionnaire?.id ?? null}
        clientName={questionnaire ? `${questionnaire.first_name} ${questionnaire.last_name}` : ""}
        onClose={() => setQuestionnaire(null)}
        onSaved={overview.reload}
      />
      <AlertExplainModal alert={explain} audience="ADVISOR" onClose={() => setExplain(null)} />
    </div>
  );
}
