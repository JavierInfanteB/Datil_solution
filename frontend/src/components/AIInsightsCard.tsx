import { Sparkles } from "lucide-react";
import { formatDateTime } from "../lib/format";
import type { InsightSource } from "../lib/types";
import { Badge, ErrorNote, Loading } from "./ui";

export interface InsightSection {
  heading: string;
  text?: string;
  items?: string[];
}

interface Props {
  title: string;
  loading: boolean;
  error: string | null;
  sections: InsightSection[];
  source?: InsightSource;
  model?: string | null;
  generatedAt?: string;
  disclaimer?: string;
}

/** Renders AI-generated narrative as plain text only (never HTML) and always labels its origin. */
export default function AIInsightsCard({
  title,
  loading,
  error,
  sections,
  source,
  model,
  generatedAt,
  disclaimer,
}: Props) {
  return (
    <section className="rounded-lg border border-violet-200 bg-violet-50/40 p-4" aria-label={title}>
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Sparkles className="h-4 w-4 text-violet-600" aria-hidden="true" />
          {title}
        </h2>
        {source ? (
          <Badge tone={source === "LLM" ? "blue" : "slate"}>
            {source === "LLM" ? `IA${model ? ` · ${model}` : ""}` : "Plantilla automática"}
          </Badge>
        ) : null}
      </header>
      {loading ? <Loading label="Generando análisis…" /> : null}
      {error ? <ErrorNote message={error} /> : null}
      {!loading && !error ? (
        <div className="space-y-3">
          {sections.map((section) => (
            <div key={section.heading}>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{section.heading}</h3>
              {section.text ? <p className="mt-1 text-sm leading-relaxed text-slate-800">{section.text}</p> : null}
              {section.items && section.items.length > 0 ? (
                <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-800">
                  {section.items.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ))}
          {generatedAt ? <p className="text-xs text-slate-500">Generado: {formatDateTime(generatedAt)}</p> : null}
          {disclaimer ? <p className="text-xs italic text-slate-500">{disclaimer}</p> : null}
        </div>
      ) : null}
    </section>
  );
}
