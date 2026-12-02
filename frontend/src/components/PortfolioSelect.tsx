import { apiRequest } from "../lib/api";
import { useAsync } from "../lib/hooks";
import type { Page, ScopedPortfolio } from "../lib/types";

/** Portfolios visible to the signed-in user (the API scopes them by role). */
export function usePortfolios() {
  return useAsync(() => apiRequest<Page<ScopedPortfolio>>("/portal/portfolios?limit=200"), []);
}

interface Props {
  portfolios: ScopedPortfolio[];
  value: string | null;
  onChange: (id: string) => void;
  label?: string;
  showClient?: boolean;
}

export default function PortfolioSelect({ portfolios, value, onChange, label = "Portafolio", showClient = false }: Props) {
  return (
    <label className="text-xs text-slate-600">
      {label}
      <select
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block min-w-56 rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900"
      >
        <option value="">--- Seleccionar portafolio ---</option>
        {portfolios.map((p) => (
          <option key={p.id} value={p.id}>
            {p.portfolio_code} · {p.portfolio_name}
            {showClient ? ` (${p.client_name})` : ""}
          </option>
        ))}
      </select>
    </label>
  );
}
