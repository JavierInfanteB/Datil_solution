import { useCallback, useRef, useState, type DragEvent } from "react";
import { FileUp, Play, RefreshCw, Upload } from "lucide-react";
import AlertModal from "../components/AlertModal";
import KPICard from "../components/KPICard";
import PortfolioSelect, { usePortfolios } from "../components/PortfolioSelect";
import {
  Badge,
  Button,
  Empty,
  ErrorNote,
  Field,
  inputClass,
  Loading,
  PageHeader,
  Panel,
  StatusBadge,
  Table,
  td,
} from "../components/ui";
import { ApiError, apiRequest, apiUpload, errorMessage, toQuery } from "../lib/api";
import { formatDateTime, humanize, todayIso } from "../lib/format";
import { useAsync } from "../lib/hooks";
import type {
  IngestionBatch,
  IngestionBatchDetail,
  IngestionBatchType,
  Page,
  ReconciliationRun,
  ValuationSummary,
} from "../lib/types";

const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
const PREVIEW_ROWS = 5;

const KINDS: { type: IngestionBatchType; label: string; path: string; columns: string }[] = [
  {
    type: "TRANSACTIONS",
    label: "Transacciones",
    path: "/ingestion/transactions",
    columns: "portfolio_id, transaction_type, ticker, quantity, price, gross_amount, commission, tax, currency, trade_date",
  },
  {
    type: "MARKET_PRICES",
    label: "Precios de mercado",
    path: "/ingestion/market-prices",
    columns: "ticker, price_date, close_price, currency, source",
  },
  {
    type: "EXCHANGE_RATES",
    label: "Tipos de cambio",
    path: "/ingestion/exchange-rates",
    columns: "base_currency, quote_currency, rate_date, rate, source",
  },
];

/** Minimal RFC 4180 line parser (quoted fields, doubled quotes). Preview only; the server re-validates. */
function parseCsvLine(line: string): string[] {
  const cells: string[] = [];
  let current = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        current += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else current += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      cells.push(current);
      current = "";
    } else current += ch;
  }
  cells.push(current);
  return cells.map((c) => c.trim());
}

interface Preview {
  headers: string[];
  rows: string[][];
  totalRows: number;
  problem: string | null;
}

async function buildPreview(file: File): Promise<Preview> {
  const text = await file.text();
  const name = file.name.toLowerCase();
  if (name.endsWith(".json")) {
    try {
      const parsed: unknown = JSON.parse(text);
      const rows = Array.isArray(parsed)
        ? parsed
        : parsed && typeof parsed === "object" && Array.isArray((parsed as { rows?: unknown }).rows)
          ? (parsed as { rows: unknown[] }).rows
          : null;
      if (!rows || rows.length === 0) {
        return { headers: [], rows: [], totalRows: 0, problem: "El JSON debe ser una lista de filas o { \"rows\": [...] }." };
      }
      const objects = rows.filter((r): r is Record<string, unknown> => typeof r === "object" && r !== null);
      const headers = [...new Set(objects.flatMap((r) => Object.keys(r)))];
      return {
        headers,
        rows: objects.slice(0, PREVIEW_ROWS).map((r) => headers.map((h) => String(r[h] ?? ""))),
        totalRows: rows.length,
        problem: objects.length !== rows.length ? "Algunas filas no son objetos." : null,
      };
    } catch {
      return { headers: [], rows: [], totalRows: 0, problem: "El archivo JSON no es válido." };
    }
  }
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== "");
  if (lines.length < 2) {
    return { headers: [], rows: [], totalRows: 0, problem: "El CSV necesita encabezados y al menos una fila." };
  }
  const headers = parseCsvLine(lines[0]);
  const body = lines.slice(1);
  const ragged = body.slice(0, 200).some((l) => parseCsvLine(l).length !== headers.length);
  return {
    headers,
    rows: body.slice(0, PREVIEW_ROWS).map(parseCsvLine),
    totalRows: body.length,
    problem: ragged ? "Hay filas con distinto número de columnas que el encabezado." : null,
  };
}

function UploadCard({ kind, onDone }: { kind: (typeof KINDS)[number]; onDone: () => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestionBatchDetail | null>(null);

  const choose = useCallback(async (candidate: File | undefined) => {
    setResult(null);
    setError(null);
    setPreview(null);
    setFile(null);
    if (!candidate) return;
    const lower = candidate.name.toLowerCase();
    if (!lower.endsWith(".csv") && !lower.endsWith(".json")) {
      setError("Solo se admiten archivos .csv o .json.");
      return;
    }
    if (candidate.size > MAX_UPLOAD_BYTES) {
      setError("El archivo excede el máximo de 5 MB.");
      return;
    }
    setFile(candidate);
    setPreview(await buildPreview(candidate));
  }, []);

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void choose(event.dataTransfer.files[0]);
  }

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await apiUpload<IngestionBatchDetail>(kind.path, file));
      onDone();
    } catch (e) {
      // A rejected batch answers 422 with the stored batch (row-level errors) in the body.
      if (e instanceof ApiError && e.status === 422 && e.data && typeof e.data === "object" && "errors" in e.data) {
        setResult(e.data as IngestionBatchDetail);
        onDone();
      } else if (e instanceof ApiError && e.status === 409) {
        setError("Este archivo ya fue procesado anteriormente (idempotencia).");
      } else {
        setError(errorMessage(e));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title={kind.label}>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex flex-col items-center justify-center rounded-md border-2 border-dashed px-4 py-6 text-center ${
          dragging ? "border-brand-500 bg-brand-50" : "border-slate-300 bg-slate-50"
        }`}
      >
        <FileUp className="h-6 w-6 text-slate-400" aria-hidden="true" />
        <p className="mt-2 text-sm text-slate-700">Arrastre un archivo aquí o</p>
        <Button variant="secondary" className="mt-2" onClick={() => inputRef.current?.click()}>
          Seleccionar archivo
        </Button>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.json,text/csv,application/json"
          className="sr-only"
          aria-label={`Archivo de ${kind.label}`}
          onChange={(e) => {
            void choose(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <p className="mt-2 text-xs text-slate-500">CSV o JSON · máx. 5 MB</p>
        <p className="mt-1 text-xs text-slate-400">Columnas: {kind.columns}</p>
      </div>

      {file ? <p className="mt-3 text-sm text-slate-700">Archivo: <span className="font-medium">{file.name}</span></p> : null}

      {preview ? (
        <div className="mt-3">
          {preview.problem ? <ErrorNote message={preview.problem} /> : null}
          {preview.rows.length > 0 ? (
            <>
              <p className="mb-1 text-xs text-slate-500">
                Vista previa ({preview.rows.length} de {preview.totalRows} filas) · la validación definitiva la realiza el servidor
              </p>
              <Table head={preview.headers}>
                {preview.rows.map((row, i) => (
                  <tr key={i}>
                    {row.map((cell, j) => (
                      <td key={j} className={`${td} max-w-40 truncate`} title={cell}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </Table>
            </>
          ) : null}
        </div>
      ) : null}

      {error ? <div className="mt-3"><ErrorNote message={error} /></div> : null}

      {result ? (
        <div className="mt-3 rounded-md border border-slate-200 p-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge value={result.status} />
            <span>
              {result.accepted_rows} aceptadas · {result.rejected_rows} rechazadas · {result.duplicate_rows} duplicadas de{" "}
              {result.total_rows}
            </span>
          </div>
          {result.errors.length > 0 ? (
            <ul className="mt-2 max-h-40 list-disc space-y-1 overflow-y-auto pl-5 text-xs text-red-800">
              {result.errors.slice(0, 50).map((err, i) => (
                <li key={i}>
                  Fila {err.row}
                  {err.field ? ` · ${err.field}` : ""}: {err.message}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <div className="mt-3 flex justify-end">
        <Button onClick={() => void submit()} disabled={!file || busy || (preview?.rows.length ?? 0) === 0}>
          <Upload className="h-4 w-4" aria-hidden="true" />
          {busy ? "Procesando…" : "Procesar archivo"}
        </Button>
      </div>
    </Panel>
  );
}

export default function OperationsConsole() {
  const portfolios = usePortfolios();
  const [typeFilter, setTypeFilter] = useState<IngestionBatchType | "">("");
  const batches = useAsync(
    () => apiRequest<Page<IngestionBatch>>(`/ingestion/batches${toQuery({ batch_type: typeFilter, limit: 25 })}`),
    [typeFilter],
  );

  const [valuationPortfolio, setValuationPortfolio] = useState<string | null>(null);
  const [cutOff, setCutOff] = useState(todayIso());
  const [valuationBusy, setValuationBusy] = useState(false);
  const [valuationResult, setValuationResult] = useState<ValuationSummary | null>(null);
  const [valuationError, setValuationError] = useState<string | null>(null);

  const [reconPortfolio, setReconPortfolio] = useState<string>("");
  const [reconBusy, setReconBusy] = useState(false);
  const [reconResult, setReconResult] = useState<ReconciliationRun | null>(null);
  const [reconError, setReconError] = useState<string | null>(null);

  const [detail, setDetail] = useState<IngestionBatchDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  const list = portfolios.data?.items ?? [];
  const selectedValuation = valuationPortfolio ?? list[0]?.id ?? null;

  async function runValuation() {
    if (!selectedValuation) return;
    setValuationBusy(true);
    setValuationError(null);
    setValuationResult(null);
    try {
      setValuationResult(
        await apiRequest<ValuationSummary>("/valuation/run", {
          method: "POST",
          body: JSON.stringify({ portfolio_id: selectedValuation, cut_off_date: cutOff }),
        }),
      );
    } catch (e) {
      setValuationError(
        e instanceof ApiError && e.status === 409
          ? "Ya existe una valuación para este portafolio, fecha de corte y versión de metodología."
          : errorMessage(e),
      );
    } finally {
      setValuationBusy(false);
    }
  }

  async function runReconciliation() {
    setReconBusy(true);
    setReconError(null);
    setReconResult(null);
    try {
      setReconResult(
        await apiRequest<ReconciliationRun>("/reconciliation/run", {
          method: "POST",
          body: JSON.stringify(reconPortfolio ? { portfolio_id: reconPortfolio } : {}),
        }),
      );
    } catch (e) {
      setReconError(errorMessage(e));
    } finally {
      setReconBusy(false);
    }
  }

  async function openBatch(id: string) {
    setDetailError(null);
    try {
      setDetail(await apiRequest<IngestionBatchDetail>(`/ingestion/batches/${id}`));
    } catch (e) {
      setDetailError(errorMessage(e));
    }
  }

  const totals = (batches.data?.items ?? []).reduce(
    (acc, b) => ({
      processed: acc.processed + (b.status === "PROCESSED" ? 1 : 0),
      failed: acc.failed + (b.status === "FAILED" ? 1 : 0),
      rejected: acc.rejected + b.rejected_rows,
    }),
    { processed: 0, failed: 0, rejected: 0 },
  );

  return (
    <div>
      <PageHeader
        title="Consola de operaciones"
        subtitle="Ingesta de datos, ejecución de valuaciones y conciliación de posiciones."
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <KPICard label="Lotes procesados" value={totals.processed} hint="Últimos 25 lotes" />
        <KPICard label="Lotes fallidos" value={totals.failed} />
        <KPICard label="Filas rechazadas" value={totals.rejected} />
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-3">
        {KINDS.map((kind) => (
          <UploadCard key={kind.type} kind={kind} onDone={batches.reload} />
        ))}
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-2">
        <Panel title="Ejecutar valuación">
          {portfolios.loading ? <Loading /> : list.length === 0 ? <Empty>No hay portafolios.</Empty> : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-end gap-3">
                <PortfolioSelect portfolios={list} value={selectedValuation} onChange={setValuationPortfolio} showClient />
                <Field label="Fecha de corte">
                  <input
                    type="date"
                    value={cutOff}
                    max={todayIso()}
                    min="2000-01-01"
                    onChange={(e) => setCutOff(e.target.value)}
                    className={inputClass}
                  />
                </Field>
                <Button onClick={() => void runValuation()} disabled={valuationBusy || !cutOff}>
                  <Play className="h-4 w-4" aria-hidden="true" />
                  {valuationBusy ? "Valuando…" : "Ejecutar"}
                </Button>
              </div>
              {valuationError ? <ErrorNote message={valuationError} /> : null}
              {valuationResult ? (
                <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
                  Valuación creada al {valuationResult.cut_off_date}: {valuationResult.total_portfolio_value}{" "}
                  {valuationResult.base_currency} · metodología {valuationResult.methodology_version}
                </p>
              ) : null}
            </div>
          )}
        </Panel>

        <Panel title="Conciliación de posiciones">
          <div className="space-y-3">
            <div className="flex flex-wrap items-end gap-3">
              <label className="text-xs text-slate-600">
                Alcance
                <select
                  value={reconPortfolio}
                  onChange={(e) => setReconPortfolio(e.target.value)}
                  className="mt-1 block min-w-56 rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900"
                >
                  <option value="">Todos los portafolios</option>
                  {list.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.portfolio_code} · {p.portfolio_name}
                    </option>
                  ))}
                </select>
              </label>
              <Button onClick={() => void runReconciliation()} disabled={reconBusy}>
                <RefreshCw className={`h-4 w-4 ${reconBusy ? "animate-spin" : ""}`} aria-hidden="true" />
                {reconBusy ? "Conciliando…" : "Conciliar"}
              </Button>
            </div>
            {reconError ? <ErrorNote message={reconError} /> : null}
            {reconResult ? (
              <div className="space-y-2 text-sm">
                <p className="text-slate-700">
                  {reconResult.portfolios_checked} portafolios · {reconResult.positions_checked} posiciones revisadas ·{" "}
                  <span className="text-emerald-700">{reconResult.matched_positions} conciliadas</span> ·{" "}
                  <span className={reconResult.exception_count > 0 ? "text-red-700" : "text-slate-700"}>
                    {reconResult.exception_count} excepciones
                  </span>
                </p>
                <p className="text-xs text-slate-500">
                  Alertas: {reconResult.alerts_created} creadas, {reconResult.alerts_updated} actualizadas,{" "}
                  {reconResult.alerts_resolved} resueltas
                </p>
                {reconResult.exceptions.length > 0 ? (
                  <Table head={["Ticker", "Tipo", "Severidad", "Esperado", "Registrado", "Detalle"]}>
                    {reconResult.exceptions.map((ex, i) => (
                      <tr key={i}>
                        <td className={td}>{ex.ticker}</td>
                        <td className={td}>{humanize(ex.kind)}</td>
                        <td className={td}><StatusBadge value={ex.severity} /></td>
                        <td className={`${td} tabular-nums`}>{ex.expected_quantity}</td>
                        <td className={`${td} tabular-nums`}>{ex.stored_quantity}</td>
                        <td className={`${td} max-w-64 truncate`} title={ex.message}>{ex.message}</td>
                      </tr>
                    ))}
                  </Table>
                ) : null}
              </div>
            ) : null}
          </div>
        </Panel>
      </div>

      <Panel
        title="Historial de lotes"
        className="mt-6"
        actions={
          <label className="text-xs text-slate-600">
            <span className="sr-only">Tipo de lote</span>
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as IngestionBatchType | "")}
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900"
            >
              <option value="">Todos los tipos</option>
              {KINDS.map((k) => (
                <option key={k.type} value={k.type}>
                  {k.label}
                </option>
              ))}
            </select>
          </label>
        }
      >
        {detailError ? <ErrorNote message={detailError} /> : null}
        {batches.loading ? <Loading /> : batches.error ? <ErrorNote message={batches.error} /> : (batches.data?.items.length ?? 0) === 0 ? (
          <Empty>Aún no hay lotes cargados.</Empty>
        ) : (
          <Table head={["Fecha", "Tipo", "Formato", "Estatus", "Total", "Aceptadas", "Rechazadas", "Duplicadas", ""]}>
            {batches.data?.items.map((b) => (
              <tr key={b.id}>
                <td className={td}>{formatDateTime(b.created_at)}</td>
                <td className={td}>{humanize(b.batch_type)}</td>
                <td className={td}><Badge>{b.source_format}</Badge></td>
                <td className={td}><StatusBadge value={b.status} /></td>
                <td className={`${td} tabular-nums`}>{b.total_rows}</td>
                <td className={`${td} tabular-nums`}>{b.accepted_rows}</td>
                <td className={`${td} tabular-nums`}>{b.rejected_rows}</td>
                <td className={`${td} tabular-nums`}>{b.duplicate_rows}</td>
                <td className={td}>
                  <Button variant="secondary" onClick={() => void openBatch(b.id)}>
                    Detalle
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>

      <AlertModal
        open={detail !== null}
        onClose={() => setDetail(null)}
        title={detail ? `Lote ${humanize(detail.batch_type)}` : "Lote"}
        size="lg"
        footer={<Button variant="secondary" onClick={() => setDetail(null)}>Cerrar</Button>}
      >
        {detail ? (
          <div className="space-y-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge value={detail.status} />
              <span className="text-slate-600">{formatDateTime(detail.created_at)}</span>
            </div>
            <p className="break-all text-xs text-slate-500">Hash: {detail.file_hash}</p>
            {detail.errors.length === 0 ? (
              <p className="text-slate-700">Sin errores de validación.</p>
            ) : (
              <ul className="max-h-72 list-disc space-y-1 overflow-y-auto pl-5 text-xs text-red-800">
                {detail.errors.map((err, i) => (
                  <li key={i}>
                    Fila {err.row}
                    {err.field ? ` · ${err.field}` : ""}: {err.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : null}
      </AlertModal>
    </div>
  );
}
