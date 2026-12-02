import { daysAgoIso, todayIso } from "../lib/format";

export interface DateRange {
  from: string;
  to: string;
}

const PRESETS: { label: string; days: number }[] = [
  { label: "30 d", days: 30 },
  { label: "90 d", days: 90 },
  { label: "1 año", days: 365 },
];

export function defaultRange(days = 90): DateRange {
  return { from: daysAgoIso(days), to: todayIso() };
}

interface Props {
  value: DateRange;
  onChange: (range: DateRange) => void;
}

export default function DateRangeFilter({ value, onChange }: Props) {
  const invalid = value.from > value.to;
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="text-xs text-slate-600">
        Desde
        <input
          type="date"
          value={value.from}
          max={value.to}
          onChange={(e) => onChange({ ...value, from: e.target.value })}
          className="mt-1 block rounded-md border border-slate-300 px-2 py-1.5 text-sm"
        />
      </label>
      <label className="text-xs text-slate-600">
        Hasta
        <input
          type="date"
          value={value.to}
          min={value.from}
          max={todayIso()}
          onChange={(e) => onChange({ ...value, to: e.target.value })}
          className="mt-1 block rounded-md border border-slate-300 px-2 py-1.5 text-sm"
        />
      </label>
      <div className="flex gap-1" role="group" aria-label="Rangos rápidos">
        {PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            onClick={() => onChange(defaultRange(preset.days))}
            className="rounded-md border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            {preset.label}
          </button>
        ))}
      </div>
      {invalid ? <p className="text-xs text-red-700">La fecha inicial no puede ser posterior a la final.</p> : null}
    </div>
  );
}
