import { useMemo, useState } from "react";
import { Download } from "lucide-react";
import AIInsightsCard from "../components/AIInsightsCard";
import { AllocationDonut, PerformanceArea } from "../components/charts";
import CurrencyDisplay from "../components/CurrencyDisplay";
import DateRangeFilter, { defaultRange } from "../components/DateRangeFilter";
import KPICard from "../components/KPICard";
import PercentageDisplay from "../components/PercentageDisplay";
import PortfolioSelect, { usePortfolios } from "../components/PortfolioSelect";
import {
  Button,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
  StatusBadge,
  Table,
  td,
} from "../components/ui";
import { apiRequest, toQuery } from "../lib/api";
import { downloadBlob, formatDate, formatDateTime, formatNumber, humanize, toNumber } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type {
  Alert,
  Page,
  PerformanceMetrics,
  PortfolioCommentary,
  Transaction,
  ValuationHistoryPoint,
  ValuationPositions,
  ValuationSummary,
} from "../lib/types";

/** Neutralises spreadsheet formula injection in exported CSV cells. */
function csvCell(value: string | number): string {
  const text = String(value);
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return `"${safe.replaceAll('"', '""')}"`;
}

export default function ClientPortal() {
  const portfolios = usePortfolios();
  const [selected, setSelected] = useState<string | null>(null);
  const [range, setRange] = useState(defaultRange(365));

  const list = portfolios.data?.items ?? [];
  const portfolioId = selected ?? list[0]?.id ?? null;

  const summary = useAsync(
    () => (portfolioId ? apiRequest<ValuationSummary>(`/valuation/portfolio/${portfolioId}/summary`) : Promise.resolve(null)),
    [portfolioId],
  );
  const positions = useAsync(
    () =>
      portfolioId
        ? apiRequest<ValuationPositions>(`/valuation/portfolio/${portfolioId}/positions`)
        : Promise.resolve(null),
    [portfolioId],
  );
  const history = useAsync(
    () =>
      portfolioId
        ? apiRequest<ValuationHistoryPoint[]>(`/portal/portfolios/${portfolioId}/valuation-history?points=400`)
        : Promise.resolve([] as ValuationHistoryPoint[]),
    [portfolioId],
  );
  const performance = useAsync(
    () =>
      portfolioId
        ? apiRequest<PerformanceMetrics>(`/performance/portfolio/${portfolioId}?period=YTD`)
        : Promise.resolve(null),
    [portfolioId],
  );
  const movements = useAsync(
    () =>
      portfolioId
        ? apiRequest<Page<Transaction>>(`/portal/portfolios/${portfolioId}/transactions?limit=50`)
        : Promise.resolve(null),
    [portfolioId],
  );
  const alerts = useAsync(
    () =>
      portfolioId
        ? apiRequest<Page<Alert>>(`/alerts${toQuery({ portfolio_id: portfolioId, limit: 20 })}`)
        : Promise.resolve(null),
    [portfolioId],
  );
  const commentary = useAsync(
    () =>
      portfolioId
        ? apiRequest<PortfolioCommentary>("/ai/portfolio-commentary", {
            method: "POST",
            body: JSON.stringify({ portfolio_id: portfolioId, period: "YTD", audience: "CLIENT", language: "es" }),
          })
        : Promise.resolve(null),
    [portfolioId],
  );

  const currency = summary.data?.base_currency ?? list.find((p) => p.id === portfolioId)?.base_currency ?? "MXN";

  const allocation = useMemo(() => {
    const byClass = new Map<string, number>();
    for (const p of positions.data?.positions ?? []) {
      byClass.set(p.asset_class, (byClass.get(p.asset_class) ?? 0) + toNumber(p.market_value));
    }
    const cash = toNumber(positions.data?.cash_balance);
    if (cash > 0) byClass.set("CASH", cash);
    return [...byClass.entries()].map(([name, value]) => ({ name: humanize(name), value }));
  }, [positions.data]);

  const series = useMemo(
    () =>
      (history.data ?? [])
        .filter((p) => p.cut_off_date >= range.from && p.cut_off_date <= range.to)
        .map((p) => ({ date: p.cut_off_date, value: toNumber(p.total_portfolio_value) })),
    [history.data, range],
  );

  function downloadSummary() {
    if (!summary.data || !positions.data) return;
    const rows: (string | number)[][] = [
      ["Portafolio", list.find((p) => p.id === portfolioId)?.portfolio_name ?? ""],
      ["Fecha de corte", summary.data.cut_off_date],
      ["Moneda base", currency],
      ["Valor total", summary.data.total_portfolio_value],
      ["Efectivo", summary.data.cash_balance],
      ["P&L no realizado", summary.data.unrealized_pnl],
      [],
      ["Ticker", "Instrumento", "Clase", "Cantidad", "Valor de mercado", "Peso %", "P&L no realizado"],
      ...positions.data.positions.map((p) => [
        p.ticker,
        p.name,
        p.asset_class,
        p.quantity,
        p.market_value,
        p.weight_pct,
        p.unrealized_pnl,
      ]),
    ];
    const csv = rows.map((row) => row.map(csvCell).join(",")).join("\n");
    downloadBlob(new Blob([csv], { type: "text/csv;charset=utf-8" }), `resumen-${summary.data.cut_off_date}.csv`);
  }

  if (portfolios.loading) return <Loading />;
  if (portfolios.error) return <ErrorNote message={portfolios.error} />;
  if (list.length === 0) return <Empty>No hay portafolios asociados a su cuenta.</Empty>;

  const s = summary.data;
  const perf = performance.data;
  const commentaryData = commentary.data;

  return (
    <div>
      <PageHeader
        title="Mi portafolio"
        subtitle="Posición consolidada, distribución de activos, desempeño y movimientos."
        actions={
          <div className="flex flex-wrap items-end gap-3">
            <PortfolioSelect portfolios={list} value={portfolioId} onChange={setSelected} />
            <Button variant="secondary" onClick={downloadSummary} disabled={!s || !positions.data}>
              <Download className="h-4 w-4" aria-hidden="true" />
              Descargar resumen
            </Button>
          </div>
        }
      />

      {summary.error ? (
        <ErrorNote message="Aún no hay una valuación disponible para este portafolio." />
      ) : summary.loading ? (
        <Loading />
      ) : s ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <KPICard
            label="Valor total"
            value={<CurrencyDisplay value={s.total_portfolio_value} currency={currency} />}
            hint={`Corte al ${formatDate(s.cut_off_date)}`}
          />
          <KPICard
            label="P&L no realizado"
            value={<CurrencyDisplay value={s.unrealized_pnl} currency={currency} signed />}
            hint={`Costo base ${formatNumber(s.total_cost_basis)}`}
          />
          <KPICard
            label="Rendimiento YTD (TWR)"
            value={<PercentageDisplay value={s.twr_ytd} signed />}
            hint={perf?.benchmark_id ? `Benchmark ${perf.benchmark_id}: ${formatNumber(perf.benchmark_return_pct)}%` : undefined}
          />
          <KPICard
            label="Efectivo"
            value={<CurrencyDisplay value={s.cash_balance} currency={currency} />}
            hint={`Rend. personal (XIRR): ${s.mwr_xirr === null ? "—" : `${formatNumber(s.mwr_xirr)}%`}`}
          />
        </div>
      ) : null}

      <div className="mt-6 grid gap-4 xl:grid-cols-3">
        <Panel title="Distribución de activos" className="xl:col-span-1">
          {positions.loading ? <Loading /> : allocation.length === 0 ? <Empty>Sin posiciones valuadas.</Empty> : (
            <AllocationDonut data={allocation} currency={currency} />
          )}
        </Panel>
        <Panel
          title="Evolución del portafolio"
          className="xl:col-span-2"
          actions={<DateRangeFilter value={range} onChange={setRange} />}
        >
          {history.loading ? <Loading /> : series.length < 2 ? (
            <Empty>No hay suficientes valuaciones en el rango seleccionado.</Empty>
          ) : (
            <PerformanceArea points={series} currency={currency} />
          )}
        </Panel>
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <AIInsightsCard
            title="Comentario del portafolio"
            loading={commentary.loading}
            error={commentary.error}
            source={commentaryData?.source}
            model={commentaryData?.model}
            generatedAt={commentaryData?.generated_at}
            disclaimer={commentaryData?.disclaimer}
            sections={
              commentaryData
                ? [
                    { heading: "Resumen", text: commentaryData.review_summary },
                    { heading: "Desempeño", text: commentaryData.performance_narrative },
                    { heading: "Riesgo y concentración", text: commentaryData.risk_and_concentration_brief },
                    { heading: "Puntos clave", items: commentaryData.key_points },
                  ]
                : []
            }
          />
        </div>
        <Panel title="Alertas">
          {alerts.loading ? <Loading /> : (alerts.data?.items.length ?? 0) === 0 ? (
            <Empty>Sin alertas.</Empty>
          ) : (
            <ul className="space-y-3">
              {alerts.data?.items.map((alert) => (
                <li key={alert.id} className="text-sm">
                  <div className="flex items-center gap-2">
                    <StatusBadge value={alert.severity} />
                    <StatusBadge value={alert.status} />
                  </div>
                  <p className="mt-1 font-medium text-slate-900">{alert.title}</p>
                  <p className="text-xs text-slate-500">{formatDateTime(alert.created_at)}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel title="Posiciones" className="mt-6">
        {positions.loading ? <Loading /> : (
          <Table head={["Instrumento", "Clase", "Cantidad", "Precio", "Valor de mercado", "Peso", "P&L no realizado"]}>
            {(positions.data?.positions ?? []).map((p) => (
              <tr key={p.instrument_id}>
                <td className={td}>
                  <span className="font-medium text-slate-900">{p.ticker}</span>
                  <span className="block text-xs text-slate-500">{p.name}</span>
                </td>
                <td className={td}>{humanize(p.asset_class)}</td>
                <td className={`${td} tabular-nums`}>{formatNumber(p.quantity, 4)}</td>
                <td className={`${td} tabular-nums`}>{formatNumber(p.market_price, 4)}</td>
                <td className={td}><CurrencyDisplay value={p.market_value} currency={currency} /></td>
                <td className={td}><PercentageDisplay value={p.weight_pct} /></td>
                <td className={td}><CurrencyDisplay value={p.unrealized_pnl} currency={currency} signed /></td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>

      <Panel title="Movimientos recientes" className="mt-6">
        {movements.loading ? <Loading /> : (movements.data?.items.length ?? 0) === 0 ? (
          <Empty>Sin movimientos registrados.</Empty>
        ) : (
          <Table head={["Fecha", "Tipo", "Instrumento", "Cantidad", "Precio", "Monto neto", "Estatus"]}>
            {movements.data?.items.map((t) => (
              <tr key={t.id}>
                <td className={td}>{formatDate(t.trade_date)}</td>
                <td className={td}>{humanize(t.transaction_type)}</td>
                <td className={td}>{t.ticker ?? "—"}</td>
                <td className={`${td} tabular-nums`}>{formatNumber(t.quantity, 4)}</td>
                <td className={`${td} tabular-nums`}>{formatNumber(t.price, 4)}</td>
                <td className={td}><CurrencyDisplay value={t.net_amount} currency={t.currency} /></td>
                <td className={td}><StatusBadge value={t.status} /></td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </div>
  );
}
