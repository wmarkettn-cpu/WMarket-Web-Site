import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Banknote, CheckCircle2, Download, Trash2, Undo2, X } from "lucide-react";
import ClosingForm, { ClosingLines, canCash } from "@/pages/admin/ClosingForm";
import ProductLink from "@/pages/admin/ProductLink";
import { downloadCsv } from "@/pages/admin/orderUtils";
import { useAuthedApi, apiError, fmtDate, fmtDateTime, tnd, todayTn, OUTSIDE_SALE } from "@/lib/api";

const URL = "/admin/closings";
const NONE = "none"; // products in no purchase order

const PAID = [["", "Toutes"], ["due", "À payer"], ["paid", "Payées"]];
/** The account that marked a closing as paid. */
const payer = (p) => [p.name, p.email].filter(Boolean).join(" · ") || p.user_id || "";
const Payment = ({ paid }) => (paid ? <><span className="status sale-vendu">Payé</span><div className="meta mt-1 whitespace-nowrap" title={`Marqué payé le ${fmtDateTime(paid.at)}`}>{fmtDate(paid.date)}</div><div className="meta">{payer(paid)}</div></> : <span className="status sale-partiel">À payer</span>);

const exportCsv = (c) => downloadCsv(`${c.number}.csv`, [
  ["Clôture", c.number, c.label], ["Date de l'opération", c.date], ["Personne", c.person], ["Note", c.note], ["Paiement", c.paid ? `Payé le ${fmtDate(c.paid.date)}` : "À payer", c.paid ? payer(c.paid) : ""], [],
  ["Produit", "Référence", "Bon de commande", "Commande", "Client", "Pièces", "Ventes", "Prix d'achat", "Bénéfice"],
  ...c.lines.flatMap((r) => r.sales.map((s) => [r.name, r.sku, r.purchase_order, s.order_id === OUTSIDE_SALE ? "Hors site" : s.number, s.client, s.qty, s.amount, Math.round(r.unit_cost * s.qty * 1000) / 1000, Math.round((s.amount - r.unit_cost * s.qty) * 1000) / 1000])), [],
  ["Total", "", "", "", "", c.totals.qty, c.totals.amount, c.totals.cost, c.totals.profit], ["Frais déduits", c.totals.deduction], ["Bénéfice à partager", c.totals.net], [],
  ...(c.shares.length ? [["Partage", "%", "Montant"], ...c.shares.map((s) => [s.name, s.percent, s.amount])] : []),
]);

function ClosingDetail({ id, onClose, onDeleted }) {
  const api = useAuthedApi();
  const [c, setC] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", `${URL}/${id}`).then(setC).catch((e) => { toast.error(apiError(e)); onClose(); }); }, [api, id, onClose]);
  const remove = async () => {
    if (!window.confirm(`Annuler la clôture ${c.number} ? Ses ${c.totals.qty} pièce(s) redeviennent « à encaisser » et reviennent dans les calculs.`)) return;
    setBusy(true);
    try { await api("delete", `${URL}/${id}`); toast.success(`Clôture ${c.number} annulée`); onDeleted(); } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };
  if (!c) return null;
  return (
    <div className="modal"><div className="modal-box modal-wide" data-testid="closing-detail">
      <div className="modal-head"><h3>{c.number}</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
      <div style={{ padding: 22 }}>
        <p className="mb-1"><b>{c.label || "Clôture"}</b> · {fmtDate(c.date)} · {c.person}</p>
        <p className="meta mb-4">Enregistrée le {fmtDateTime(c.created_at)} par {c.by}{c.undelivered && " · avec les commandes pas encore livrées"}</p>
        {c.paid && <p className="meta mb-4" data-testid="closing-paid">Payée le {fmtDate(c.paid.date)} par {payer(c.paid)}</p>}
        {c.note && <p className="od-note mb-4" style={{ whiteSpace: "pre-line" }}>{c.note}</p>}
        <div className="panel mb-4">
          {[["Ventes", c.totals.amount], ["Prix d'achat", -c.totals.cost], ["Frais déduits", -c.totals.deduction]].map(([k, v]) => <div className="line" key={k}><span>{k}</span><span>{tnd(v)}</span></div>)}
          <div className="line total"><span>Bénéfice partagé</span><b>{tnd(c.totals.net)}</b></div>
          {c.shares.map((s) => <div className="line" key={s.name}><span>{s.name} · {s.percent} %</span><b>{tnd(s.amount)}</b></div>)}
        </div>
        <ClosingLines lines={c.lines} />
        <div className="flex gap-2 flex-wrap mt-4">
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => exportCsv(c)} data-testid="closing-export"><Download size={13} /> CSV</button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy || !!c.paid} title={c.paid ? "Annule d'abord son paiement dans la liste" : undefined} onClick={remove} data-testid="closing-delete"><Trash2 size={13} /> Annuler cette clôture</button>
        </div>
      </div>
    </div></div>
  );
}

/** Figures of several closings together; a person of the shares is counted once, however the name is typed. */
const totalsOf = (closings) => {
  const add = (list, value) => Math.round(list.reduce((n, x) => n + (value(x) || 0), 0) * 1000) / 1000;
  const people = new Map();
  closings.flatMap((c) => c.shares).forEach((s) => { const k = s.name.toLowerCase(); people.set(k, [...(people.get(k) || []), s]); });
  return {
    ...Object.fromEntries(["qty", "amount", "cost", "deduction", "net"].map((k) => [k, add(closings, (c) => c.totals[k])])),
    shares: [...people.values()].map((list) => ({ name: list[0].name, amount: add(list, (s) => s.amount) })),
  };
};
/** Pieces, sales, cost, profit and shares: the same cells for a closing and for the last row. */
const Figures = ({ t, shares }) => (
  <>
    <td className="mono text-right">{t.qty}</td><td className="mono text-right whitespace-nowrap">{tnd(t.amount)}</td><td className="mono text-right whitespace-nowrap">{tnd(t.cost)}</td>
    <td className="mono text-right whitespace-nowrap">{tnd(t.net)}{t.deduction > 0 && <div className="meta">après {tnd(t.deduction)} de frais</div>}</td>
    <td>{shares.map((s) => <div className="meta whitespace-nowrap" key={s.name}>{s.name} : {tnd(s.amount)}</div>)}</td>
  </>
);

/** Admin > Finances > Clôtures: the products sold and still to be cashed in, of every purchase order, then the closings made. */
export default function AdminClosings() {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [po, setPo] = useState("");
  const [picked, setPicked] = useState(new Set());
  const [cashing, setCashing] = useState(false);
  const [openId, setOpenId] = useState("");
  const [state, setState] = useState("");
  const [ticked, setTicked] = useState(new Set()); // closings
  const [day, setDay] = useState(todayTn());
  const [paying, setPaying] = useState(false);
  const load = useCallback(async () => { try { setData(await api("get", URL)); } catch (e) { toast.error(apiError(e)); } }, [api]);
  useEffect(() => { load(); }, [load]);
  const close = useCallback(() => setOpenId(""), []);

  if (!data) return <div className="empty">Chargement…</div>;
  const pos = [...new Map(data.ready.map((p) => [p.purchase_order_id || NONE, p.purchase_order || "Sans bon de commande"]))];
  const shown = data.ready.filter((p) => !po || (p.purchase_order_id || NONE) === po);
  const cashable = shown.filter(canCash);
  const chosen = cashable.filter((p) => picked.has(p.id));
  const all = cashable.length > 0 && chosen.length === cashable.length;
  const sum = (list, key) => list.reduce((n, p) => n + p.ready[key], 0);
  const listed = data.items.filter((c) => !state || (state === "paid") === !!c.paid);
  const marked = listed.filter((c) => ticked.has(c.id));
  const counted = marked.length ? marked : listed; // what the figures are about
  const history = totalsOf(counted);
  const [given, due] = [true, false].map((x) => counted.filter((c) => !!c.paid === x)).map((list) => ({ n: list.length, ...totalsOf(list) }));
  const everyone = (t) => t.shares.map((s) => `${s.name} : ${tnd(s.amount)}`).join(" · ");
  const [toPay, toUndo] = [marked.filter((c) => !c.paid), marked.filter((c) => c.paid)];
  const mark = async (list, date) => {
    if (!date && !window.confirm(`Annuler le paiement de ${list.length} clôture(s) ? Elles redeviennent « À payer ».`)) return;
    setPaying(true);
    try {
      const r = await api("post", `${URL}/paid`, { ids: list.map((c) => c.id), date });
      toast.success(date ? `${r.changed} clôture(s) payée(s)` : `${r.changed} paiement(s) annulé(s)`);
      setTicked(new Set());
    } catch (e) { toast.error(apiError(e)); }
    await load();
    setPaying(false);
  };
  const clean = shown.filter((p) => !p.blocked);
  const blocked = shown.filter((p) => p.blocked);
  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <div data-testid="admin-closings">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4" data-testid="closing-tiles">
        {[["Ventes à encaisser", tnd(sum(clean, "amount")), `${sum(clean, "qty")} pièce(s) livrée(s)`], ["Bénéfice à partager", tnd(sum(clean, "profit")), "ventes − prix d'achat"],
          ["Pas encore livré", `${sum(shown, "waiting")} pièce(s)`, "pour une prochaine fois"], ["À compléter", blocked.length, "produit(s) sans prix d'achat ou prix vendu"]].map(([k, v, sub]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></div>
        ))}
      </div>
      <h4 className="od-title">Produits vendus à encaisser</h4>
      <div className="orders-bar">
        <label className="check"><input type="checkbox" checked={all} disabled={!cashable.length} onChange={() => setPicked(all ? new Set() : new Set(cashable.map((p) => p.id)))} data-testid="closing-all" />
          {chosen.length ? `${chosen.length} produit(s) · ${sum(chosen, "qty")} pièce(s) livrée(s) · ${tnd(sum(chosen, "amount"))} · bénéfice ${tnd(sum(chosen, "profit"))}` : "Tout cocher"}</label>
        <div className="flex gap-2 flex-wrap">
          <select className="input orders-select" value={po} onChange={(e) => { setPo(e.target.value); setPicked(new Set()); }} aria-label="Bon de commande" data-testid="closing-po"><option value="">Tous les bons</option>{pos.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <button className="btn btn-primary btn-sm" disabled={!chosen.length} onClick={() => setCashing(true)} data-testid="closing-open"><Banknote size={14} /> Encaisser</button>
        </div>
      </div>
      <div className="panel overflow-x-auto mb-6" style={{ padding: 0, maxHeight: 520, overflowY: "auto" }}>
        <table className="table" data-testid="closing-ready">
          <thead><tr><th></th><th>Produit</th><th>Bon</th><th className="text-right">Pièces livrées</th><th className="text-right">Ventes</th><th className="text-right">Bénéfice</th></tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.id}>
                <td><input type="checkbox" className="order-check" disabled={!canCash(p)} checked={canCash(p) && picked.has(p.id)} onChange={() => toggle(p.id)} aria-label={`Cocher ${p.name}`} /></td>
                <td><ProductLink id={p.id} onSaved={load}>{p.name}</ProductLink><div className="meta">{p.sku}</div></td><td className="meta">{p.purchase_order || "—"}</td>
                <td className="mono text-right">{p.ready.qty}{p.ready.waiting > 0 && <div className="meta">+ {p.ready.waiting} pas encore livré(s)</div>}</td><td className="mono text-right whitespace-nowrap">{tnd(p.ready.amount)}</td>
                <td className="mono text-right whitespace-nowrap">{p.blocked ? <span className="meta">{p.blocked}</span> : tnd(p.ready.profit)}</td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={6} className="meta text-center" style={{ padding: 24 }}>Tout est encaissé.</td></tr>}
          </tbody>
        </table>
      </div>
      <h4 className="od-title">Clôtures enregistrées</h4>
      <div className="grid sm:grid-cols-3 gap-4 mb-4" data-testid="closing-paid-tiles">
        {[["Bénéfice partagé", history, counted.length], ["Déjà payé", given, given.n], ["Reste à payer", due, due.n]].map(([k, t, n]) => (
          <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{tnd(t.net)}</div><div className="meta mt-1">{n} clôture(s){marked.length > 0 && " cochée(s)"}</div>{t.shares.length > 0 && <div className="meta">{everyone(t)}</div>}</div>
        ))}
      </div>
      <div className="pills mb-3">
        {PAID.map(([k, l]) => <button key={k} className={`pill pill-sm ${state === k ? "active" : ""}`} onClick={() => setState(k)} data-testid={`closing-state-${k || "all"}`}>{l}<span className="pill-count">{data.items.filter((c) => !k || (k === "paid") === !!c.paid).length}</span></button>)}
      </div>
      <div className="orders-bar">
        <label className="check"><input type="checkbox" checked={listed.length > 0 && marked.length === listed.length} disabled={!listed.length} onChange={() => setTicked(marked.length === listed.length ? new Set() : new Set(listed.map((c) => c.id)))} data-testid="closing-tick-all" />
          {marked.length ? `${marked.length} clôture(s) cochée(s)` : "Tout cocher"}</label>
        {marked.length > 0 && <div className="flex gap-2 flex-wrap items-center">
          {toPay.length > 0 && <><input className="input orders-select" type="date" max={todayTn()} value={day} onChange={(e) => setDay(e.target.value)} aria-label="Date du paiement" title="Date du paiement" data-testid="closing-pay-date" />
            <button type="button" className="btn btn-primary btn-sm" disabled={paying || !day} onClick={() => mark(toPay, day)} data-testid="closing-pay"><CheckCircle2 size={14} /> Marquer payé ({toPay.length})</button></>}
          {toUndo.length > 0 && <button type="button" className="btn btn-ghost btn-sm" disabled={paying} onClick={() => mark(toUndo, null)} data-testid="closing-unpay"><Undo2 size={14} /> Annuler le paiement ({toUndo.length})</button>}
        </div>}
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table" data-testid="closing-history">
          <thead><tr><th></th><th>Clôture</th><th>Date</th><th>Personne</th><th className="text-right">Pièces</th><th className="text-right">Ventes</th><th className="text-right">Total achat</th><th className="text-right">Bénéfice partagé</th><th>Partage</th><th>Paiement</th></tr></thead>
          <tbody>
            {listed.map((c) => (
              <tr key={c.id} data-testid={`closing-row-${c.id}`}><td><input type="checkbox" className="order-check" checked={ticked.has(c.id)} onChange={() => setTicked((s) => { const n = new Set(s); n.has(c.id) ? n.delete(c.id) : n.add(c.id); return n; })} aria-label={`Cocher ${c.number}`} data-testid={`closing-tick-${c.id}`} /></td><td><button className="mono y underline" onClick={() => setOpenId(c.id)}>{c.number}</button><div className="meta">{c.label}</div></td><td className="whitespace-nowrap">{fmtDate(c.date)}</td><td>{c.person}</td>
                <Figures t={c.totals} shares={c.shares} /><td><Payment paid={c.paid} /></td></tr>
            ))}
            {!listed.length && <tr><td colSpan={10} className="meta text-center" style={{ padding: 24 }}>{data.items.length ? "Aucune clôture dans cet état" : "Aucune clôture pour l'instant."}</td></tr>}
          </tbody>
          {counted.length > 0 && <tfoot data-testid="closing-history-total"><tr><td colSpan={4}>Total · {counted.length} clôture(s){marked.length > 0 && " cochée(s)"}</td><Figures t={history} shares={history.shares} /><td></td></tr></tfoot>}
        </table>
      </div>
      {cashing && <ClosingForm ids={chosen.map((p) => p.id)} onClose={() => setCashing(false)} onSaved={() => { setCashing(false); setPicked(new Set()); load(); }} />}
      {openId && <ClosingDetail key={openId} id={openId} onClose={close} onDeleted={() => { close(); load(); }} />}
    </div>
  );
}
