import { useMemo, useState } from "react";
import { PairedBars } from "../components/charts";
import CurrencyDisplay from "../components/CurrencyDisplay";
import KPICard from "../components/KPICard";
import PercentageDisplay from "../components/PercentageDisplay";
import PortfolioSelect, { usePortfolios } from "../components/PortfolioSelect";
import {
  Empty,
  ErrorNote,
  Field,
  inputClass,
  Loading,
  PageHeader,
  Panel,
  Table,
  td,
} from "../components/ui";
import { ApiError, apiRequest, toQuery } from "../lib/api";
import { daysAgoIso, formatDate, humanize, todayIso, toNumber } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type {
  PerformanceMetrics,
  PerformancePeriod,
  PortfolioComparison,
  ScopedPortfolio,
  ValuationSummary,
} from "../lib/types";

const PERIODS: { value: PerformancePeriod; label: string }[] = [
  { value: "MTD", label: "Mes (MTD)" },
  { value: "YTD", label: "Año (YTD)" },
  { value: "1Y", label: "12 meses" },
  { value: "INCEPTION", label: "Desde el inicio" },
];

interface PortfolioRow {
  portfolio: ScopedPortfolio;
  summary: ValuationSummary | null;
  perf: PerformanceMetrics | null;
}

async function optional<T>(request: Promise<T>): Promise<T | null> {
  try {
    return await request;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 422)) return null;
    throw e;
  }
}

export default function PortfolioManagerView() {
  const portfolios = usePortfolios();
  const list = portfolios.data?.items ?? [];

  const [period, setPeriod] = useState<PerformancePeriod>("YTD");
  const [focus, setFocus] = useState<string | null>(null);
  const [dateA, setDateA] = useState(daysAgoIso(90));
  const [dateB, setDateB] = useState(todayIso());

  const overview = useAsync(
    () =>
      Promise.all(
        list.map(
          async (portfolio): Promise<PortfolioRow> => ({
            portfolio,
            summary: await optional(apiRequest<ValuationSummary>(`/valuation/portfolio/${portfolio.id}/summary`)),
            perf: await optional(apiRequest<PerformanceMetrics>(`/performance/portfolio/${portfolio.id}?period=${period}`)),
          }),
        ),
      ),
    [list.map((p) => p.id).join(","), period],
  );

  const focusId = focus ?? list[0]?.id ?? null;
  const dateRangeValid = dateA < dateB;
  const comparison = useAsync(
    () =>
      focusId && dateRangeValid
        ? apiRequest<PortfolioComparison>(
            `/performance/portfolio/${focusId}/compare${toQuery({ date_a: dateA, date_b: dateB, top_n: 5 })}`,
          )
        : Promise.resolve(null),
    [focusId, dateA, dateB],
  );

  const rows = overview.data ?? [];
  const currencyOf = (r: PortfolioRow) => r.summary?.base_currency ?? r.portfolio.base_currency;

  const totals = useMemo(() => {
    const valued = rows.filter((r) => r.summary);
    const byCurrency = new Map<string, number>();
    for (const r of valued) {
      const c = currencyOf(r);
      byCurrency.set(c, (byCurrency.get(c) ?? 0) + toNumber(r.summary?.total_portfolio_value));
    }
    const withBenchmark = rows.filter((r) => r.perf?.excess_return_pct !== null && r.perf?.excess_return_pct !== undefined);
    const avgExcess =
      withBenchmark.length > 0
        ? withBenchmark.reduce((s, r) => s + toNumber(r.perf?.excess_return_pct), 0) / withBenchmark.length
        : null;
    return { valued: valued.length, byCurrency: [...byCurrency.entries()], avgExcess };
  }, [rows]);

  const twrBars = rows
    .filter((r) => r.perf && r.perf.twr_pct !== null)
    .map((r) => ({
      label: r.portfolio.portfolio_code,
      a: toNumber(r.perf?.twr_pct),
      b: toNumber(r.perf?.benchmark_return_pct),
    }));

  const allocationBars = (comparison.data?.allocation_shifts ?? []).map((s) => ({
    label: humanize(s.bucket),
    a: toNumber(s.weight_a_pct),
    b: toNumber(s.weight_b_pct),
  }));

  if (portfolios.loading) return <Loading />;
  if (portfolios.error) return <ErrorNote message={portfolios.error} />;
  if (list.length === 0) return <Empty>No hay portafolios disponibles.</Empty>;

  const cmp = comparison.data;

  return (
    <div>
      <PageHeader
        title="Administración de inversiones"
        subtitle="Analítica multi-portafolio, comparación de asignación y seguimiento contra benchmark."
        actions={
          <label className="text-xs text-slate-600">
            Periodo
            <select
              value={period}
              onChange={(e) => setPeriod(e.target.value as PerformancePeriod)}
              className="mt-1 block rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900"
            >
              {PERIODS.map((p) => (
                <option key={p.value} value={p.value}>{p.label}</option>
              ))}
            </select>
          </label>
        }
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <KPICard label="Portafolios valuados" value={`${totals.valued} / ${rows.length}`} />
        <KPICard
          label="Valor administrado"
          value={
            totals.byCurrency.length === 0 ? "—" : (
              <span className="flex flex-col text-lg">
                {totals.byCurrency.map(([currency, value]) => (
                  <CurrencyDisplay key={currency} value={value} currency={currency} />
                ))}
              </span>
            )
          }
          hint="Por moneda base (sin conversión)"
        />
        <KPICard
          label="Exceso vs. benchmark (promedio)"
          value={<PercentageDisplay value={totals.avgExcess} signed />}
          hint="Portafolios con benchmark disponible"
        />
      </div>

      <Panel title="Portafolios" className="mt-6">
        {overview.loading ? <Loading /> : overview.error ? <ErrorNote message={overview.error} /> : (
          <Table head={["Portafolio", "Estrategia", "Valor", "TWR", "Benchmark", "Exceso", "XIRR", "P&L absoluto"]}>
            {rows.map((r) => (
              <tr key={r.portfolio.id}>
                <td className={td}>
                  <span className="font-medium text-slate-900">{r.portfolio.portfolio_code}</span>
                  <span className="block text-xs text-slate-500">{r.portfolio.portfolio_name}</span>
                </td>
                <td className={td}>{humanize(r.portfolio.strategy)}</td>
                <td className={td}>
                  {r.summary ? <CurrencyDisplay value={r.summary.total_portfolio_value} currency={currencyOf(r)} /> : "—"}
                </td>
                <td className={td}><PercentageDisplay value={r.perf?.twr_pct ?? null} signed /></td>
                <td className={td}>
                  <PercentageDisplay value={r.perf?.benchmark_return_pct ?? null} signed />
                  {r.perf?.benchmark_id ? <span className="ml-1 text-xs text-slate-500">{r.perf.benchmark_id}</span> : null}
                </td>
                <td className={td}><PercentageDisplay value={r.perf?.excess_return_pct ?? null} signed /></td>
                <td className={td}><PercentageDisplay value={r.perf?.mwr_xirr_pct ?? null} signed /></td>
                <td className={td}>
                  {r.perf ? <CurrencyDisplay value={r.perf.absolute_pnl} currency={currencyOf(r)} signed /> : "—"}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>

      <Panel title={`TWR vs. benchmark · ${PERIODS.find((p) => p.value === period)?.label ?? period}`} className="mt-6">
        {overview.loading ? <Loading /> : twrBars.length === 0 ? (
          <Empty>No hay rendimientos calculables para el periodo seleccionado.</Empty>
        ) : (
          <PairedBars data={twrBars} nameA="TWR del portafolio" nameB="Benchmark" ariaLabel="TWR contra benchmark por portafolio" />
        )}
      </Panel>

      <Panel
        title="Comparación de asignación y contribuyentes"
        className="mt-6"
        actions={
          <div className="flex flex-wrap items-end gap-3">
            <PortfolioSelect portfolios={list} value={focusId} onChange={setFocus} showClient />
            <Field label="Fecha A">
              <input type="date" value={dateA} max={dateB} onChange={(e) => setDateA(e.target.value)} className={inputClass} />
            </Field>
            <Field label="Fecha B">
              <input type="date" value={dateB} min={dateA} max={todayIso()} onChange={(e) => setDateB(e.target.value)} className={inputClass} />
            </Field>
          </div>
        }
      >
        {!dateRangeValid ? <ErrorNote message="La fecha A debe ser anterior a la fecha B." /> : null}
        {comparison.loading ? <Loading /> : comparison.error ? (
          <ErrorNote message="No hay valuaciones suficientes para comparar las fechas seleccionadas." />
        ) : cmp ? (
          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-3">
              <KPICard
                label={`Valor al ${formatDate(cmp.date_a)}`}
                value={<CurrencyDisplay value={cmp.value_a} currency={cmp.base_currency} />}
              />
              <KPICard
                label={`Valor al ${formatDate(cmp.date_b)}`}
                value={<CurrencyDisplay value={cmp.value_b} currency={cmp.base_currency} />}
                hint={cmp.value_delta_pct === null ? undefined : `Variación ${toNumber(cmp.value_delta_pct).toFixed(2)}%`}
              />
              <KPICard
                label="P&L del periodo"
                value={<CurrencyDisplay value={cmp.absolute_pnl} currency={cmp.base_currency} signed />}
                hint="Excluye flujos externos"
              />
            </div>

            {allocationBars.length > 0 ? (
              <PairedBars
                data={allocationBars}
                nameA={`Peso al ${formatDate(cmp.date_a)}`}
                nameB={`Peso al ${formatDate(cmp.date_b)}`}
                ariaLabel="Comparación de la asignación por clase de activo entre dos fechas"
              />
            ) : null}

            <div className="grid gap-4 xl:grid-cols-2">
              <div>
                <h3 className="mb-2 text-sm font-semibold text-emerald-800">Principales contribuyentes</h3>
                {cmp.top_contributors.length === 0 ? <Empty>Sin datos.</Empty> : (
                  <Table head={["Instrumento", "Clase", "Contribución"]}>
                    {cmp.top_contributors.map((c) => (
                      <tr key={c.instrument_id}>
                        <td className={td}>
                          <span className="font-medium text-slate-900">{c.ticker}</span>
                          <span className="block text-xs text-slate-500">{c.name}</span>
                        </td>
                        <td className={td}>{humanize(c.asset_class)}</td>
                        <td className={td}><CurrencyDisplay value={c.contribution} currency={cmp.base_currency} signed /></td>
                      </tr>
                    ))}
                  </Table>
                )}
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-red-800">Principales detractores</h3>
                {cmp.top_detractors.length === 0 ? <Empty>Sin datos.</Empty> : (
                  <Table head={["Instrumento", "Clase", "Contribución"]}>
                    {cmp.top_detractors.map((c) => (
                      <tr key={c.instrument_id}>
                        <td className={td}>
                          <span className="font-medium text-slate-900">{c.ticker}</span>
                          <span className="block text-xs text-slate-500">{c.name}</span>
                        </td>
                        <td className={td}>{humanize(c.asset_class)}</td>
                        <td className={td}><CurrencyDisplay value={c.contribution} currency={cmp.base_currency} signed /></td>
                      </tr>
                    ))}
                  </Table>
                )}
              </div>
            </div>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
