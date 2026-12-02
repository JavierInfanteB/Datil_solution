/** Formatting helpers. The API serialises Decimal values as strings, so everything goes through `toNumber`. */

export type Numeric = string | number | null | undefined;

export function toNumber(value: Numeric): number {
  if (value === null || value === undefined) return 0;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : 0;
}

export function formatCurrency(value: Numeric, currency = "MXN", signed = false): string {
  const n = toNumber(value);
  try {
    return new Intl.NumberFormat("es-MX", {
      style: "currency",
      currency,
      signDisplay: signed ? "exceptZero" : "auto",
    }).format(n);
  } catch {
    return `${n.toFixed(2)} ${currency}`;
  }
}

export function formatCompactCurrency(value: Numeric, currency = "MXN"): string {
  try {
    return new Intl.NumberFormat("es-MX", {
      style: "currency",
      currency,
      notation: "compact",
      maximumFractionDigits: 1,
    }).format(toNumber(value));
  } catch {
    return String(toNumber(value));
  }
}

export function formatNumber(value: Numeric, digits = 2): string {
  return new Intl.NumberFormat("es-MX", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(toNumber(value));
}

/** Percentages coming from the API are already in percent units (12.5 = 12.5%). */
export function formatPercent(value: Numeric, digits = 2, signed = false): string {
  const n = toNumber(value);
  const text = new Intl.NumberFormat("es-MX", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(n);
  return `${text}%`;
}

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = DATE_ONLY.test(value) ? new Date(`${value}T00:00:00Z`) : new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("es-MX", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: DATE_ONLY.test(value) ? "UTC" : undefined,
  }).format(date);
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("es-MX", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export function daysAgoIso(days: number): string {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() - days);
  return date.toISOString().slice(0, 10);
}

export function humanize(code: string | null | undefined): string {
  if (!code) return "—";
  const text = code.replaceAll("_", " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Remaining time to a deadline as "3 h 12 min" (or "Vencido hace ..."). */
export function formatCountdown(dueIso: string, now: number): { text: string; overdue: boolean } {
  const diffMs = new Date(dueIso).getTime() - now;
  const overdue = diffMs < 0;
  const totalMinutes = Math.floor(Math.abs(diffMs) / 60_000);
  const days = Math.floor(totalMinutes / 1440);
  const hours = Math.floor((totalMinutes % 1440) / 60);
  const minutes = totalMinutes % 60;
  const body = days > 0 ? `${days} d ${hours} h` : `${hours} h ${minutes} min`;
  return { text: overdue ? `Vencido hace ${body}` : body, overdue };
}

export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/** Chart palette (colour-blind friendly). */
export const CHART_COLORS = [
  "#2563eb",
  "#16a34a",
  "#f59e0b",
  "#9333ea",
  "#0891b2",
  "#dc2626",
  "#64748b",
  "#db2777",
];
