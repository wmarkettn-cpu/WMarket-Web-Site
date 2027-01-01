import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Banknote, Undo2 } from "lucide-react";
import { useAuthedApi, apiError, can, fmtDate, tnd, todayTn, PAYMENT_LABELS } from "@/lib/api";

const round = (n) => Math.round(n * 1000) / 1000;
const STATES = {
  aucun: ["en_attente", "Pas encaissée", (m) => `Aucun encaissement dans Finances · ${tnd(m.due)} à recevoir`],
  encaissee: ["livree", "Encaissée", (m) => [tnd(m.amount), PAYMENT_LABELS[m.method], fmtDate(m.date)].filter(Boolean).join(" · ")],
  verse: ["livree", "Versée par le transporteur", (m) => [tnd(m.amount), m.reference, m.date && fmtDate(m.date)].filter(Boolean).join(" · ")],
  a_recevoir: ["en_attente", "Pas encore versée", (m) => `Livrée par le transporteur le ${fmtDate(m.date)} : ${tnd(m.amount)} pas encore dans Finances`],
  transport: ["expediee", "Chez le transporteur", (m) => `Il encaissera ${tnd(m.due)} à la livraison`],
  credit: ["confirmee", "Payée à crédit", () => "Rien d'autre à encaisser"],
  annulee: ["annulee", "Commande annulée", () => ""],
};
export const MoneyBadge = ({ m }) => <span className={`status ${STATES[m.state][0]}`} data-state={m.state}>{STATES[m.state][1]}</span>;
/** Where the money of an order is. `m`: settlements.money_of on the server. */
export const MoneyState = ({ m }) => {
  const text = STATES[m.state][2];
  return <div data-testid="order-money" data-state={m.state}><MoneyBadge m={m} /> <span className="meta">{text(m)}</span>
    {m.credit && <div className="meta mt-1">Crédit {m.credit.number} : {tnd(m.credit.paid)} encaissés, {m.credit.rest > 0 ? `reste ${tnd(m.credit.rest)}` : "tout est payé"}</div>}</div>;
};

/** Something can be received for this order: its own money, the carrier's, or the rest of its credit. */
export const canCollect = (m, me) => !!m && (["aucun", "a_recevoir"].includes(m.state) || (can(me, "credits.manage") && m.state !== "annulee" && m.credit?.rest > 0));

/** What was received for an order, with its credit, in one go. `order`: id, number, status, delivery_fee, pickup_point. `m`: its money (MoneyState). */
export function CollectForm({ order: o, m, me, notify = false, onDone, onClose }) {
  const api = useAuthedApi();
  const byHand = m.state === "aucun", carrier = m.state === "a_recevoir", rest = can(me, "credits.manage") ? m.credit?.rest || 0 : 0;
  const deliver = byHand && o.status !== "livree";
  const [f, setF] = useState({ own: byHand || carrier, pickup: deliver && o.delivery_fee > 0 && !o.pickup_point && m.due > o.delivery_fee, carrier: carrier ? String(round(m.amount - m.fee)) : "", withCredit: rest > 0, credit: String(rest), method: "especes", date: todayTn(), note: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const own = !f.own ? 0 : byHand ? round(m.due - (f.pickup ? o.delivery_fee : 0)) : Number(f.carrier) || 0;
  const credit = f.withCredit ? round(Number(f.credit) || 0) : 0;
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const n = await api("post", `/admin/finance/orders/${o.id}/money`, { date: f.date, method: f.method, note: f.note, cash: byHand && f.own, pickup: byHand && f.own && f.pickup, carrier: carrier && f.own ? own : null, credit, credit_seen: rest, notify: notify && deliver && f.own });
      toast.success(`${o.number} : ${tnd(round(own + credit))} encaissés`);
      onDone(n);
    } catch (err) { toast.error(apiError(err, "Échec de l'enregistrement")); setBusy(false); }
  };
  return (
    <form onSubmit={save} data-testid="order-collect-form">
      {byHand && <>
        <label className="check line"><span><input type="checkbox" checked={f.own} onChange={set("own")} data-testid="order-collect-own" /> Commande{m.credit && ", hors crédit"}</span><b className="mono" data-testid="order-collect-amount">{tnd(own)}</b></label>
        {f.own && o.delivery_fee > 0 && m.due > o.delivery_fee && <label className="check mb-2 ml-5"><input type="checkbox" checked={f.pickup} onChange={set("pickup")} data-testid="order-collect-pickup" /> Le client est venu chercher sa commande : retirer {tnd(o.delivery_fee)} de livraison</label>}
      </>}
      {carrier && <>
        <label className="check"><input type="checkbox" checked={f.own} onChange={set("own")} data-testid="order-collect-own" /> Versement du transporteur</label>
        {f.own && <div className="field mt-2"><label>Montant reçu du transporteur (DT)</label><input className="input" type="number" step="any" min="0" max={m.amount} required value={f.carrier} onChange={set("carrier")} data-testid="order-collect-carrier" />
          <div className="meta mt-1">Le client lui a payé {tnd(m.amount)} : la différence est comptée comme frais de livraison. S'il verse plusieurs colis d'un coup, enregistre-les plutôt ensemble dans « Colis » de Finances → Encaissements.</div></div>}
      </>}
      {rest > 0 && <>
        <label className="check"><input type="checkbox" checked={f.withCredit} onChange={set("withCredit")} data-testid="order-collect-with-credit" /> Crédit {m.credit.number} <span className="meta">(reste {tnd(rest)})</span></label>
        {f.withCredit && <div className="field mt-2"><label>Montant reçu pour le crédit (DT)</label><input className="input" type="number" step="0.001" min="0.001" max={rest} required value={f.credit} onChange={set("credit")} data-testid="order-collect-credit" /></div>}
      </>}
      <div className="grid sm:grid-cols-2 gap-x-3 mt-3">
        <div className="field"><label>Moyen de paiement</label><select className="input" value={f.method} onChange={set("method")} data-testid="order-collect-method">{Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div className="field"><label>Date</label><input className="input" type="date" required max={todayTn()} value={f.date} onChange={set("date")} /></div>
        <div className="field sm:col-span-2"><label>Note</label><input className="input" maxLength={300} value={f.note} onChange={set("note")} placeholder="N° de reçu, de chèque, de virement… (facultatif)" /></div>
      </div>
      {deliver && f.own && <div className="meta mb-3">La commande passera « Livrée » : le client a récupéré ses articles.</div>}
      <button className="btn btn-primary btn-sm mr-2" disabled={busy || !(f.own || credit > 0)} data-testid="order-collect-save"><Banknote size={13} /> Encaisser {tnd(round(own + credit))}</button>
      <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onClose}>Fermer</button>
    </form>
  );
}

/** The money of an order: what the finances know of it and, when something is missing, the button that records it. Taken by the shop before the
 * delivery, the order becomes « Livrée ». */
export default function CollectPanel({ order: o, me, notify, onUpdated }) {
  const api = useAuthedApi();
  const [m, setM] = useState(null); // where the money is
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api("get", `/admin/finance/orders/${o.id}/money`).then(setM).catch((e) => toast.error(apiError(e))), [api, o.id]);
  useEffect(() => { load(); }, [load, o.total, o.status, o.cash_collected, o.credit?.amount, o.shipment?.status, o.shipment?.state_code]);
  const undo = async () => {
    if (!window.confirm(`Annuler l'encaissement de ${o.number} ?${m?.credit ? " Les paiements du crédit restent." : ""}`)) return;
    setBusy(true);
    try { onUpdated(await api("post", `/admin/finance/orders/${o.id}/collected`, { collected: false })); toast.success("Encaissement annulé"); }
    catch (err) { toast.error(apiError(err, "Échec de l'enregistrement")); }
    finally { setBusy(false); }
  };
  const c = o.cash_collected;
  if (!m) return <div className="meta">Chargement…</div>;
  return (
    <div className="od-box" data-testid={c ? "admin-order-collected" : "admin-order-money"}>
      <MoneyState m={m} />
      {c && <>
        {c.fee_removed > 0 && <div className="meta">Retrait en boutique : {tnd(c.fee_removed)} de livraison retirés</div>}
        <div className="meta">{c.by}{c.note && ` · ${c.note}`}</div></>}
      {open ? <div className="mt-3"><CollectForm key={`${m.state}-${m.due}-${m.credit?.rest}`} order={o} m={m} me={me} notify={notify} onClose={() => setOpen(false)} onDone={(n) => { setOpen(false); load(); onUpdated({ ...n, shipment: o.shipment }); }} /></div>
        : <div className="flex gap-2 flex-wrap mt-3">
          {canCollect(m, me) && <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen(true)} data-testid="order-collect-open"><Banknote size={13} /> {["aucun", "a_recevoir"].includes(m.state) ? "Créer l'encaissement" : "Encaisser le crédit"}{["aucun", "a_recevoir"].includes(m.state) && m.credit?.rest > 0 && " et le crédit"}</button>}
          {c && <button type="button" className="btn btn-ghost btn-sm" disabled={busy} data-testid="admin-order-collect-undo" onClick={undo}><Undo2 size={13} /> Annuler l'encaissement</button>}
        </div>}
    </div>
  );
}
