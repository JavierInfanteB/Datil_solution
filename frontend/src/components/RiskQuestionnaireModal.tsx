import { useState, type FormEvent } from "react";
import AlertModal from "./AlertModal";
import { Badge, Button, ErrorNote, Field, inputClass } from "./ui";
import { apiRequest, errorMessage } from "../lib/api";
import { humanize } from "../lib/format";
import type { AssetClass, RiskProfileCreated } from "../lib/types";

const LIKERT = [1, 2, 3, 4, 5] as const;

const QUESTIONS: { key: string; label: string; low: string; high: string }[] = [
  { key: "investment_objective", label: "Objetivo de inversión", low: "Preservar capital", high: "Maximizar crecimiento" },
  { key: "loss_tolerance", label: "Tolerancia a pérdidas", low: "Ninguna", high: "Alta" },
  { key: "market_drop_reaction", label: "Reacción ante una caída del 20 %", low: "Vendería todo", high: "Compraría más" },
  { key: "income_stability", label: "Estabilidad de ingresos", low: "Muy inestable", high: "Muy estable" },
  { key: "investment_experience", label: "Experiencia invirtiendo", low: "Ninguna", high: "Amplia" },
];

const RESTRICTABLE: AssetClass[] = ["DERIVATIVE", "EQUITY", "MUTUAL_FUND", "ETF"];

interface Props {
  clientId: string | null;
  clientName: string;
  onClose: () => void;
  onSaved: () => void;
}

/** Risk questionnaire launcher (RF-05). The server scores the answers and applies the prudential caps. */
export default function RiskQuestionnaireModal({ clientId, clientName, onClose, onSaved }: Props) {
  const [answers, setAnswers] = useState<Record<string, number>>(
    Object.fromEntries(QUESTIONS.map((q) => [q.key, 3])),
  );
  const [horizon, setHorizon] = useState(5);
  const [liquidity, setLiquidity] = useState("MEDIUM");
  const [knowledge, setKnowledge] = useState("INTERMEDIATE");
  const [esg, setEsg] = useState(false);
  const [restricted, setRestricted] = useState<AssetClass[]>([]);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RiskProfileCreated | null>(null);

  function close() {
    if (result) onSaved();
    setResult(null);
    setError(null);
    setConsent(false);
    onClose();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!clientId) return;
    setBusy(true);
    setError(null);
    try {
      const created = await apiRequest<RiskProfileCreated>(`/clients/${clientId}/risk-profile`, {
        method: "POST",
        body: JSON.stringify({
          questionnaire: {
            ...answers,
            investment_horizon_years: horizon,
            liquidity_need: liquidity,
            knowledge_level: knowledge,
          },
          esg_preference: esg,
          restricted_asset_classes: restricted,
          consent_signed: consent,
          consent_signed_at: new Date().toISOString(),
        }),
      });
      setResult(created);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function toggleRestricted(item: AssetClass) {
    setRestricted((current) => (current.includes(item) ? current.filter((c) => c !== item) : [...current, item]));
  }

  return (
    <AlertModal open={clientId !== null} onClose={close} title={`Cuestionario de perfil de riesgo · ${clientName}`} size="lg">
      {result ? (
        <div className="space-y-3 text-sm">
          <p className="text-slate-700">Perfil registrado correctamente.</p>
          <p>
            Categoría asignada: <Badge tone="blue">{humanize(result.profile.profile_category)}</Badge>{" "}
            <span className="text-slate-500">(puntaje {result.scoring.risk_score})</span>
          </p>
          {result.scoring.caps_applied.length > 0 ? (
            <div>
              <p className="font-medium text-slate-800">Límites prudenciales aplicados</p>
              <ul className="list-disc pl-5 text-slate-700">
                {result.scoring.caps_applied.map((cap) => (
                  <li key={cap}>{cap}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <div className="flex justify-end">
            <Button onClick={close}>Listo</Button>
          </div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-5">
          {QUESTIONS.map((q) => (
            <fieldset key={q.key}>
              <legend className="text-sm font-medium text-slate-800">{q.label}</legend>
              <div className="mt-2 flex items-center gap-3">
                <span className="w-32 text-xs text-slate-500">{q.low}</span>
                <div className="flex gap-3">
                  {LIKERT.map((n) => (
                    <label key={n} className="flex items-center gap-1 text-sm">
                      <input
                        type="radio"
                        name={q.key}
                        value={n}
                        checked={answers[q.key] === n}
                        onChange={() => setAnswers((a) => ({ ...a, [q.key]: n }))}
                      />
                      {n}
                    </label>
                  ))}
                </div>
                <span className="w-36 text-xs text-slate-500">{q.high}</span>
              </div>
            </fieldset>
          ))}

          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Horizonte (años)">
              <input
                type="number"
                min={1}
                max={60}
                required
                value={horizon}
                onChange={(e) => setHorizon(Math.min(60, Math.max(1, Number(e.target.value) || 1)))}
                className={inputClass}
              />
            </Field>
            <Field label="Necesidad de liquidez">
              <select value={liquidity} onChange={(e) => setLiquidity(e.target.value)} className={inputClass}>
                <option value="HIGH">Alta</option>
                <option value="MEDIUM">Media</option>
                <option value="LOW">Baja</option>
              </select>
            </Field>
            <Field label="Nivel de conocimiento">
              <select value={knowledge} onChange={(e) => setKnowledge(e.target.value)} className={inputClass}>
                <option value="NOVICE">Principiante</option>
                <option value="INTERMEDIATE">Intermedio</option>
                <option value="ADVANCED">Avanzado</option>
                <option value="EXPERT">Experto</option>
              </select>
            </Field>
          </div>

          <fieldset>
            <legend className="text-sm font-medium text-slate-800">Clases de activo restringidas</legend>
            <div className="mt-2 flex flex-wrap gap-4">
              {RESTRICTABLE.map((item) => (
                <label key={item} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={restricted.includes(item)} onChange={() => toggleRestricted(item)} />
                  {humanize(item)}
                </label>
              ))}
            </div>
          </fieldset>

          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={esg} onChange={(e) => setEsg(e.target.checked)} />
            El cliente prefiere inversiones con criterios ESG
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1" />
            Confirmo que el cliente firmó su consentimiento para registrar este perfil.
          </label>

          {error ? <ErrorNote message={error} /> : null}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={close}>
              Cancelar
            </Button>
            <Button type="submit" disabled={busy || !consent}>
              {busy ? "Guardando…" : "Calcular y guardar perfil"}
            </Button>
          </div>
        </form>
      )}
    </AlertModal>
  );
}
