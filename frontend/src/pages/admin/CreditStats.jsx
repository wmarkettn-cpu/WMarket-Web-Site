import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuthedApi, apiError, tnd, todayTn, PAYMENT_LABELS } from "@/lib/api";
import { CREDITS_URL as URL } from "@/pages/admin/CreditDetail";
import { AGES, given, useExport } from "@/pages/admin/CreditLists";
import PeriodPicker, { tick } from "@/pages/admin/PeriodPicker";

const FORECAST = { retard: "En retard", 7: "Sous 7 jours", 30: "8 à 30 jours", 60: "31 à 60 jours", 90: "61 à 90 jours", plus: "Plus de 90 jours", sans_date: "Sans date fixée" };

const Tip = ({ active, payload }) => (active && payload?.length ? (
  <div className="chart-tip"><b>{tick(payload[0].payload.month)}</b>{payload.map((p) => <div className="line" key={p.dataKey}><span><i style={{ background: p.color }} />{p.name}</span><b>{tnd(p.value)}</b></div>)}</div>
) : null);

const Tiles = ({ list, testid }) => (
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4" data-testid={testid}>
    {list.map(([k, v, sub]) => <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>)}
  </div>
);

/** rows: [key, label, amount, detail, onClick]. The bars compare the amounts with each other. */
function Bars({ title, note, rows, empty }) {
  const top = Math.max(...rows.map((r) => r[2]), 0);
  return (
    <div className="panel viz">
      <h4 className="display" style={{ fontSize: 16 }}>{title}</h4>
      <p className="meta mb-3">{note}</p>
      {rows.map(([k, label, amount, detail, onClick]) => (
        <div key={k} className="mb-3">
          <div className="line">{onClick && amount > 0 ? <button type="button" className="y text-left" onClick={onClick}>{label}</button> : <span>{label}</span>}<span>{tnd(amount)}{detail && <span className="meta"> · {detail}</span>}</span></div>
          <div className="credit-bar wide"><i style={{ width: `${top ? (100 * amount) / top : 0}%`, background: "var(--viz-1)" }} /></div>
        </div>
      ))}
      {!rows.length && <div className="meta">{empty}</div>}
    </div>
  );
}

/** `onList(filters)`: the credits behind a figure. */
export default function CreditStats({ version, onClient, onList }) {
  const api = useAuthedApi();
  const save = useExport();
  const [range, setRange] = useState(["", ""]);
  const [s, setS] = useState(null);
  const [start, end] = range;
  useEffect(() => {
    let on = true;
    api("get", `${URL}/stats`, undefined, { params: given({ start, end }) }).then((r) => on && setS(r)).catch((e) => on && toast.error(apiError(e)));
    return () => { on = false; };
  }, [api, start, end, version]);
  if (!s) return <div className="empty">Chargement…</div>;
  const p = s.period, share = s.balance ? Math.round((100 * s.late) / s.balance) : 0;
  const lists = { retard: { status: "retard" }, 7: { due: "7" }, sans_date: { due: "sans_date" } };
  return (
    <div data-testid="credit-stats">
      <div className="flex justify-between items-start gap-2 flex-wrap">
        <PeriodPicker range={range} setRange={setRange} all />
        <button className="btn btn-ghost btn-sm" onClick={() => save("stats/export", given({ start, end }), `statistiques-credits-${todayTn()}.xlsx`)} data-testid="credit-stats-export"><Download size={14} /> Excel</button>
      </div>
      <h4 className="od-title" style={{ marginTop: 0 }}>Sur la période choisie</h4>
      <Tiles testid="credit-stats-period" list={[["Accordé", tnd(p.granted), `${p.count} crédit(s), ${tnd(p.average)} en moyenne`], ["Encaissé", tnd(p.paid), `${p.payments} paiement(s)`],
        ["Crédits soldés", p.closed, p.days_to_pay === null ? "aucun sur la période" : `en ${p.days_to_pay} jour(s) en moyenne`], ["Remises", tnd(p.waived), "retirées de la dette"]]} />
      <h4 className="od-title">Situation d'aujourd'hui</h4>
      <Tiles list={[["Reste à recevoir", tnd(s.balance), `${s.active} crédit(s) en cours`], ["Part en retard", `${share} %`, `${tnd(s.late)} sur ${s.late_count} crédit(s)`],
        ["Déjà recouvré", `${s.rate} %`, "de tout ce qui a été accordé"], ["À recevoir aujourd'hui", tnd(s.today), `${s.today_count} échéance(s)`]]} />
      <div className="panel mb-4">
        <h4 className="display mb-3" style={{ fontSize: 16 }}>Accordé et réglé, {start ? "mois de la période" : "12 derniers mois"} (DT)</h4>
        <div className="viz" role="img" aria-label="Crédits accordés et montants réglés par mois">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={s.by_month} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barGap={2}>
              <CartesianGrid vertical={false} stroke="var(--ligne)" />
              <XAxis dataKey="month" tickFormatter={tick} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "var(--ligne)" }} minTickGap={12} />
              <YAxis tickFormatter={(n) => Number(n).toLocaleString("fr-TN")} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={false} width={56} />
              <Tooltip content={<Tip />} cursor={{ fill: "var(--ligne)", fillOpacity: 0.35 }} />
              <Legend iconType="square" iconSize={9} formatter={(v) => <span style={{ color: "var(--texte-2)", fontSize: 12 }}>{v}</span>} />
              <Bar dataKey="granted" name="Accordé" fill="var(--viz-1)" maxBarSize={20} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="paid" name="Réglé" fill="var(--viz-2)" maxBarSize={20} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Voir les chiffres</summary>
          <table className="table"><thead><tr><th>Mois</th><th className="text-right">Accordé</th><th className="text-right">Réglé</th></tr></thead><tbody>{s.by_month.map((m) => <tr key={m.month}><td>{tick(m.month)}</td><td className="mono text-right">{tnd(m.granted)}</td><td className="mono text-right">{tnd(m.paid)}</td></tr>)}</tbody></table></details>
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Bars title="Quand l'argent doit rentrer" note="Tout ce qui reste à payer, selon les dates fixées." rows={s.forecast.map((f) => [f.key, FORECAST[f.key], f.amount, f.count ? `${f.count}` : "", lists[f.key] && (() => onList(lists[f.key]))])} />
        <Bars title="Retards par ancienneté" note="Selon la plus ancienne échéance manquée de chaque crédit." rows={Object.entries(AGES).map(([k, l]) => [k, l, s.ages[k], "", () => onList({ age: k })])} />
        <Bars title="Clients qui doivent le plus" note="Les dix premiers, aujourd'hui." empty="Personne ne doit rien." rows={s.debtors.map((d) => [d.id, d.name, d.balance, d.late > 0 ? `dont ${tnd(d.late)} en retard` : "", () => onClient(d.id)])} />
        <Bars title="Moyens de paiement" note="Paiements reçus sur la période choisie." empty="Aucun paiement sur la période." rows={p.methods.map((m) => [m.method, PAYMENT_LABELS[m.method], m.amount, `${m.count} paiement(s)`])} />
      </div>
    </div>
  );
}
