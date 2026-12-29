import { useState } from "react";
import { toast } from "sonner";
import { Banknote, Undo2 } from "lucide-react";
import { useAuthedApi, apiError, cashDue, fmtDate, tnd, todayTn, PAYMENT_LABELS } from "@/lib/api";

// Same rule as the server: these parcels are paid to the carrier (not the returned, 5/30/31, nor the deleted ones, 6)
const withCarrier = (s) => !!s && ["sending", "sent", "unknown"].includes(s.status) && ![5, 6, 30, 31].includes(s.state_code);

/** Money received by the shop for an order without carrier. Taken before the delivery, the order becomes « Livrée ». */
export default function CollectPanel({ order: o, notify, onUpdated }) {
  const api = useAuthedApi();
  const [f, setF] = useState(null); // null = closed
  const [busy, setBusy] = useState(false);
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
      <div className="od-box mt-3" data-testid="admin-order-collected">
        <div className="line"><span><span className="status livree">Encaissée</span> {PAYMENT_LABELS[c.method] || ""}</span><b>{tnd(c.amount ?? cashDue(o))}</b></div>
        {c.fee_removed > 0 && <div className="meta">Retrait en boutique : {tnd(c.fee_removed)} de livraison retirés</div>}
        <div className="meta">{fmtDate(c.date || c.at)} · {c.by}{c.note && ` · ${c.note}`}</div>
        <button className="btn btn-ghost btn-sm mt-2" disabled={busy} data-testid="admin-order-collect-undo"
          onClick={() => window.confirm(`Annuler l'encaissement de ${o.number} ?`) && send({ collected: false }, "Encaissement annulé")}><Undo2 size={13} /> Annuler l'encaissement</button>
      </div>
    );
  }
  if (o.status === "annulee" || cashDue(o) <= 0 || withCarrier(o.shipment)) return null;
  const deliver = o.status !== "livree";
  const due = Math.round((cashDue(o) - (f?.pickup ? o.delivery_fee : 0)) * 1000) / 1000;
  if (!f) return <button className="btn btn-ghost btn-sm mt-2" onClick={() => setF({ method: "especes", date: todayTn(), note: "", pickup: deliver && o.delivery_fee > 0 && !o.pickup_point })} data-testid="admin-order-collect-open"><Banknote size={13} /> Encaisser sans livraison</button>;
  return (
    <form className="od-box mt-3" data-testid="admin-order-collect-form"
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
