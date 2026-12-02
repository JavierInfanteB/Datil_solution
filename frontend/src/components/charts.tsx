import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CHART_COLORS, formatCompactCurrency, formatCurrency, formatDate, formatPercent, toNumber } from "../lib/format";

export interface Slice {
  name: string;
  value: number;
}

/** Asset-allocation donut. Colours are set per data entry (`fill`). */
export function AllocationDonut({ data, currency }: { data: Slice[]; currency: string }) {
  const total = data.reduce((sum, s) => sum + s.value, 0);
  const colored = data.map((slice, index) => ({ ...slice, fill: CHART_COLORS[index % CHART_COLORS.length] }));
  return (
    <div role="img" aria-label="Distribución de activos por clase">
      <ResponsiveContainer width="100%" height={260}>
        <PieChart>
          <Pie data={colored} dataKey="value" nameKey="name" innerRadius={60} outerRadius={95} paddingAngle={2} />
          <Tooltip
            formatter={(value) => {
              const n = toNumber(value as number);
              const pct = total > 0 ? (n / total) * 100 : 0;
              return `${formatCurrency(n, currency)} (${formatPercent(pct, 1)})`;
            }}
          />
          <Legend verticalAlign="bottom" height={36} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

export interface SeriesPoint {
  date: string;
  value: number;
}

/** Portfolio value over time. */
export function PerformanceArea({ points, currency }: { points: SeriesPoint[]; currency: string }) {
  return (
    <div role="img" aria-label="Evolución histórica del valor del portafolio">
      <ResponsiveContainer width="100%" height={280}>
        <AreaChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id="valueFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#2563eb" stopOpacity={0.35} />
              <stop offset="95%" stopColor="#2563eb" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
          <XAxis dataKey="date" tickFormatter={(d) => formatDate(String(d))} tick={{ fontSize: 11 }} minTickGap={32} />
          <YAxis
            tickFormatter={(v) => formatCompactCurrency(v as number, currency)}
            tick={{ fontSize: 11 }}
            width={72}
            domain={["auto", "auto"]}
          />
          <Tooltip
            labelFormatter={(label) => formatDate(String(label))}
            formatter={(value) => [formatCurrency(value as number, currency), "Valor"]}
          />
          <Area type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2} fill="url(#valueFill)" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export interface PairPoint {
  label: string;
  a: number;
  b: number;
}

/** Side-by-side bars for two series (allocation comparison, TWR vs benchmark). Values are percentages. */
export function PairedBars({
  data,
  nameA,
  nameB,
  ariaLabel,
}: {
  data: PairPoint[];
  nameA: string;
  nameB: string;
  ariaLabel: string;
}) {
  return (
    <div role="img" aria-label={ariaLabel}>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} />
          <YAxis tickFormatter={(v) => `${v}%`} tick={{ fontSize: 11 }} width={48} />
          <Tooltip formatter={(value) => formatPercent(value as number, 2)} />
          <Legend />
          <Bar dataKey="a" name={nameA} fill="#2563eb" radius={[3, 3, 0, 0]} />
          <Bar dataKey="b" name={nameB} fill="#f59e0b" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
