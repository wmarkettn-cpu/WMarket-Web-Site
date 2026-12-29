import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { CreditCard } from "lucide-react";
import SplitPicker, { splitsFor } from "@/components/account/SplitPicker";
import { useAuthedApi, apiError, fmtDate, tnd, CREDIT_ROW_LABELS, CREDIT_ROW_TONES, CREDIT_STATUS_LABELS, CREDIT_TONES, PAYMENT_LABELS } from "@/lib/api";

/** Asks to pay an order later. Shown on the orders that are not shipped yet, to the clients the shop allows. */
export function AskCredit({ order, offer, onAsked }) {
  const options = splitsFor(order.total, offer.splits, offer.split_min);
  const api = useAuthedApi();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [split, setSplit] = useState(options[0] || null);
  const [busy, setBusy] = useState(false);
  const send = async (e) => {
    e.preventDefault();
    setBusy(true);
    try { onAsked(await api("post", `/orders/${order.id}/credit`, { message, split })); toast.success("Demande envoyée"); } catch (err) { toast.error(apiError(err, "Demande impossible")); } finally { setBusy(false); }
  };
  if (!open) return <button className="track-toggle mt-3" onClick={() => setOpen(true)} data-testid={`account-credit-ask-${order.number}`}><CreditCard size={14} /> {options.length ? "Demander à payer en plusieurs fois" : "Demander à payer à crédit"}</button>;
  return (
    <form className="od-box mt-3" onSubmit={send} data-testid="credit-ask-form">
      {options.length > 0 && <SplitPicker total={order.total} options={options} value={split} onChange={setSplit} />}
      <div className="field"><label htmlFor={`credit-${order.id}`}>{split ? "Un message pour WMARKET ? (facultatif)" : "Comment souhaites-tu payer ? (facultatif)"}</label>
        <textarea id={`credit-${order.id}`} className="input" rows={2} maxLength={500} placeholder="Ex. : le 5 de chaque mois" value={message} onChange={(e) => setMessage(e.target.value)} /></div>
      <p className="meta mb-3">WMARKET étudie ta demande et te répond. En attendant, rien ne change pour ta commande.</p>
      <button className="btn btn-primary btn-sm mr-2" disabled={busy} data-testid="credit-ask-send">Envoyer la demande</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>Fermer</button>
    </form>
  );
}

function Credit({ c, onChange }) {
  const api = useAuthedApi();
  const withdraw = async () => {
    if (!window.confirm("Retirer cette demande de crédit ?")) return;
    try { onChange(await api("post", `/credits/${c.id}/withdraw`)); toast.success("Demande retirée"); } catch (err) { toast.error(apiError(err)); }
  };
  const granted = ["active", "soldee"].includes(c.status);
  return (
    <div className="panel" data-testid={`account-credit-${c.number}`}>
      <div className="flex justify-between items-start gap-3 flex-wrap mb-3">
        <div><div className="mono y" style={{ fontWeight: 700 }}>{c.number}</div><div className="meta">{c.order_number ? `Commande ${c.order_number}` : c.article} · {fmtDate(c.created_at)}{c.split && ` · demandé en ${c.split} fois`}</div></div>
        <span className={`status ${CREDIT_TONES[c.status]}`}>{CREDIT_STATUS_LABELS[c.status]}</span>
      </div>
      {c.status === "demande" && <div className="flex justify-between items-center gap-3 flex-wrap"><span className="meta">WMARKET étudie ta demande.</span><button className="btn btn-ghost btn-sm" onClick={withdraw}>Retirer la demande</button></div>}
      {c.status === "refusee" && c.refusal && <div className="meta">Motif : {c.refusal}</div>}
      {granted && <>
        {c.late_amount > 0 && <div className="od-note mb-3">{tnd(c.late_amount)} en retard depuis le {fmtDate(c.late_since)}. Contacte la boutique pour régler ce montant.</div>}
        <div className="line"><span>Montant initial</span><span>{tnd(c.amount)}</span></div>
        {c.waived > 0 && <div className="line"><span>Remise</span><span>−{tnd(c.waived)}</span></div>}
        <div className="line"><span>Déjà réglé</span><span>{tnd(c.paid)}</span></div>
        <div className="line total"><span>Reste à payer</span><b>{tnd(c.balance)}</b></div>
        {c.rows.length > 0 && <><h4 className="od-title">Échéances</h4>
          {c.rows.map((r) => <div key={r.due} className="line items-center"><span>{fmtDate(r.due)}</span><span className={`status ${CREDIT_ROW_TONES[r.status]}`}>{CREDIT_ROW_LABELS[r.status]}</span><span className="mono">{tnd(r.amount)}</span></div>)}</>}
        {c.status === "active" && c.mode === "libre" && <div className="meta mt-2">Tu paies le montant que tu veux{c.due_date ? `, avant le ${fmtDate(c.due_date)}` : ", à ton rythme"}.</div>}
        {c.payments.length > 0 && <><h4 className="od-title">Paiements</h4>
          {[...c.payments].reverse().map((p) => <div key={p.id} className="line"><span>{fmtDate(p.date)} · {PAYMENT_LABELS[p.method]}</span><span className="mono">{tnd(p.amount)}</span></div>)}</>}
      </>}
    </div>
  );
}

/** On the order itself: where the request stands. Nothing is granted before the shop says so. */
export function CreditState({ c }) {
  if (!c || !["demande", "refusee"].includes(c.status)) return null;
  const what = c.split ? `Paiement en ${c.split} fois` : "Paiement à crédit";
  return (
    <div className="od-note mt-3" data-testid={`account-credit-state-${c.order_number}`}>
      {c.status === "demande" ? `${what} : en attente de la réponse de WMARKET.` : `${what} refusé${c.refusal ? ` : ${c.refusal}` : "."}`} <Link className="y" to="/compte?tab=credits">Voir</Link>
    </div>
  );
}

/** Mon compte > Mes crédits. */
export default function CreditList({ items, onChange }) {
  if (!items) return <div className="meta">Chargement…</div>;
  if (!items.length) return <div className="empty">Aucun crédit pour l'instant.</div>;
  return <div className="grid gap-4">{items.map((c) => <Credit key={c.id} c={c} onChange={onChange} />)}</div>;
}
