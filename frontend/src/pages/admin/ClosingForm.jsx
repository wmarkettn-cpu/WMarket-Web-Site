import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, X } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd, todayTn } from "@/lib/api";

const URL = "/admin/closings";
const round = (n) => Math.round(n * 1000) / 1000;
/** 100 % in equal parts; the last one takes the hundredths left. */
const equal = (list) => list.map((s, i) => ({ ...s, percent: i < list.length - 1 ? Math.floor(10000 / list.length) / 100 : Math.round(10000 - Math.floor(10000 / list.length) * (list.length - 1)) / 100 }));

/** Something of this product can be cashed in: delivered, or at least confirmed (an option of the form). */
export const canCash = (p) => !p.blocked && (p.ready.count > 0 || p.ready.waiting > 0);

/** Under the state of a product: what was cashed in, by whom, and what is still to be. */
export const CashTag = ({ p }) => (
  <div className="flex flex-col items-start gap-1 mt-1" data-testid={`cash-tag-${p.id}`}>
    {p.ready.count > 0 && !p.blocked && <span className="status sale-partiel" title="Livré et pas encore encaissé">À encaisser · {p.ready.qty}</span>}
    {p.ready.unpaid > 0 && <span className="meta trend-bad" title={p.ready.debts.map((d) => `${d.number} : manque ${tnd((d.credit?.rest || 0) + d.cash)}`).join(", ")}>{p.ready.unpaid} pas encore payé(s) par le client</span>}
    {p.ready.waiting > 0 && <span className="meta">{p.ready.waiting} pas encore livré(s)</span>}
    {p.closing && <span className="status sale-vendu" title={`Clôture ${p.closing.number_closing}`}>Encaissé · {p.cashed?.sold_qty ?? 0}</span>}
    {p.closing && <span className="meta">{fmtDate(p.closing.date)} · {p.closing.person}</span>}
  </div>
);

/** Cashes in the sales of these products (`sales`: only these ones, [{ product_id, order_id }]): day, person, expenses to take off, and how the profit is shared. */
export default function ClosingForm({ ids, sales, onClose, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ date: todayTn(), person: "", label: "", note: "", deduction: "", undelivered: false });
  const [shares, setShares] = useState([]);
  const [people, setPeople] = useState([]);
  const [plan, setPlan] = useState(null);
  const [tries, setTries] = useState(0);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const key = JSON.stringify({ product_ids: ids, ...(sales ? { sales } : {}) });

  useEffect(() => {
    api("get", `${URL}/defaults`).then((d) => { setPeople(d.people); setShares(d.shares); setF((x) => ({ ...x, person: x.person || d.me })); }).catch((e) => toast.error(apiError(e)));
  }, [api]);
  useEffect(() => {
    if (!f.date) return undefined;
    let on = true;
    setPlan(null);
    api("post", `${URL}/preview`, { ...JSON.parse(key), date: f.date, undelivered: f.undelivered }).then((r) => on && setPlan(r)).catch((e) => on && toast.error(apiError(e)));
    return () => { on = false; };
  }, [api, key, f.date, f.undelivered, tries]);

  const t = plan?.totals;
  const net = t ? round(t.profit - (Number(f.deduction) || 0)) : 0;
  const percent = round(shares.reduce((n, s) => n + (Number(s.percent) || 0), 0));
  const sharesOk = !shares.length || (Math.abs(percent - 100) <= 0.011 && shares.every((s) => s.name.trim() && Number(s.percent) > 0));
  const change = (i, k) => (e) => setShares(shares.map((s, j) => (j === i ? { ...s, [k]: e.target.value } : s)));

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const doc = await api("post", URL, { ...f, ...JSON.parse(key), deduction: Number(f.deduction) || 0, expected: t.amount, shares: shares.map((s) => ({ name: s.name, percent: Number(s.percent) })) });
      toast.success(`${doc.number} : ${doc.totals.qty} pièce(s) encaissée(s)`);
      onSaved(doc);
    } catch (err) { toast.error(apiError(err)); setBusy(false); setTries((n) => n + 1); }
  };

  return (
    <div className="modal">
      <form className="modal-box modal-wide" onSubmit={save} data-testid="closing-form">
        <div className="modal-head"><h3>Encaisser les produits vendus</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Date de l'opération</label><input className="input" type="date" required max={todayTn()} value={f.date} onChange={set("date")} data-testid="closing-date" /></div>
            <div className="field"><label>Personne qui traite l'opération</label><input className="input" list="closing-people" required maxLength={80} value={f.person} onChange={set("person")} data-testid="closing-person" />
              <datalist id="closing-people">{people.map((x) => <option key={x} value={x} />)}</datalist></div>
            <div className="field"><label>Titre (facultatif)</label><input className="input" maxLength={120} placeholder={`Clôture ${f.date.slice(0, 4)}`} value={f.label} onChange={set("label")} data-testid="closing-label" /></div>
            <div className="field"><label>Frais à déduire du bénéfice (DT)</label><input className="input" type="number" min="0" step="0.001" placeholder="0" value={f.deduction} onChange={set("deduction")} data-testid="closing-deduction" /></div>
          </div>
          <p className="meta mb-3">Les ventes livrées après cette date restent pour la prochaine fois. Le bénéfice est : ventes − prix d'achat. Pour tenir compte de la livraison et des dépenses, indique-les dans « Frais à déduire » (voir Finances › Bénéfices).</p>
          <label className="check mb-4"><input type="checkbox" checked={f.undelivered} onChange={set("undelivered")} data-testid="closing-undelivered" /> Prendre aussi les commandes confirmées, pas encore livrées</label>

          {!plan ? <div className="empty">Calcul…</div> : <>
            {plan.waiting > 0 && <div className="od-note mb-3">{plan.waiting} pièce(s) vendue(s) mais pas encore livrée(s) : elles restent à encaisser.</div>}
            {plan.unpaid.qty > 0 && <div className="od-note mb-3" data-testid="closing-unpaid">{plan.unpaid.qty} pièce(s) de {plan.unpaid.orders} commande(s) que les clients n'ont pas fini de payer : pas encaissables. Il manque {tnd(plan.unpaid.total)}{plan.unpaid.credit > 0 && `, dont ${tnd(plan.unpaid.credit)} de crédit`}.</div>}
            {plan.later > 0 && <div className="od-note mb-3">{plan.later} pièce(s) livrée(s) après le {fmtDate(f.date)} : elles restent pour la prochaine fois.</div>}
            {plan.skipped.length > 0 && <div className="od-note mb-3" data-testid="closing-skipped">À compléter avant d'encaisser : {plan.skipped.map((s) => `${s.name} (${s.reason})`).join(", ")}</div>}
            <div className="panel mb-4" data-testid="closing-summary">
              {[["Produits", `${t.products} · ${t.qty} pièce(s)`], ["Ventes", tnd(t.amount)], ["Prix d'achat", tnd(-t.cost)], ...(Number(f.deduction) > 0 ? [["Frais déduits", tnd(-f.deduction)]] : [])].map(([k, v]) => <div className="line" key={k}><span>{k}</span><span>{v}</span></div>)}
              <div className="line total"><span>Bénéfice à partager</span><b data-testid="closing-net">{tnd(net)}</b></div>
              {plan.lines.length > 0 && <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Voir les produits</summary><ClosingLines lines={plan.lines} /></details>}
            </div>
          </>}

          <h4 className="od-title">Partage du bénéfice</h4>
          {!shares.length && <p className="meta mb-3">Facultatif : ajoute les associés et leur pourcentage. Ils seront proposés la prochaine fois.</p>}
          {shares.map((s, i) => (
            <div className="flex gap-2 items-center mb-2" key={i} data-testid={`closing-share-${i}`}>
              <input className="input" style={{ minWidth: 0, flex: 1 }} maxLength={80} placeholder="Nom" value={s.name} onChange={change(i, "name")} aria-label="Nom" />
              <input className="input" style={{ width: 84 }} type="number" min="0.01" max="100" step="0.01" value={s.percent} onChange={change(i, "percent")} aria-label="Pourcentage" /><span className="meta">%</span>
              <b className="mono whitespace-nowrap text-right" style={{ minWidth: 90 }}>{tnd(round((net * (Number(s.percent) || 0)) / 100))}</b>
              <button type="button" className="icon-btn sm" onClick={() => setShares(shares.filter((_, j) => j !== i))} title="Retirer"><X size={14} /></button>
            </div>
          ))}
          <div className="flex gap-2 flex-wrap items-center mb-5">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShares(equal([...shares, { name: "", percent: "" }]))} data-testid="closing-add-share"><Plus size={13} /> Ajouter une personne</button>
            {shares.length > 1 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShares(equal(shares))}>Parts égales</button>}
            {shares.length > 0 && <span className={`meta ${sharesOk ? "" : "trend-bad"}`}>Total : {percent} %{sharesOk ? "" : " · il faut 100 % et un nom partout"}</span>}
          </div>
          <div className="field"><label>Note</label><textarea className="input" rows={2} maxLength={1000} value={f.note} onChange={set("note")} /></div>
          <button className="btn btn-primary btn-block" disabled={busy || !plan?.lines.length || plan.skipped.length > 0 || !sharesOk} data-testid="closing-submit">{busy ? "Patiente…" : !plan || plan.lines.length ? `Encaisser ${t ? `${t.qty} pièce(s) · ${tnd(t.amount)}` : ""}` : "Rien à encaisser à cette date"}</button>
        </div>
      </form>
    </div>
  );
}

/** The products of a closing. */
export const ClosingLines = ({ lines }) => (
  <div style={{ maxHeight: 340, overflow: "auto" }}>
    <table className="table" data-testid="closing-lines">
      <thead><tr><th>Produit</th><th>Bon</th><th className="text-right">Pièces</th><th className="text-right">Ventes</th><th className="text-right">Achat</th><th className="text-right">Bénéfice</th></tr></thead>
      <tbody>{lines.map((r) => (
        <tr key={r.product_id}><td>{r.name}<div className="meta">{r.sku}{r.qty < 0 && " · retour après encaissement"}</div></td><td className="meta">{r.purchase_order || "—"}</td><td className="mono text-right">{r.qty}</td>
          <td className="mono text-right whitespace-nowrap">{tnd(r.amount)}</td><td className="mono text-right whitespace-nowrap">{tnd(r.cost)}</td><td className="mono text-right whitespace-nowrap">{tnd(r.profit)}</td></tr>
      ))}</tbody>
    </table>
  </div>
);
