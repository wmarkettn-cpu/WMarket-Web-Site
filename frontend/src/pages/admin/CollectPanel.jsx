import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Banknote, Undo2 } from "lucide-react";
import { useAuthedApi, apiError, cashDue, fmtDate, tnd, todayTn, PAYMENT_LABELS } from "@/lib/api";

const STATES = {
  aucun: ["en_attente", "Pas encaissée", (m) => `Aucun encaissement dans Finances · ${tnd(m.due)} à recevoir`],
  encaissee: ["livree", "Encaissée", (m) => [tnd(m.amount), PAYMENT_LABELS[m.method], fmtDate(m.date)].filter(Boolean).join(" · ")],
  verse: ["livree", "Versée par le transporteur", (m) => [tnd(m.amount), m.reference, m.date && fmtDate(m.date)].filter(Boolean).join(" · ")],
  a_recevoir: ["en_attente", "Pas encore versée", (m) => `Livrée par le transporteur le ${fmtDate(m.date)} : ${tnd(m.amount)} pas encore dans Finances`],
  transport: ["expediee", "Chez le transporteur", (m) => `Il encaissera ${tnd(m.due)} à la livraison`],
  credit: ["confirmee", "Payée à crédit", () => "Rien d'autre à encaisser"],
  annulee: ["annulee", "Commande annulée", () => ""],
};
/** Where the money of an order is. `m`: settlements.money_of on the server. */
export const MoneyState = ({ m }) => {
  const [tone, label, text] = STATES[m.state];
  return <div data-testid="order-money" data-state={m.state}><span className={`status ${tone}`}>{label}</span> <span className="meta">{text(m)}</span>
    {m.credit && <div className="meta mt-1">Crédit {m.credit.number} : {tnd(m.credit.paid)} encaissés, {m.credit.rest > 0 ? `reste ${tnd(m.credit.rest)}` : "tout est payé"}</div>}</div>;
};

/** The money the carrier paid for one parcel, entered from its order: a settlement of this parcel only. */
function CarrierForm({ order: o, money: m, onDone, onClose }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ date: todayTn(), amount: String(Math.round((m.amount - m.fee) * 1000) / 1000), reference: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api("post", "/admin/finance/settlements", { ...f, amount: Number(f.amount), fees: Math.max(0, Math.round((m.amount - Number(f.amount)) * 1000) / 1000), shipment_ids: [m.shipment_id] });
      toast.success(`${o.number} : versement enregistré dans Finances`);
      onDone();
    } catch (err) { toast.error(apiError(err, "Échec de l'enregistrement")); setBusy(false); }
  };
  return (
    <form className="mt-3" onSubmit={save} data-testid="order-carrier-form">
      <div className="grid sm:grid-cols-2 gap-x-3">
        <div className="field"><label>Montant reçu (DT)</label><input className="input" type="number" step="any" min="0" max={m.amount} required value={f.amount} onChange={set("amount")} data-testid="order-carrier-amount" /></div>
        <div className="field"><label>Date</label><input className="input" type="date" required max={todayTn()} value={f.date} onChange={set("date")} /></div>
        <div className="field sm:col-span-2"><label>Référence</label><input className="input" maxLength={120} value={f.reference} onChange={set("reference")} placeholder="N° de virement… (facultatif)" /></div>
      </div>
      <div className="meta mb-3">Le client a payé {tnd(m.amount)} au transporteur : la différence est comptée comme frais de livraison. Si le transporteur verse plusieurs colis d'un coup, enregistre-les plutôt ensemble dans Finances → Encaissements.</div>
      <button className="btn btn-primary btn-sm mr-2" disabled={busy} data-testid="order-carrier-save"><Banknote size={13} /> Enregistrer</button>
      <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onClose}>Fermer</button>
    </form>
  );
}

/** The money of an order: what the finances know of it and, when nothing is recorded, the button that records it. Taken by the shop before the
 * delivery, the order becomes « Livrée ». */
export default function CollectPanel({ order: o, notify, onUpdated }) {
  const api = useAuthedApi();
  const [f, setF] = useState(null); // null = closed
  const [m, setM] = useState(null); // where the money is
  const [carrier, setCarrier] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api("get", `/admin/finance/orders/${o.id}/money`).then(setM).catch((e) => toast.error(apiError(e))), [api, o.id]);
  useEffect(() => { load(); }, [load, o.total, o.status, o.cash_collected, o.credit?.amount, o.shipment?.status, o.shipment?.state_code]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const send = async (body, done) => {
    setBusy(true);
    try { onUpdated(await api("post", `/admin/finance/orders/${o.id}/collected`, body)); setF(null); toast.success(done); }
    catch (err) { toast.error(apiError(err, "Échec de l'enregistrement")); }
    finally { setBusy(false); }
  };
  const c = o.cash_collected;
  if (c) {
    return (
      <div className="od-box" data-testid="admin-order-collected">
        <div className="line"><span><span className="status livree">Encaissée</span> {PAYMENT_LABELS[c.method] || ""}</span><b>{tnd(c.amount ?? cashDue(o))}</b></div>
        {c.fee_removed > 0 && <div className="meta">Retrait en boutique : {tnd(c.fee_removed)} de livraison retirés</div>}
        {m?.credit && <div className="meta">Crédit {m.credit.number} : {tnd(m.credit.paid)} encaissés, {m.credit.rest > 0 ? `reste ${tnd(m.credit.rest)}` : "tout est payé"}</div>}
        <div className="meta">{fmtDate(c.date || c.at)} · {c.by}{c.note && ` · ${c.note}`}</div>
        <button className="btn btn-ghost btn-sm mt-2" disabled={busy} data-testid="admin-order-collect-undo"
          onClick={() => window.confirm(`Annuler l'encaissement de ${o.number} ?`) && send({ collected: false }, "Encaissement annulé")}><Undo2 size={13} /> Annuler l'encaissement</button>
      </div>
    );
  }
  if (!m) return <div className="meta">Chargement…</div>;
  if (m.state !== "aucun") {
    return (
      <div className="od-box" data-testid="admin-order-money">
        <MoneyState m={m} />
        {m.state === "a_recevoir" && (carrier ? <CarrierForm order={o} money={m} onClose={() => setCarrier(false)} onDone={() => { setCarrier(false); load(); onUpdated(o); }} />
          : <button type="button" className="btn btn-primary btn-sm mt-3" onClick={() => setCarrier(true)} data-testid="order-carrier-open"><Banknote size={13} /> Créer l'encaissement</button>)}
      </div>
    );
  }
  const deliver = o.status !== "livree";
  const due = Math.round((cashDue(o) - (f?.pickup ? o.delivery_fee : 0)) * 1000) / 1000;
  if (!f) return <div className="od-box"><MoneyState m={m} /><button type="button" className="btn btn-primary btn-sm mt-3" onClick={() => setF({ method: "especes", date: todayTn(), note: "", pickup: deliver && o.delivery_fee > 0 && !o.pickup_point })} data-testid="admin-order-collect-open"><Banknote size={13} /> Créer l'encaissement</button></div>;
  return (
    <form className="od-box" data-testid="admin-order-collect-form"
      onSubmit={(e) => { e.preventDefault(); send({ ...f, collected: true, deliver, notify: deliver && notify }, `${o.number} : ${tnd(due)} encaissés`); }}>
      <div className="line mb-2"><span>Montant reçu</span><b data-testid="admin-order-collect-amount">{tnd(due)}</b></div>
      {o.delivery_fee > 0 && <label className="check mb-3"><input type="checkbox" checked={f.pickup} onChange={(e) => setF({ ...f, pickup: e.target.checked })} data-testid="admin-order-collect-pickup" /> Le client est venu chercher sa commande : retirer {tnd(o.delivery_fee)} de livraison</label>}
      <div className="grid sm:grid-cols-2 gap-x-3">
        <div className="field"><label>Moyen de paiement</label><select className="input" value={f.method} onChange={set("method")} data-testid="admin-order-collect-method">
          {Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div className="field"><label>Date</label><input className="input" type="date" required max={todayTn()} value={f.date} onChange={set("date")} /></div>
        <div className="field sm:col-span-2"><label>Note</label><input className="input" maxLength={300} value={f.note} onChange={set("note")} placeholder="N° de reçu, de chèque… (facultatif)" /></div>
      </div>
      {deliver && <div className="meta mb-3">La commande passera « Livrée » : le client a récupéré ses articles.</div>}
      <div className="flex gap-2 flex-wrap">
        <button className="btn btn-primary btn-sm" disabled={busy} data-testid="admin-order-collect-save"><Banknote size={13} /> {deliver ? "Encaisser et marquer livrée" : "Encaisser"}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setF(null)}>Fermer</button>
      </div>
    </form>
  );
}
