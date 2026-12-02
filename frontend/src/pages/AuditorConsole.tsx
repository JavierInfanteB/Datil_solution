import { useMemo, useState } from "react";
import { Download, Search } from "lucide-react";
import AlertModal from "../components/AlertModal";
import { Badge, Button, Empty, ErrorNote, Field, inputClass, Loading, PageHeader, Panel, StatusBadge, Table, td } from "../components/ui";
import { apiDownload, apiRequest, errorMessage, toQuery } from "../lib/api";
import { downloadBlob, formatDateTime, humanize } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type { AuditLog, Page } from "../lib/types";
import { ALL_ROLES } from "../lib/roles";

const ACTIONS = ["CREATE", "UPDATE", "DELETE", "VALUATION_RUN", "SUITABILITY_OVERRIDE", "BATCH_INGEST", "LOGIN", "EXPORT"];
const PAGE_SIZE = 50;
const ENTITY_PATTERN = /^[A-Za-z0-9_]{1,100}$/;

interface Filters {
  entity_name: string;
  entity_id: string;
  actor_role: string;
  action: string;
  status: string;
  date_from: string;
  date_to: string;
}

const EMPTY_FILTERS: Filters = {
  entity_name: "",
  entity_id: "",
  actor_role: "",
  action: "",
  status: "",
  date_from: "",
  date_to: "",
};

/** Date inputs are local calendar days; send inclusive UTC bounds. */
function toQueryParams(f: Filters) {
  return {
    entity_name: f.entity_name.trim(),
    entity_id: f.entity_id.trim(),
    actor_role: f.actor_role,
    action: f.action,
    status: f.status,
    date_from: f.date_from ? `${f.date_from}T00:00:00Z` : "",
    date_to: f.date_to ? `${f.date_to}T23:59:59Z` : "",
  };
}

type DiffKind = "added" | "removed" | "changed" | "same";

interface DiffRow {
  key: string;
  kind: DiffKind;
  before: string;
  after: string;
}

function show(value: unknown): string {
  if (value === undefined) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** Field-level diff of two JSON objects (top level; nested values are compared as JSON). */
function diffPayloads(before: Record<string, unknown> | null, after: Record<string, unknown> | null): DiffRow[] {
  const b = before ?? {};
  const a = after ?? {};
  const keys = [...new Set([...Object.keys(b), ...Object.keys(a)])].sort();
  return keys.map((key) => {
    const inB = key in b;
    const inA = key in a;
    const kind: DiffKind = !inB ? "added" : !inA ? "removed" : JSON.stringify(b[key]) === JSON.stringify(a[key]) ? "same" : "changed";
    return { key, kind, before: show(b[key]), after: show(a[key]) };
  });
}

const DIFF_STYLE: Record<DiffKind, string> = {
  added: "bg-emerald-50",
  removed: "bg-red-50",
  changed: "bg-amber-50",
  same: "",
};

function DiffInspector({ entry }: { entry: AuditLog }) {
  const [showSame, setShowSame] = useState(false);
  const rows = useMemo(() => diffPayloads(entry.before_payload, entry.after_payload), [entry]);
  const visible = showSame ? rows : rows.filter((r) => r.kind !== "same");
  return (
    <div className="space-y-4 text-sm">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
        <div><dt className="text-xs text-slate-500">Fecha</dt><dd>{formatDateTime(entry.timestamp)}</dd></div>
        <div><dt className="text-xs text-slate-500">Acción</dt><dd>{humanize(entry.action)}</dd></div>
        <div><dt className="text-xs text-slate-500">Estatus</dt><dd><StatusBadge value={entry.status} /></dd></div>
        <div><dt className="text-xs text-slate-500">Entidad</dt><dd>{entry.entity_name}</dd></div>
        <div><dt className="text-xs text-slate-500">ID de entidad</dt><dd className="break-all">{entry.entity_id ?? "—"}</dd></div>
        <div><dt className="text-xs text-slate-500">Rol del actor</dt><dd>{entry.actor_role ? humanize(entry.actor_role) : "Sistema"}</dd></div>
        <div><dt className="text-xs text-slate-500">Actor</dt><dd className="break-all">{entry.actor_id ?? "—"}</dd></div>
        <div><dt className="text-xs text-slate-500">IP</dt><dd>{entry.ip_address ?? "—"}</dd></div>
      </dl>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">Cambios (antes / después)</h3>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input type="checkbox" checked={showSame} onChange={(e) => setShowSame(e.target.checked)} />
            Mostrar campos sin cambios
          </label>
        </div>
        {visible.length === 0 ? (
          <Empty>Este evento no registra cambios de estado.</Empty>
        ) : (
          <Table head={["Campo", "Antes", "Después"]}>
            {visible.map((row) => (
              <tr key={row.key} className={DIFF_STYLE[row.kind]}>
                <td className={`${td} font-mono text-xs font-medium`}>{row.key}</td>
                <td className="px-3 py-2 font-mono text-xs text-red-800"><span className="break-all">{row.before || "—"}</span></td>
                <td className="px-3 py-2 font-mono text-xs text-emerald-800"><span className="break-all">{row.after || "—"}</span></td>
              </tr>
            ))}
          </Table>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">JSON · antes</h3>
          <pre className="max-h-64 overflow-auto rounded-md bg-slate-50 p-3 text-xs">{JSON.stringify(entry.before_payload, null, 2) ?? "null"}</pre>
        </div>
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">JSON · después</h3>
          <pre className="max-h-64 overflow-auto rounded-md bg-slate-50 p-3 text-xs">{JSON.stringify(entry.after_payload, null, 2) ?? "null"}</pre>
        </div>
      </div>

      {entry.calculation_inputs_snapshot ? (
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Insumos del cálculo</h3>
          <pre className="max-h-64 overflow-auto rounded-md bg-slate-50 p-3 text-xs">
            {JSON.stringify(entry.calculation_inputs_snapshot, null, 2)}
          </pre>
        </div>
      ) : null}
    </div>
  );
}

export default function AuditorConsole() {
  const [draft, setDraft] = useState<Filters>(EMPTY_FILTERS);
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<AuditLog | null>(null);
  const [exporting, setExporting] = useState<"csv" | "json" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const logs = useAsync(
    () =>
      apiRequest<Page<AuditLog>>(`/audit-logs${toQuery({ ...toQueryParams(applied), limit: PAGE_SIZE, offset })}`),
    [applied, offset],
  );

  function apply() {
    if (draft.entity_name.trim() && !ENTITY_PATTERN.test(draft.entity_name.trim())) {
      setFormError("La entidad solo admite letras, números y guion bajo.");
      return;
    }
    if (draft.date_from && draft.date_to && draft.date_from > draft.date_to) {
      setFormError("La fecha inicial no puede ser posterior a la final.");
      return;
    }
    setFormError(null);
    setOffset(0);
    setApplied(draft);
  }

  function reset() {
    setFormError(null);
    setDraft(EMPTY_FILTERS);
    setApplied(EMPTY_FILTERS);
    setOffset(0);
  }

  async function exportLogs(format: "csv" | "json") {
    setExporting(format);
    setExportError(null);
    try {
      const { blob, filename } = await apiDownload(`/audit-logs/export${toQuery({ ...toQueryParams(applied), format })}`);
      downloadBlob(blob, filename);
      logs.reload(); // the export itself is audited
    } catch (e) {
      setExportError(errorMessage(e));
    } finally {
      setExporting(null);
    }
  }

  const page = logs.data;
  const total = page?.total ?? 0;
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + PAGE_SIZE, total);

  return (
    <div>
      <PageHeader
        title="Consola de auditoría"
        subtitle="Bitácora inmutable de eventos del sistema. Acceso de solo lectura."
        actions={
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => void exportLogs("csv")} disabled={exporting !== null}>
              <Download className="h-4 w-4" aria-hidden="true" />
              {exporting === "csv" ? "Exportando…" : "Exportar CSV"}
            </Button>
            <Button variant="secondary" onClick={() => void exportLogs("json")} disabled={exporting !== null}>
              <Download className="h-4 w-4" aria-hidden="true" />
              {exporting === "json" ? "Exportando…" : "Exportar JSON"}
            </Button>
          </div>
        }
      />

      <Panel title="Filtros">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            apply();
          }}
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
        >
          <Field label="Entidad">
            <input
              value={draft.entity_name}
              maxLength={100}
              placeholder="Alert, Portfolio, User…"
              onChange={(e) => setDraft({ ...draft, entity_name: e.target.value })}
              className={inputClass}
            />
          </Field>
          <Field label="ID de entidad">
            <input value={draft.entity_id} maxLength={100} onChange={(e) => setDraft({ ...draft, entity_id: e.target.value })} className={inputClass} />
          </Field>
          <Field label="Rol del actor">
            <select value={draft.actor_role} onChange={(e) => setDraft({ ...draft, actor_role: e.target.value })} className={inputClass}>
              <option value="">Todos</option>
              {ALL_ROLES.map((r) => <option key={r} value={r}>{humanize(r)}</option>)}
            </select>
          </Field>
          <Field label="Acción">
            <select value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })} className={inputClass}>
              <option value="">Todas</option>
              {ACTIONS.map((a) => <option key={a} value={a}>{humanize(a)}</option>)}
            </select>
          </Field>
          <Field label="Estatus">
            <select value={draft.status} onChange={(e) => setDraft({ ...draft, status: e.target.value })} className={inputClass}>
              <option value="">Todos</option>
              <option value="SUCCESS">Exitoso</option>
              <option value="FAILED">Fallido</option>
            </select>
          </Field>
          <Field label="Desde">
            <input type="date" value={draft.date_from} onChange={(e) => setDraft({ ...draft, date_from: e.target.value })} className={inputClass} />
          </Field>
          <Field label="Hasta">
            <input type="date" value={draft.date_to} onChange={(e) => setDraft({ ...draft, date_to: e.target.value })} className={inputClass} />
          </Field>
          <div className="flex items-end gap-2">
            <Button type="submit">
              <Search className="h-4 w-4" aria-hidden="true" />
              Buscar
            </Button>
            <Button variant="secondary" onClick={reset}>Limpiar</Button>
          </div>
        </form>
        {formError ? <div className="mt-3"><ErrorNote message={formError} /></div> : null}
      </Panel>

      {exportError ? <div className="mt-4"><ErrorNote message={exportError} /></div> : null}

      <Panel
        title="Eventos"
        className="mt-6"
        actions={<span className="text-xs text-slate-500">{total === 0 ? "Sin resultados" : `${from}–${to} de ${total}`}</span>}
      >
        {logs.loading ? <Loading /> : logs.error ? <ErrorNote message={logs.error} /> : (page?.items.length ?? 0) === 0 ? (
          <Empty>No se encontraron eventos con los filtros seleccionados.</Empty>
        ) : (
          <>
            <Table head={["Fecha", "Acción", "Entidad", "ID", "Actor", "Estatus", ""]}>
              {page?.items.map((entry) => (
                <tr key={entry.id}>
                  <td className={td}>{formatDateTime(entry.timestamp)}</td>
                  <td className={td}><Badge tone="blue">{humanize(entry.action)}</Badge></td>
                  <td className={td}>{entry.entity_name}</td>
                  <td className={`${td} max-w-40 truncate font-mono text-xs`} title={entry.entity_id ?? ""}>{entry.entity_id ?? "—"}</td>
                  <td className={td}>{entry.actor_role ? humanize(entry.actor_role) : "Sistema"}</td>
                  <td className={td}><StatusBadge value={entry.status} /></td>
                  <td className={td}><Button variant="secondary" onClick={() => setSelected(entry)}>Inspeccionar</Button></td>
                </tr>
              ))}
            </Table>
            <div className="mt-4 flex justify-between">
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
                Anterior
              </Button>
              <Button variant="secondary" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>
                Siguiente
              </Button>
            </div>
          </>
        )}
      </Panel>

      <AlertModal
        open={selected !== null}
        onClose={() => setSelected(null)}
        title="Detalle del evento de auditoría"
        size="xl"
        footer={<Button variant="secondary" onClick={() => setSelected(null)}>Cerrar</Button>}
      >
        {selected ? <DiffInspector entry={selected} /> : null}
      </AlertModal>
    </div>
  );
}
