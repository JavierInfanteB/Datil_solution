import { formatPercent, toNumber, type Numeric } from "../lib/format";

interface Props {
  /** Percent units (12.5 = 12.5%). `null` renders an em dash. */
  value: Numeric;
  digits?: number;
  /** Colour gains green and losses red, with a leading sign. */
  signed?: boolean;
  className?: string;
}

export default function PercentageDisplay({ value, digits = 2, signed = false, className = "" }: Props) {
  if (value === null || value === undefined) return <span className={`text-slate-400 ${className}`}>—</span>;
  const n = toNumber(value);
  const tone = signed ? (n > 0 ? "text-emerald-700" : n < 0 ? "text-red-700" : "text-slate-700") : "";
  return <span className={`tabular-nums ${tone} ${className}`}>{formatPercent(n, digits, signed)}</span>;
}
