import { useState } from "react";
import { toast } from "sonner";
import { FileText, Paperclip, Percent, Trash2 } from "lucide-react";
import { useAuthedApi, apiError, fmtDateTime, tnd } from "@/lib/api";
import { saveBlob } from "@/pages/admin/CreditDetail";

const ACTIONS = { accordee: "Remise accordée", modifiee: "Remise modifiée", retiree: "Remise retirée", recalculee: "Remise recalculée" };
const FILE_TYPES = "application/pdf,image/jpeg,image/png,image/webp,image/gif,image/avif";

/** Discount the shop gives on an order (backend/discounts.py): amount or percentage, trace and documents. */
export default function DiscountPanel({ order: o, onUpdated }) {
  const api = useAuthedApi();
  const [f, setF] = useState(null); // null = closed
  const [busy, setBusy] = useState(false);
  const url = `/admin/orders/${o.id}/discount`;
  const rule = o.admin_discount_rule;
  const log = o.discount_log || [];
  const base = o.subtotal - (o.loyalty_discount || 0) - (o.promo_discount || 0);
  const amount = !f ? 0 : Math.round(Math.min(base, f.type === "pourcent" ? (base * Number(f.value)) / 100 : Number(f.value)) * 1000) / 1000;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const run = async (fn, done) => {
    setBusy(true);
    try { onUpdated({ credit_request: o.credit_request, ...(await fn()) }); setF(null); toast.success(done); }
    catch (err) { toast.error(apiError(err, "Remise impossible")); }
    finally { setBusy(false); }
  };
  const save = (e) => { e.preventDefault(); run(() => api("post", url, { type: f.type, value: Number(f.value), reason: f.reason }), "Remise enregistrée"); };
  const remove = () => {
    const reason = window.prompt("Retirer la remise ? Motif :");
    if (reason === null) return;
    if (reason.trim().length < 3) { toast.error("Indique un motif"); return; }
    run(() => api("post", `${url}/remove`, { reason: reason.slice(0, 300) }), "Remise retirée");
  };
  const send = (e) => {
    const x = e.target.files[0];
    e.target.value = "";
    if (!x) return;
    if (x.size > 4 * 1024 * 1024) { toast.error("Fichier trop lourd (max 4 Mo)"); return; }
    const fd = new FormData();
    fd.append("file", x);
    run(() => api("post", `${url}/files`, fd), "Document ajouté");
  };
  const open = async (d) => { try { saveBlob(await api("get", `${url}/files/${d.id}`, undefined, { responseType: "blob" }), d.name); } catch { toast.error("Document indisponible"); } };
  const editable = o.status !== "annulee" && !o.cash_collected && !o.credit;
  if (!editable && !log.length) return null;
  return (
    <div className="mt-2" data-testid="admin-order-discount-panel">
      {editable && !f && <div className="flex gap-2 flex-wrap">
        <button className="btn btn-ghost btn-sm" onClick={() => setF({ type: rule?.type || "pourcent", value: rule?.value ?? "", reason: "" })} data-testid="admin-order-discount-open"><Percent size={13} /> {rule ? "Modifier la remise" : "Faire une remise"}</button>
        {rule && <button className="btn btn-ghost btn-sm danger" disabled={busy} onClick={remove} data-testid="admin-order-discount-remove"><Trash2 size={13} /> Retirer</button>}
      </div>}
      {f && (
        <form className="od-box" onSubmit={save} data-testid="admin-order-discount-form">
          <div className="grid sm:grid-cols-2 gap-x-3">
            <div className="field"><label htmlFor="discount-type">Type</label><select id="discount-type" className="input" value={f.type} onChange={set("type")} data-testid="admin-order-discount-type"><option value="pourcent">Pourcentage (%)</option><option value="fixe">Montant fixe (DT)</option></select></div>
            <div className="field"><label htmlFor="discount-value">{f.type === "pourcent" ? "Remise (%)" : "Remise (DT)"}</label><input id="discount-value" className="input" type="number" required min={0.001} max={f.type === "pourcent" ? 100 : base} step="0.001" value={f.value} onChange={set("value")} data-testid="admin-order-discount-value" /></div>
          </div>
          <div className="field"><label htmlFor="discount-reason">Motif (interne)</label><input id="discount-reason" className="input" required minLength={3} maxLength={300} value={f.reason} onChange={set("reason")} data-testid="admin-order-discount-reason" /></div>
          <div className="meta mb-3" data-testid="admin-order-discount-preview">Sur {tnd(base)} d'articles, hors livraison{amount > 0 && ` : −${tnd(amount)}, nouveau total ${tnd(o.total + (o.admin_discount || 0) - amount)}`}.</div>
          <button className="btn btn-primary btn-sm mr-2" disabled={busy} data-testid="admin-order-discount-save">Appliquer</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setF(null)}>Fermer</button>
        </form>
      )}
      {log.length > 0 && <details className="mt-2" data-testid="admin-order-discount-log">
        <summary className="meta cursor-pointer">Historique et documents de la remise</summary>
        <ol className="timeline mt-2">
          {[...log].reverse().map((e) => (
            <li key={e.id}><b>{ACTIONS[e.action]}</b>{e.type && ` · ${e.type === "pourcent" ? `${e.value} %` : tnd(e.value)} (−${tnd(e.amount)})`} <span className="meta">{fmtDateTime(e.at)} · {e.by === "client" ? "client" : e.by}</span>
              <div className="meta">Total {tnd(e.total_before)} → {tnd(e.total_after)} · {e.reason}</div></li>
          ))}
        </ol>
        {(o.discount_documents || []).map((d) => <button key={d.id} className="block text-left mb-2" style={{ overflowWrap: "anywhere" }} onClick={() => open(d)} title="Télécharger"><FileText size={13} className="inline" /> {d.name} <span className="meta">{fmtDateTime(d.at)} · {d.by}</span></button>)}
        <label className="btn btn-ghost btn-sm cursor-pointer"><Paperclip size={13} /> Ajouter un document<input type="file" hidden accept={FILE_TYPES} onChange={send} disabled={busy} data-testid="admin-order-discount-file" /></label> <span className="meta">PDF ou photo, 4 Mo maximum</span>
      </details>}
    </div>
  );
}
