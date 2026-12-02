import { formatCurrency, toNumber, type Numeric } from "../lib/format";

interface Props {
  value: Numeric;
  currency?: string;
  /** Show a leading + for gains and colour the value (P&L style). */
  signed?: boolean;
  className?: string;
}

export default function CurrencyDisplay({ value, currency = "MXN", signed = false, className = "" }: Props) {
  const n = toNumber(value);
  const tone = signed ? (n > 0 ? "text-emerald-700" : n < 0 ? "text-red-700" : "text-slate-700") : "";
  return <span className={`tabular-nums ${tone} ${className}`}>{formatCurrency(n, currency, signed)}</span>;
}
