import { useState } from "react";
import { Plus, Trash2, Wand2 } from "lucide-react";
import { tnd, todayTn } from "@/lib/api";

export const milli = (n) => Math.round(Number(n || 0) * 1000);

/** The same day `n` months later, or the last day of a shorter month. */
const addMonths = (day, n) => {
  const [y, m, d] = day.split("-").map(Number);
  const last = new Date(Date.UTC(y, m + n, 0)).getUTCDate();
  return new Date(Date.UTC(y, m - 1 + n, Math.min(d, last))).toISOString().slice(0, 10);
};

/** `count` equal monthly instalments, in whole dinars; the last one takes the difference. */
const split = (total, count, first) => {
  const each = Math.floor(milli(total) / count / 1000) * 1000 || Math.floor(milli(total) / count);
  return Array.from({ length: count }, (_, i) => ({ due: addMonths(first, i), amount: (i < count - 1 ? each : milli(total) - each * (count - 1)) / 1000 }));
};

export const newPlan = (total, mode = "echeancier", count = 3) => ({ mode, due_date: "", installments: split(total, count, addMonths(todayTn(), 1)) });
/** Body of the request; null while the instalments do not add up to `total`. */
export const planBody = (p, total) => {
  if (p.mode === "libre") return { mode: "libre", installments: [], due_date: p.due_date || null };
  const ok = p.installments.length > 0 && p.installments.every((i) => i.due && milli(i.amount) > 0) && p.installments.reduce((s, i) => s + milli(i.amount), 0) === milli(total);
  return ok ? { mode: "echeancier", due_date: null, installments: p.installments.map((i) => ({ due: i.due, amount: Number(i.amount) })) } : null;
};

/** How the client pays: fixed instalments, or freely. */
export default function CreditPlan({ total, plan, setPlan }) {
  const [count, setCount] = useState(plan.installments.length || 3);
  const [first, setFirst] = useState(plan.installments[0]?.due || addMonths(todayTn(), 1));
  const rows = plan.installments;
  const change = (k, field) => (e) => setPlan({ ...plan, installments: rows.map((r, i) => (i === k ? { ...r, [field]: e.target.value } : r)) });
  const gap = (milli(total) - rows.reduce((s, r) => s + milli(r.amount), 0)) / 1000;
  return (
    <div data-testid="credit-plan">
      <div className="flex gap-2 mb-3 flex-wrap">
        {[["echeancier", "Échéancier"], ["libre", "Montant libre"]].map(([k, l]) => (
          <button key={k} type="button" className={`pill pill-sm ${plan.mode === k ? "active" : ""}`} aria-pressed={plan.mode === k} onClick={() => setPlan({ ...plan, mode: k })} data-testid={`credit-mode-${k}`}>{l}</button>
        ))}
      </div>
      {plan.mode === "libre" ? (
        <div className="field"><label htmlFor="credit-due">Tout payer au plus tard le (facultatif)</label>
          <input id="credit-due" className="input" type="date" min={todayTn()} value={plan.due_date} onChange={(e) => setPlan({ ...plan, due_date: e.target.value })} data-testid="credit-due-date" />
          <span className="meta">Sans date, aucun retard ni rappel n'est calculé.</span></div>
      ) : (
        <>
          <div className="flex gap-3 items-end flex-wrap mb-3">
            <label className="meta">Nombre de mois<input className="input po-input" style={{ display: "block" }} type="number" min={1} max={36} value={count} onChange={(e) => setCount(e.target.value)} data-testid="credit-count" /></label>
            <label className="meta">Première échéance<input className="input" style={{ display: "block" }} type="date" min={todayTn()} value={first} onChange={(e) => setFirst(e.target.value)} data-testid="credit-first" /></label>
            <button type="button" className="btn btn-ghost btn-sm" disabled={!first || !(count >= 1 && count <= 36) || !milli(total)} onClick={() => setPlan({ ...plan, installments: split(total, Math.floor(count), first) })} data-testid="credit-split"><Wand2 size={13} /> Répartir</button>
          </div>
          {rows.map((r, k) => (
            <div key={k} className="flex gap-2 items-center mb-2">
              <span className="meta" style={{ width: 20 }}>{k + 1}</span>
              <input className="input" type="date" min={todayTn()} required value={r.due} onChange={change(k, "due")} aria-label={`Date de l'échéance ${k + 1}`} />
              <input className="input po-input" type="number" min={0.001} step="0.001" required value={r.amount} onChange={change(k, "amount")} aria-label={`Montant de l'échéance ${k + 1}`} data-testid={`credit-row-${k}`} />
              <button type="button" className="icon-btn sm" onClick={() => setPlan({ ...plan, installments: rows.filter((_, i) => i !== k) })} title="Retirer cette échéance"><Trash2 size={13} /></button>
            </div>
          ))}
          {rows.length < 36 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPlan({ ...plan, installments: [...rows, { due: rows.length ? addMonths(rows[rows.length - 1].due || todayTn(), 1) : first, amount: gap > 0 ? gap : "" }] })}><Plus size={13} /> Ajouter une échéance</button>}
          <div className={gap ? "od-note mt-3" : "meta mt-3"} role="status" data-testid="credit-gap">{gap ? `${gap > 0 ? "Il manque" : "En trop :"} ${tnd(Math.abs(gap))} pour arriver à ${tnd(total)}.` : `Total des échéances : ${tnd(total)}.`}</div>
        </>
      )}
    </div>
  );
}
