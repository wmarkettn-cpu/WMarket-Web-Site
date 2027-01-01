import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, Ban, CalendarClock, Check, Download, FileText, Link2, MessageCircle, Paperclip, Percent, Phone, Plus, Receipt, Send, Trash2, X } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, fmtDateTime, imgUrl, tnd, todayTn, CREDIT_DOC_LABELS, CREDIT_ROW_LABELS, CREDIT_ROW_TONES, CREDIT_STATUS_LABELS, CREDIT_TONES, PAYMENT_LABELS, STATUS_LABELS } from "@/lib/api";
import { OrderPicker } from "@/pages/admin/AttachCredit";
import { MoneyState } from "@/pages/admin/CollectPanel";
import OrderLink from "@/pages/admin/OrderLink";
import ProductLink from "@/pages/admin/ProductLink";
import CreditPlan, { milli, newPlan, planBody } from "@/pages/admin/CreditPlan";
import { notifFailures, notifSentVia, waPhone } from "@/pages/admin/orderUtils";

export const CREDITS_URL = "/admin/credits";
const FILE_TYPES = "application/pdf,image/jpeg,image/png,image/webp,image/gif,image/avif";
const ACTIONS = {
  demande: "Demande créée", acceptation: "Crédit accepté", refus: "Demande refusée", echeancier: "Échéancier modifié", paiement: "Paiement reçu", paiement_annule: "Paiement annulé",
  import: "Repris du fichier Excel", solde: "Crédit soldé", remise: "Remise accordée", annulation: "Crédit annulé", document_ajoute: "Document ajouté", document_retire: "Document retiré",
  rattachement: "Rattaché à une commande", detachement: "Détaché de la commande",
};
const MESSAGE_KINDS = { acceptation: "Accord", refus: "Refus", paiement: "Paiement reçu", echeancier: "Nouvelles dates", rappel: "Rappel", retard: "Retard", bilan: "Bilan des crédits", libre: "Message" };

export const saveBlob = (blob, name) => {
  const a = document.createElement("a");
  a.href = window.URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => window.URL.revokeObjectURL(a.href), 60000);
};

export const Tell = ({ value, onChange }) => <div className="mb-3"><label className="check"><input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} data-testid="credit-notify" /> Prévenir le client</label></div>;

/** Answer to a request: how much, how it is paid, or why not. */
function Decision({ c, act }) {
  const [amount, setAmount] = useState(c.order?.total ?? c.order_total);
  const [plan, setPlan] = useState(() => newPlan(c.order?.total ?? c.order_total, "echeancier", c.split || 3));
  const [note, setNote] = useState("");
  const [tell, setTell] = useState(true);
  const [override, setOverride] = useState(false);
  const [reason, setReason] = useState(null); // refusing: the reason being typed
  const total = c.order?.total ?? c.order_total;
  const over = c.client.limit !== null && milli(c.client.balance) + milli(amount) > milli(c.client.limit);
  const body = planBody(plan, amount);
  const bad = !milli(amount) || milli(amount) > milli(total);
  if (reason !== null) return (
    <form className="od-box" onSubmit={(e) => { e.preventDefault(); act("refuse", { reason, notify: tell }, "Demande refusée"); }}>
      <div className="field"><label htmlFor="credit-reason">Motif du refus (visible par le client)</label><textarea id="credit-reason" className="input" rows={2} required minLength={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} data-testid="credit-refuse-reason" /></div>
      <Tell value={tell} onChange={setTell} />
      <button className="btn btn-primary btn-sm mr-2" data-testid="credit-refuse-save">Refuser la demande</button><button type="button" className="btn btn-ghost btn-sm" onClick={() => setReason(null)}>Retour</button>
    </form>
  );
  return (
    <form className="od-box" onSubmit={(e) => { e.preventDefault(); act("accept", { ...body, amount: Number(amount), override, note, notify: tell }, "Crédit accepté"); }} data-testid="credit-decision">
      <div className="field"><label htmlFor="credit-amount">Montant à crédit (DT), sur {tnd(total)}</label>
        <input id="credit-amount" className="input" type="number" min={0.001} max={total} step="0.001" required value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="credit-amount" />
        <span className="meta">{milli(amount) < milli(total) ? `Le client paie ${tnd((milli(total) - milli(amount)) / 1000)} à la livraison.` : "Rien à payer à la livraison."}</span></div>
      <CreditPlan total={amount} plan={plan} setPlan={setPlan} />
      <div className="field mt-3"><label htmlFor="credit-note">Note interne</label><input id="credit-note" className="input" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      {over && <label className="check od-note mb-3" style={{ display: "flex" }}><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} data-testid="credit-override" /> Plafond de {tnd(c.client.limit)} dépassé ({tnd(c.client.balance)} déjà dus). Accorder quand même.</label>}
      <Tell value={tell} onChange={setTell} />
      <button className="btn btn-primary btn-sm mr-2" disabled={!body || bad || (over && !override)} data-testid="credit-accept"><Check size={13} /> Accorder</button>
      <button type="button" className="btn btn-ghost btn-sm danger" onClick={() => setReason("")} data-testid="credit-refuse"><Ban size={13} /> Refuser</button>
    </form>
  );
}

/** `all`: everything that is left, at once. */
function PaymentForm({ c, act, all = false }) {
  const first = all ? c.balance : c.late_amount || c.next_due?.amount || c.balance;
  const [f, setF] = useState({ amount: first, date: todayTn(), method: "especes", reference: "", note: "" });
  const [tell, setTell] = useState(true);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const settles = milli(f.amount) === milli(c.balance);
  return (
    <form className="od-box mb-3" onSubmit={(e) => { e.preventDefault(); act("payments", { ...f, amount: Number(f.amount), notify: tell }, settles ? "Crédit soldé" : "Paiement enregistré"); }} data-testid="credit-payment-form">
      {all && <p className="meta mb-3">Encaisse tout le reste d'un coup : toutes les échéances sont payées et le crédit est soldé.</p>}
      <div className="grid sm:grid-cols-2 gap-x-3">
        <div className="field"><label htmlFor="pay-amount">Montant reçu (DT)</label><input id="pay-amount" className="input" type="number" min={0.001} max={c.balance} step="0.001" required value={f.amount} onChange={set("amount")} data-testid="credit-payment-amount" /></div>
        <div className="field"><label htmlFor="pay-date">Date</label><input id="pay-date" className="input" type="date" required max={todayTn()} value={f.date} onChange={set("date")} /></div>
        <div className="field"><label htmlFor="pay-method">Moyen de paiement</label><select id="pay-method" className="input" value={f.method} onChange={set("method")}>{Object.entries(PAYMENT_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div className="field"><label htmlFor="pay-ref">Référence</label><input id="pay-ref" className="input" maxLength={120} placeholder="N° de chèque, virement…" value={f.reference} onChange={set("reference")} /></div>
        <div className="field sm:col-span-2"><label htmlFor="pay-note">Note interne</label><input id="pay-note" className="input" maxLength={300} value={f.note} onChange={set("note")} /></div>
      </div>
      <Tell value={tell} onChange={setTell} />
      <button className="btn btn-primary btn-sm" data-testid="credit-payment-save"><Check size={13} /> {settles ? `Encaisser ${tnd(c.balance)} et solder` : "Enregistrer le paiement"}</button>
    </form>
  );
}

function ReplanForm({ c, act }) {
  const [plan, setPlan] = useState(() => {
    const left = c.rows.filter((r) => r.rest > 0).map((r) => ({ due: r.due < todayTn() ? todayTn() : r.due, amount: r.rest }));
    return left.length ? { mode: "echeancier", due_date: "", installments: left } : { ...newPlan(c.balance, c.mode), due_date: c.due_date || "" };
  });
  const [tell, setTell] = useState(true);
  const body = planBody(plan, c.balance);
  return (
    <form className="od-box mb-3" onSubmit={(e) => { e.preventDefault(); act("plan", { ...body, notify: tell }, "Échéancier modifié"); }}>
      <p className="meta mb-3">Nouvelles dates pour les {tnd(c.balance)} qui restent.</p>
      <CreditPlan total={c.balance} plan={plan} setPlan={setPlan} />
      <div className="mt-3"><Tell value={tell} onChange={setTell} /></div>
      <button className="btn btn-primary btn-sm" disabled={!body} data-testid="credit-plan-save">Enregistrer</button>
    </form>
  );
}

function WaiveForm({ c, act }) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  return (
    <form className="od-box mb-3" onSubmit={(e) => { e.preventDefault(); act("waive", { amount: Number(amount), reason }, "Remise enregistrée"); }}>
      <p className="meta mb-3">Diminue la dette, par exemple après un retour d'article. Les dernières échéances sont réduites.</p>
      <div className="field"><label htmlFor="waive-amount">Montant (DT)</label><input id="waive-amount" className="input" type="number" min={0.001} max={c.balance} step="0.001" required value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="credit-waive-amount" /></div>
      <div className="field"><label htmlFor="waive-reason">Motif</label><input id="waive-reason" className="input" required minLength={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      <button className="btn btn-primary btn-sm">Enregistrer la remise</button>
    </form>
  );
}

/** Messages already sent, newest first, with what became of each. */
export const SentMessages = ({ list }) => (
  <ul className="timeline mt-3">
    {[...list].reverse().map((m, k) => (
      <li key={k}><b>{MESSAGE_KINDS[m.kind] || m.kind}</b> <span className="meta">{fmtDateTime(m.at)} · {m.by}</span>
        <div className="text-sm" style={{ whiteSpace: "pre-line" }}>{m.text}</div>
        {m.site && <span className="notif-chip ok">Site</span>}{" "}
        {m.sent.map((n, i) => <span key={i} className={`notif-chip ${n.ok ? "ok" : "ko"}`} title={n.error}>{n.channel === "whatsapp" ? "WhatsApp" : "E-mail"} {n.ok ? "envoyé" : "échec"}</span>)}
        {m.manual && <span className="meta">WhatsApp ouvert à la main avec ce message.</span>}
        {!m.site && !m.sent.length && !m.manual && <span className="meta">Aucun canal disponible : le client n'a rien reçu.</span>}
      </li>
    ))}
  </ul>
);

function Messages({ c, act }) {
  const [text, setText] = useState("");
  const due = c.late_amount || c.next_due?.amount;
  const wa = text || (due ? `Bonjour ${c.client.name}, petit rappel pour ton crédit WMARKET ${c.number} : ${tnd(due)} ${c.late_amount ? `en retard depuis le ${fmtDate(c.late_since)}` : `à régler avant le ${fmtDate(c.next_due.due)}`}. Reste à payer : ${tnd(c.balance)}.` : `Bonjour ${c.client.name}, au sujet de ton crédit WMARKET ${c.number}.`);
  const send = async (kind) => { if (await act("message", { kind, text }, null)) setText(""); };
  return (
    <>
      <div className="od-box">
        <textarea className="input" rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Écrire au client…" aria-label="Message au client" data-testid="credit-message" />
        <div className="flex gap-2 flex-wrap mt-2">
          <button className="btn btn-primary btn-sm" disabled={!text.trim()} onClick={() => send("libre")} data-testid="credit-message-send"><Send size={13} /> Envoyer</button>
          {c.status === "active" && due > 0 && <button className="btn btn-ghost btn-sm" onClick={() => send("rappel")} data-testid="credit-remind"><CalendarClock size={13} /> Envoyer un rappel</button>}
          {c.client.phone && <a className="btn btn-sm btn-wa" href={`https://wa.me/${waPhone(c.client.phone)}?text=${encodeURIComponent(wa)}`} target="_blank" rel="noreferrer"><MessageCircle size={13} /> Écrire sur WhatsApp</a>}
        </div>
        <p className="meta mt-2">« Envoyer » passe par l'e-mail{c.user_id ? " et les notifications du site" : ""}. Le rappel part aussi sur WhatsApp, une fois son modèle approuvé par Meta.</p>
      </div>
      <SentMessages list={c.messages} />
    </>
  );
}

/** One credit, from the request to the last payment. */
export default function CreditDetail({ me, id, onClose, onChanged, onClient, canDelete = false }) {
  const api = useAuthedApi();
  const [c, setC] = useState(null);
  const [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState(""); // payments | all | plan | waive | order
  const [kind, setKind] = useState("facture");
  const url = `${CREDITS_URL}/${id}`;
  const load = useCallback(() => api("get", url).then(setC).catch((e) => { toast.error(apiError(e)); onClose(); }), [api, url]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  const orderChanged = () => { load(); onChanged(); }; // from its window, opened over this one
  const run = async (fn, done) => {
    setBusy(true);
    try {
      const n = await fn();
      const fresh = n.messages.length > c.messages.length ? n.messages[n.messages.length - 1] : null;
      notifFailures(fresh?.sent).forEach((m) => toast.error(m));
      const via = [fresh?.site && "le site", notifSentVia(fresh?.sent)].filter(Boolean).join(", ");
      if (via) toast.success(`${done ? `${done} · c` : "C"}lient prévenu par ${via}`);
      else if (done) toast.success(done);
      else toast.warning("Aucun canal disponible : le client n'a rien reçu");
      setC(n); setPanel(""); onChanged();
      return n;
    } catch (e) {
      toast.error(apiError(e));
      if (e?.response?.status === 409) load();
      return null;
    } finally { setBusy(false); }
  };
  const act = (action, body, done) => run(() => api("post", `${url}/${action}`, { rev: c.rev, ...body }), done);
  const ask = (action, question, done) => {
    const reason = window.prompt(question);
    if (reason === null) return;
    if (reason.trim().length < 3) { toast.error("Indique un motif"); return; }
    act(action, { reason: reason.slice(0, 300) }, done);
  };
  const erase = async () => {
    const reason = window.prompt(`Supprimer définitivement le crédit ${c.number} ?${c.paid > 0 ? ` Ses paiements (${tnd(c.paid)}) seront effacés aussi, sans remboursement.` : ""}${c.order?.credit ? " La commande reste, avec son total à encaisser." : ""} Motif :`);
    if (reason === null) return;
    if (reason.trim().length < 3) { toast.error("Indique un motif"); return; }
    setBusy(true);
    try {
      await api("delete", url, { rev: c.rev, reason: reason.trim().slice(0, 300) });
      toast.success(`Crédit ${c.number} supprimé`);
      onChanged(); onClose();
    } catch (e) {
      toast.error(apiError(e));
      if (e?.response?.status === 409) load();
      setBusy(false);
    }
  };
  const file = async (path, name) => { try { saveBlob(await api("get", `${url}/${path}`, undefined, { responseType: "blob" }), name); } catch { toast.error("Document indisponible"); } };
  const send = (e) => {
    const x = e.target.files[0];
    e.target.value = "";
    if (!x) return;
    if (x.size > 4 * 1024 * 1024) { toast.error("Fichier trop lourd (max 4 Mo)"); return; }
    const fd = new FormData();
    fd.append("file", x);
    fd.append("kind", kind);
    run(() => api("post", `${url}/files`, fd), "Document ajouté");
  };

  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer order-drawer" data-testid="credit-detail">
        <div className="drawer-head">
          <div><h3 className="mono y">{c?.number || "…"}</h3>{c && <div className="meta">{c.order_number && <>Commande <OrderLink id={c.order?.id} number={c.order_number} me={me} onChanged={orderChanged} /> · </>}{c.article && `${c.article} · `}{fmtDate(c.created_at)}</div>}</div>
          <div className="flex gap-2">
            {canDelete && c && <button className="icon-btn" disabled={busy} onClick={erase} title="Supprimer le crédit (super admin)" data-testid="credit-delete"><Trash2 size={16} /></button>}
            <button className="icon-btn" onClick={onClose} title="Fermer"><X size={16} /></button>
          </div>
        </div>
        {!c ? <div className="drawer-body meta">Chargement…</div> : (
          <div className="drawer-body" style={busy ? { opacity: 0.6, pointerEvents: "none" } : undefined}>
            <div className="flex gap-2 items-center flex-wrap">
              <span className={`status ${CREDIT_TONES[c.status]}`} data-testid="credit-status">{CREDIT_STATUS_LABELS[c.status]}</span>
              {c.late_amount > 0 && <span className="status risk-high"><AlertTriangle size={11} className="inline" /> {tnd(c.late_amount)} en retard de {c.late_days} jour{c.late_days > 1 ? "s" : ""}</span>}
            </div>

            {["active", "soldee"].includes(c.status) && (
              <div className="grid grid-cols-3 gap-3 mt-4">
                {[["Montant initial", c.amount], ["Réglé", c.paid], ["Solde restant", c.balance]].map(([k, v]) => <div className="stat" key={k} style={{ padding: 14 }}><div className="k">{k}</div><div className="v po-v" style={{ fontSize: 20 }}>{tnd(v)}</div></div>)}
              </div>
            )}
            {["active", "soldee"].includes(c.status) && c.article && (c.order_id
              ? <button className="btn btn-ghost btn-sm mt-3" onClick={() => window.confirm(`Détacher ce crédit de la commande ${c.order_number} ? Les ${tnd(c.amount)} redeviennent à encaisser avec la commande. Le crédit et ses paiements restent.`) && act("order/detach", {}, "Crédit détaché de la commande")} data-testid="credit-detach-order"><X size={13} /> Détacher de la commande</button>
              : <button className="btn btn-ghost btn-sm mt-3" aria-expanded={panel === "order"} onClick={() => setPanel(panel === "order" ? "" : "order")} data-testid="credit-open-order"><Link2 size={13} /> Rattacher à une commande</button>)}
            {panel === "order" && !c.order_id && <OrderPicker c={c} onPick={(o, other_client) => act("order", { order_id: o.id, other_client }, `Crédit rattaché à ${o.number}`)} />}
            {c.waived > 0 && <div className="meta mt-2">Remises accordées : {tnd(c.waived)}</div>}
            {c.status === "refusee" && <div className="od-note mt-3">Motif du refus : {c.refusal}</div>}

            {c.order_number && <>
              <h4 className="od-title">Commande</h4>
              <div className="od-box" data-testid="credit-order">
                {!c.order ? <div className="meta">La commande {c.order_number} a été supprimée.</div> : <>
                  <div className="flex gap-2 items-center flex-wrap"><OrderLink id={c.order.id} number={c.order.number} me={me} onChanged={orderChanged} /><span className={`status ${c.order.status}`}>{STATUS_LABELS[c.order.status]}</span><span className="meta">{fmtDate(c.order.created_at)}</span></div>
                  {c.order.items.map((i, k) => (
                    <div key={k} className="flex gap-3 items-center py-2 border-b border-[var(--ligne)]">
                      <img src={imgUrl(i.image)} alt="" className="w-10 h-10 object-cover rounded-sm" />
                      <div className="flex-1 min-w-0 text-sm"><ProductLink id={i.product_id}>{i.name}</ProductLink><div className="meta">{[i.option, `${i.qty} × ${tnd(i.price)}`, i.returned_qty > 0 && `${i.returned_qty} retourné(s)`].filter(Boolean).join(" · ")}</div></div>
                      <span className="mono text-sm">{tnd(Math.round(i.price * i.qty * 1000) / 1000)}</span>
                    </div>
                  ))}
                  <div className="line mt-2"><span>Total de la commande</span><b>{tnd(c.order.total)}</b></div>
                  {c.order.credit && <div className="line"><span>Payé à crédit</span><span>−{tnd(c.order.credit.amount)}</span></div>}
                  {c.order.credit && <div className="line"><span>Hors crédit</span><span>{tnd(c.order.cash_due)}</span></div>}
                  <div className="mt-2"><MoneyState m={c.order.money} /></div>
                </>}
              </div>
            </>}

            <h4 className="od-title">Client</h4>
            <div className="od-box">
              <b>{c.client.name}</b> <span className="tag-note admin">{c.client.user_id ? "Avec compte" : "Sans compte"}</span>
              <div className="mono mt-1">{c.client.phone || <span className="meta">Téléphone à compléter</span>}</div>
              {c.client.email && <div className="meta">{c.client.email}</div>}
              <div className="meta mt-1">Doit {tnd(c.client.balance)} · plafond {c.client.limit === null ? "aucun" : `${tnd(c.client.limit)}, reste ${tnd(c.client.available)}`}</div>
              {c.client.note && <div className="od-note mt-2">{c.client.note}</div>}
              {c.client.same_phone.map((x) => <div key={x.id} className="od-note mt-2">Même téléphone que la fiche « {x.name} », qui doit {tnd(x.balance)}.</div>)}
              <div className="flex gap-2 flex-wrap mt-3">
                {c.client.phone && <a className="btn btn-ghost btn-sm" href={`tel:${c.client.phone}`}><Phone size={13} /> Appeler</a>}
                <button className="btn btn-ghost btn-sm" onClick={() => onClient(c.client_id)} data-testid="credit-open-client">Ouvrir la fiche</button>
              </div>
            </div>

            {c.status === "demande" && <>
              {c.source === "client" && <div className="od-note mt-4">Demandé par le client{c.split && <b> en {c.split} fois</b>}{c.message ? ` : « ${c.message} »` : "."}</div>}
              <h4 className="od-title">Réponse à la demande</h4><Decision key={c.rev} c={c} act={act} /></>}

            {c.status === "active" && <>
              <div className="flex gap-2 flex-wrap mt-4 mb-3">
                {[["payments", "Enregistrer un paiement", Plus], ["all", `Tout encaisser (${tnd(c.balance)})`, Check], ["plan", "Changer les dates", CalendarClock], ["waive", "Remise", Percent]].map(([k, l, Icon]) => (
                  <button key={k} className={`btn btn-sm ${k === "payments" ? "btn-primary" : "btn-ghost"}`} aria-expanded={panel === k} onClick={() => setPanel(panel === k ? "" : k)} data-testid={`credit-open-${k}`}><Icon size={13} /> {l}</button>
                ))}
                {!c.paid && <button className="btn btn-ghost btn-sm danger" onClick={() => ask("cancel", `Annuler ce crédit ?${c.order ? " La commande redevient payable à la livraison." : ""} Motif :`, "Crédit annulé")}><Ban size={13} /> Annuler le crédit</button>}
              </div>
              {panel === "payments" && <PaymentForm key={c.rev} c={c} act={act} />}
              {panel === "all" && <PaymentForm key={`all-${c.rev}`} c={c} act={act} all />}
              {panel === "plan" && <ReplanForm key={c.rev} c={c} act={act} />}
              {panel === "waive" && <WaiveForm key={c.rev} c={c} act={act} />}
            </>}

            {["active", "soldee"].includes(c.status) && <>
              <h4 className="od-title">Échéances</h4>
              {c.rows.length ? (
                <div className="overflow-x-auto"><table className="table"><thead><tr><th>Date</th><th className="text-right">Montant</th><th className="text-right">Reste</th><th>État</th></tr></thead><tbody>
                  {c.rows.map((r) => <tr key={r.due}><td className="whitespace-nowrap">{fmtDate(r.due)}</td><td className="mono text-right">{tnd(r.amount)}</td><td className="mono text-right">{tnd(r.rest)}</td><td><span className={`status ${CREDIT_ROW_TONES[r.status]}`}>{CREDIT_ROW_LABELS[r.status]}</span></td></tr>)}
                </tbody></table></div>
              ) : <div className="meta">Montant libre{c.due_date ? `, tout payer avant le ${fmtDate(c.due_date)}` : ", sans date limite"}.</div>}

              <h4 className="od-title">Paiements</h4>
              {!c.payments.length && <div className="meta">Aucun paiement reçu.</div>}
              {[...c.payments].reverse().map((p) => (
                <div key={p.id} className="line items-center gap-3">
                  <span className="min-w-0" style={p.cancelled ? { opacity: 0.6 } : undefined}>
                    <b className="mono" style={p.cancelled ? { textDecoration: "line-through" } : undefined}>{tnd(p.amount)}</b> · {fmtDate(p.date)} · {PAYMENT_LABELS[p.method]}{p.reference && ` · ${p.reference}`}
                    <div className="meta">{p.by}{p.note && ` · ${p.note}`}{p.cancelled && ` · annulé par ${p.cancelled.by} : ${p.cancelled.reason}`}</div>
                  </span>
                  {!p.cancelled && <span className="whitespace-nowrap">
                    <button className="icon-btn sm mr-1" onClick={() => file(`payments/${p.id}/receipt`, `recu-${c.number}-${p.date}.pdf`)} title="Télécharger le reçu"><Receipt size={13} /></button>
                    <button className="icon-btn sm" onClick={() => ask(`payments/${p.id}/cancel`, `Annuler ce paiement de ${tnd(p.amount)} ? Motif :`, "Paiement annulé")} title="Annuler ce paiement"><X size={13} /></button></span>}
                </div>
              ))}
            </>}

            <h4 className="od-title">Factures et documents</h4>
            {["active", "soldee"].includes(c.status) && <button className="btn btn-ghost btn-sm mb-2" onClick={() => file("pdf", `credit-${c.number}.pdf`)} data-testid="credit-pdf"><Download size={13} /> Fiche de crédit à signer (PDF)</button>}
            {c.documents.map((d) => (
              <div key={d.id} className="line items-center gap-3">
                <button className="min-w-0 text-left" style={{ overflowWrap: "anywhere" }} onClick={() => file(`files/${d.id}`, d.name)} title="Télécharger"><FileText size={13} className="inline" /> <b>{CREDIT_DOC_LABELS[d.kind]}</b> · {d.name}<div className="meta">{fmtDateTime(d.at)} · {d.by}</div></button>
                <button className="icon-btn sm" onClick={() => window.confirm(`Retirer « ${d.name} » ?`) && run(() => api("delete", `${url}/files/${d.id}`), "Document retiré")} title={`Retirer ${d.name}`}><Trash2 size={13} /></button>
              </div>
            ))}
            <div className="flex gap-2 items-center flex-wrap mt-2">
              <select className="input orders-select" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Type de document">{Object.entries(CREDIT_DOC_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
              <label className="btn btn-ghost btn-sm cursor-pointer"><Paperclip size={13} /> Ajouter un fichier<input type="file" hidden accept={FILE_TYPES} onChange={send} data-testid="credit-file" /></label>
              <span className="meta">PDF ou photo, 4 Mo maximum</span>
            </div>

            <h4 className="od-title">Messages de suivi</h4>
            <Messages c={c} act={act} />

            <h4 className="od-title">Historique des opérations</h4>
            <ol className="timeline" data-testid="credit-history">
              {[...c.history].reverse().map((h, k) => (
                <li key={k}><b>{ACTIONS[h.action] || h.action}</b>{h.amount > 0 && ` · ${tnd(h.amount)}`}{h.over_limit && " · au-dessus du plafond"} <span className="meta">{fmtDateTime(h.at)} · {h.by}</span>{h.note && <div className="text-sm">{h.note}</div>}</li>
              ))}
            </ol>
          </div>
        )}
      </aside>
    </>
  );
}
