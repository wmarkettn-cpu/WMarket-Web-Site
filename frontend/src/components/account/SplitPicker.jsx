import { tnd } from "@/lib/api";

/** The choices the shop offers for this total. `splits`, `min`: GET /credits/me. */
export const splitsFor = (total, splits = [], min = 0) => (total >= min ? splits : []);

/** In how many times the client wishes to pay. `value`: 2, 3, 4, or null = as their message says. */
export default function SplitPicker({ total, options, value, onChange }) {
  return (
    <div className="field" role="group" aria-label="Nombre de paiements">
      <div className="flex gap-2 flex-wrap">
        {options.map((n) => <button key={n} type="button" className={`pill pill-sm ${value === n ? "active" : ""}`} aria-pressed={value === n} onClick={() => onChange(n)} data-testid={`split-${n}`}>En {n} fois</button>)}
        <button type="button" className={`pill pill-sm ${value === null ? "active" : ""}`} aria-pressed={value === null} onClick={() => onChange(null)} data-testid="split-free">Autre</button>
      </div>
      {value && <div className="meta mt-2">Environ {tnd(Math.round((total / value) * 1000) / 1000)} par paiement. WMARKET fixe les dates en acceptant ta demande.</div>}
    </div>
  );
}
