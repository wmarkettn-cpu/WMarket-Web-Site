import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Download } from "lucide-react";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import AdminClosings from "@/pages/admin/AdminClosings";
import AdminExpenses from "@/pages/admin/AdminExpenses";
import AdminSettlements from "@/pages/admin/AdminSettlements";
import PeriodPicker, { thisMonth, tick } from "@/pages/admin/PeriodPicker";
import { useAuthedApi, apiError, fmtDate, imgUrl, tnd, EXPENSE_LABELS } from "@/lib/api";
import { downloadCsv } from "@/pages/admin/orderUtils";
import { viewsOf } from "@/pages/admin/views";
import ProductLink from "@/pages/admin/ProductLink";

const signed = (n) => (n < 0 ? `−${tnd(-n)}` : tnd(n));
const axis = (n) => Number(n).toLocaleString("fr-TN");

/** The change since the previous period, in DT: a percentage means nothing around zero. */
function Change({ now, before, lessIsBetter }) {
  const d = Math.round((now - before) * 1000) / 1000;
  if (!d) return <div className="meta mt-1">comme la période précédente</div>;
  const Icon = d > 0 ? ArrowUp : ArrowDown;
  return <div className={`meta mt-1 ${(d > 0) !== !!lessIsBetter ? "trend-good" : "trend-bad"}`}><Icon size={12} className="inline" /> {tnd(Math.abs(d))} <span className="meta">sur la période précédente</span></div>;
}

function ChartTip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const x = payload[0].payload;
  return (
    <div className="chart-tip">
      <b>{label.length === 7 ? tick(label) : fmtDate(label)}</b>
      {[["Ventes", x.revenue, "var(--viz-1)"], ["Bénéfice", x.profit, "var(--viz-2)"]].map(([k, v, c]) => (
        <div className="line" key={k}><span><i style={{ background: c }} /> {k}</span><b>{signed(v)}</b></div>
      ))}
      <div className="line"><span>Commandes livrées</span><b>{x.orders}</b></div>
    </div>
  );
}

function Profit({ r, onChanged }) {
  const t = r.totals;
  const p = r.previous.totals;
  const exportCsv = () => downloadCsv(`benefices-${r.start}-${r.end}.csv`, [
    ["Du", r.start, "Au", r.end], [],
    ["Articles livrés", t.articles], ["Livraison facturée", t.delivery], ["Coût d'achat", -t.cost], ["Frais du transporteur", -t.fees], ["Dépenses", -t.expenses], ["Bénéfice net", t.profit],
    ["Articles sans prix d'achat", t.missing_units], [],
    ["Date", "Commandes livrées", "Ventes", "Bénéfice"], ...r.series.map((x) => [x.date, x.orders, x.revenue, x.profit]), [],
    ["Produit", "Référence", "Quantité", "Ventes", "Coût", "Marge"], ...r.products.map((x) => [x.name, x.sku, x.qty, x.revenue, x.cost, x.margin ?? "prix d'achat manquant"]), [],
    ["Dépense", "Catégorie", "Montant", "Note"], ...r.expenses.map((e) => [e.date, EXPENSE_LABELS[e.category] || e.category, e.amount, e.note]),
  ]);
  return (
    <>
      {t.missing_units > 0 && <div className="od-note mb-4" data-testid="finance-missing">{t.missing_units} article(s) vendu(s) sans prix d'achat : le bénéfice affiché est trop haut. Complète leur prix dans Produits.</div>}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
        <div className="stat"><div className="k">Bénéfice net</div><div className="v po-v" data-testid="finance-profit">{signed(t.profit)}</div><Change now={t.profit} before={p.profit} /></div>
        <div className="stat"><div className="k">Ventes livrées</div><div className="v po-v">{tnd(t.revenue)}</div><Change now={t.revenue} before={p.revenue} /></div>
        <div className="stat"><div className="k">Commandes livrées</div><div className="v po-v">{t.orders}</div><div className="meta mt-1">{t.units} article(s) · {p.orders} commande(s) la période précédente</div></div>
        <div className="stat"><div className="k">En cours, pas encore livré</div><div className="v po-v">{tnd(r.in_progress.amount)}</div><div className="meta mt-1">{r.in_progress.orders} commande(s), hors bénéfice</div></div>
      </div>
      <div className="grid lg:grid-cols-[2fr_1fr] gap-4 mb-4">
        <div className="panel">
          <div className="flex justify-between items-center gap-3 mb-3"><h4 className="display" style={{ fontSize: 16 }}>Ventes livrées et bénéfice (DT)</h4>
            <button className="btn btn-ghost btn-sm" onClick={exportCsv} data-testid="finance-export"><Download size={13} /> CSV</button></div>
          <div className="viz" role="img" aria-label={`Ventes ${tnd(t.revenue)}, bénéfice ${signed(t.profit)} du ${fmtDate(r.start)} au ${fmtDate(r.end)}`} data-testid="finance-chart">
            <ResponsiveContainer width="100%" height={280}>
              <ComposedChart data={r.series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap="25%">
                <CartesianGrid vertical={false} stroke="var(--ligne)" />
                <XAxis dataKey="date" tickFormatter={tick} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "var(--ligne)" }} minTickGap={18} />
                <YAxis tickFormatter={axis} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={false} width={56} />
                <Tooltip content={<ChartTip />} cursor={{ fill: "var(--ligne)", fillOpacity: 0.35 }} />
                <Legend formatter={(v) => <span style={{ color: "var(--texte-2)", fontSize: 12 }}>{v}</span>} />
                <ReferenceLine y={0} stroke="var(--gris)" />
                <Bar dataKey="revenue" name="Ventes" fill="var(--viz-1)" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                <Line dataKey="profit" name="Bénéfice" type="linear" stroke="var(--viz-2)" strokeWidth={2} dot={r.series.length > 1 ? false : { r: 5, fill: "var(--viz-2)", stroke: "var(--noir-2)", strokeWidth: 2 }}
                  activeDot={{ r: 5, stroke: "var(--noir-2)", strokeWidth: 2 }} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Voir les chiffres</summary>
            <div style={{ maxHeight: 260, overflow: "auto" }}><table className="table"><thead><tr><th>Date</th><th className="text-right">Commandes</th><th className="text-right">Ventes</th><th className="text-right">Bénéfice</th></tr></thead>
              <tbody>{r.series.map((x) => <tr key={x.date}><td>{x.date.length === 7 ? tick(x.date) : fmtDate(x.date)}</td><td className="mono text-right">{x.orders}</td><td className="mono text-right">{tnd(x.revenue)}</td><td className="mono text-right">{signed(x.profit)}</td></tr>)}</tbody></table></div>
          </details>
        </div>
        <div className="panel" data-testid="finance-detail">
          <h4 className="display mb-3" style={{ fontSize: 16 }}>Calcul</h4>
          {[["Articles livrés", t.articles], ["Livraison facturée", t.delivery], ["Coût d'achat", -t.cost], ["Frais du transporteur", -t.fees], ["Dépenses", -t.expenses]].map(([k, v]) => <div className="line" key={k}><span>{k}</span><span>{signed(v)}</span></div>)}
          <div className="line total"><span>Bénéfice net</span><b>{signed(t.profit)}</b></div>
          <p className="meta mt-3">Une vente compte le jour où la commande passe à « Livrée ». Retours et réductions sont déduits.</p>
          {r.categories.length > 0 && <><h4 className="display mt-5 mb-3" style={{ fontSize: 16 }}>Par catégorie</h4>
            {r.categories.map((c) => <div className="line" key={c.category}><span>{c.name || "Sans catégorie"} · {c.qty}</span><span>{tnd(c.revenue)}</span></div>)}</>}
        </div>
      </div>
      <h4 className="od-title">Meilleurs produits</h4>
      <div className="panel overflow-x-auto mb-4" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><th>Produit</th><th className="text-right">Vendus</th><th className="text-right">Ventes</th><th className="text-right">Coût</th><th className="text-right">Marge</th></tr></thead>
          <tbody>
            {r.products.slice(0, 15).map((x) => (
              <tr key={x.id}><td>{x.image && <img src={imgUrl(x.image)} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" />}</td><td><ProductLink id={x.id} onSaved={onChanged}>{x.name}</ProductLink><div className="meta">{x.sku}</div></td>
                <td className="mono text-right">{x.qty}</td><td className="mono text-right">{tnd(x.revenue)}</td><td className="mono text-right">{x.missing ? "—" : tnd(x.cost)}</td>
                <td className="mono text-right">{x.margin === null ? <span className="meta">prix d'achat manquant</span> : signed(x.margin)}</td></tr>
            ))}
            {!r.products.length && <tr><td colSpan={6} className="meta text-center" style={{ padding: 24 }}>Aucune commande livrée sur cette période.</td></tr>}
          </tbody>
        </table>
      </div>
      <h4 className="od-title">Sans vente depuis 60 jours <span className="meta">({r.dormant_count} produit(s) · {tnd(r.dormant_value)} de stock au prix d'achat)</span></h4>
      <div className="panel overflow-x-auto" style={{ padding: 0, maxHeight: 360, overflowY: "auto" }}>
        <table className="table"><tbody>
          {r.dormant.map((x) => <tr key={x.id}><td><ProductLink id={x.id} onSaved={onChanged}>{x.name}</ProductLink><div className="meta">{x.sku}</div></td><td className="mono text-right">{x.stock} en stock</td><td className="mono text-right">{x.value === null ? <span className="meta">prix d'achat manquant</span> : tnd(x.value)}</td></tr>)}
          {!r.dormant.length && <tr><td className="meta text-center" style={{ padding: 24 }}>Aucun.</td></tr>}
        </tbody></table>
      </div>
    </>
  );
}

/** Admin > Finances: profit, expenses and carrier payments (permission finance.view). */
export default function AdminFinance({ me, view, onView }) {
  const api = useAuthedApi();
  const [range, setRange] = useState(thisMonth);
  const [r, setR] = useState(null);
  const [tries, setTries] = useState(0); // read again after a product is changed
  const [start, end] = range;
  useEffect(() => {
    if (view !== "profit" || !start || !end || end < start) return undefined;
    let live = true;
    api("get", "/admin/finance/report", undefined, { params: { start, end } }).then((x) => live && setR(x)).catch((e) => live && toast.error(apiError(e)));
    return () => { live = false; };
  }, [api, view, start, end, tries]);
  return (
    <div data-testid="admin-finance">
      <div className="pills mb-5">{viewsOf("finance", me).map(([k, l]) => <button key={k} className={`pill ${view === k ? "active" : ""}`} onClick={() => onView(k)} data-testid={`finance-view-${k}`}>{l}</button>)}</div>
      {view === "settlements" && <AdminSettlements me={me} />}
      {view === "closings" && <AdminClosings me={me} />}
      {view === "expenses" && <AdminExpenses range={range} setRange={setRange} />}
      {view === "profit" && <><PeriodPicker range={range} setRange={setRange} />{r ? <Profit r={r} onChanged={() => setTries((n) => n + 1)} /> : <div className="empty">Chargement…</div>}</>}
    </div>
  );
}
