import { useEffect, useState } from "react";
import { toast } from "sonner";
import { X, Phone, MessageCircle, Package, Mail, Copy, Printer, ExternalLink, Check, Send, Ban, RotateCcw, Award, Undo2, Trash2, CreditCard, Link2, Pencil } from "lucide-react";
import { useAuthedApi, tnd, cashDue, pts, imgUrl, STATUS_LABELS, CREDIT_STATUS_LABELS, addressLine, apiError, can } from "@/lib/api";
import { FLOW, NEXT_STEP, nextLabel, itemRef, waLink, fmtDate, printSlips, notifFailures, notifSentVia } from "@/pages/admin/orderUtils";
import { CreditPicker } from "@/pages/admin/AttachCredit";
import EditItems from "@/pages/admin/EditItems";
import RiskBadge from "@/pages/admin/RiskBadge";
import DiscountPanel from "@/pages/admin/DiscountPanel";
import CollectPanel from "@/pages/admin/CollectPanel";
import ShipmentPanel from "@/pages/admin/ShipmentPanel";
import ProductLink from "@/pages/admin/ProductLink";

const NO_DELIVERY = { carrier: "", tracking_number: "", tracking_url: "", expected_date: "", note: "" };

// US-05.6: items brought back after delivery: put back in stock unless damaged, their loyalty points are taken back
function Returns({ order: o, onUpdated }) {
  const api = useAuthedApi();
  const [qty, setQty] = useState(o.items.map((i) => i.returned_qty || 0));
  const [damaged, setDamaged] = useState(o.items.map((i) => i.damaged_qty || 0));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setQty(o.items.map((i) => i.returned_qty || 0)); setDamaged(o.items.map((i) => i.damaged_qty || 0)); }, [o]);
  const changed = qty.some((q, k) => q !== (o.items[k].returned_qty || 0) || Math.min(q, damaged[k]) !== (o.items[k].damaged_qty || 0));
  const put = (list, k, max, value) => list.map((x, j) => (j === k ? Math.max(0, Math.min(max, Number(value) || 0)) : x));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      onUpdated(await api("post", `/admin/orders/${o.id}/returns`, { items: qty.map((q, index) => ({ index, qty: q, damaged: Math.min(q, damaged[index]) })), note }));
      setNote("");
      toast.success("Retour enregistré · stock et points fidélité mis à jour");
    } catch (err) { toast.error(apiError(err, "Échec de l'enregistrement du retour")); }
    finally { setBusy(false); }
  };
  return (
    <form onSubmit={save} className="od-box" data-testid="admin-order-returns">
      {o.items.map((i, k) => (
        <div key={k} className="line items-center gap-3">
          <span className="min-w-0"><ProductLink id={i.product_id}>{i.name}</ProductLink>{i.option && ` · ${i.option}`} <span className="meta">(× {i.qty})</span></span>
          <span className="flex items-center gap-2 meta">Retourné
            <input className="input" type="number" min={0} max={i.qty} value={qty[k]} style={{ width: 70, padding: "6px 8px" }}
              onChange={(e) => setQty(put(qty, k, i.qty, e.target.value))} data-testid={`admin-order-return-qty-${k}`} />
            {qty[k] > 0 && <>dont abîmé
              <input className="input" type="number" min={0} max={qty[k]} value={Math.min(qty[k], damaged[k])} style={{ width: 70, padding: "6px 8px" }}
                onChange={(e) => setDamaged(put(damaged, k, qty[k], e.target.value))} data-testid={`admin-order-return-damaged-${k}`} /></>}
          </span>
        </div>
      ))}
      <input className="input mt-2" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Motif du retour (facultatif)" />
      <button className="btn btn-ghost btn-sm mt-2" disabled={busy || !changed} data-testid="admin-order-returns-save"><Undo2 size={13} /> Enregistrer le retour</button>
      {(o.returns || []).length > 0 && (
        <ul className="timeline mt-3">
          {[...o.returns].reverse().map((r, k) => <li key={k} className="meta">{fmtDate(r.at)} · {r.by}{r.note && ` · ${r.note}`}</li>)}
        </ul>
      )}
    </form>
  );
}

// Super admin: deletes the order for good, with what depends on it (shown before confirming)
function DeleteOrder({ order: o, onClose, onDeleted }) {
  const api = useAuthedApi();
  const [p, setP] = useState(null);
  const [form, setForm] = useState({ reason: "", restock: true, force: false, confirm: "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", `/admin/orders/${o.id}/delete-preview`).then(setP).catch((e) => { toast.error(apiError(e)); onClose(); }); }, [api, o.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const live = p?.live_shipments?.length > 0;
  const ok = p && form.confirm.trim().toUpperCase() === o.number.toUpperCase() && form.reason.trim().length >= 3 && (!live || form.force);
  const submit = async (e) => {
    e.preventDefault();
    if (!ok) return;
    setBusy(true);
    try {
      const r = await api("delete", `/admin/orders/${o.id}`, { reason: form.reason, restock: form.restock, force: form.force });
      toast.success(`Commande ${r.number} supprimée${r.restocked_units ? ` · ${r.restocked_units} article(s) remis en stock` : ""}`);
      r.warnings.forEach((w) => toast.warning(w));
      onDeleted(o.id);
    } catch (err) { toast.error(apiError(err, "Suppression impossible")); }
    finally { setBusy(false); }
  };
  const lines = p ? [
    ["Articles remis en stock", p.stock_units ? `${p.stock_units} unité(s)` : "aucun (stock non réservé)"],
    ["Points gagnés retirés au client", p.loyalty_earned ? `${p.loyalty_earned} pts` : "—"],
    ["Points utilisés rendus au client", p.loyalty_redeemed ? `${p.loyalty_redeemed} pts` : "—"],
    ["Lignes d'historique fidélité", p.loyalty_transactions],
    ["Avis client", p.reviews], ["Notifications client", p.notifications], ["Expéditions (locales)", p.shipments],
    ...p.credits.map((c) => [`Crédit ${c.number}`, [CREDIT_STATUS_LABELS[c.status], c.amount > 0 && tnd(c.amount), c.paid > 0 && `payé ${tnd(c.paid)}`].filter(Boolean).join(" · ")]),
    ["Encaissement", p.cash_collected !== null ? tnd(p.cash_collected) : "—"],
    ["Colis retirés des versements reçus", p.settled_parcels || "—"],
  ] : [];
  const paid = p && (p.credits.some((c) => c.paid > 0) || p.cash_collected > 0 || p.settled_parcels > 0);
  return (
    <div className="modal" onClick={onClose} style={{ zIndex: 70 }}>
      <form className="modal-box" onClick={(e) => e.stopPropagation()} onSubmit={submit} data-testid="admin-order-delete">
        <div className="modal-head">
          <h3 className="display" style={{ fontSize: 20 }}>Supprimer {o.number}</h3>
          <button type="button" className="icon-btn" onClick={onClose} title="Fermer"><X size={16} /></button>
        </div>
        <div style={{ padding: "18px 22px" }} className="grid gap-3">
          <div className="od-note">Suppression définitive, sans retour possible. La commande et tout ce qui en dépend sont effacés ; l'action est inscrite au journal d'activité.</div>
          {!p ? <div className="meta">Chargement…</div> : (
            <>
              <div className="od-box grid gap-1">
                <div className="line"><span>Client</span><span>{p.email || "—"}</span></div>
                <div className="line"><span>Statut · total</span><span>{STATUS_LABELS[p.status]} · {tnd(p.total)}</span></div>
                {lines.map(([k, v]) => <div className="line" key={k}><span>{k}</span><span>{v}</span></div>)}
              </div>
              {paid && <div className="od-note" data-testid="admin-order-delete-paid">De l'argent a déjà été reçu pour cette commande : ces paiements seront effacés des crédits et des encaissements. Rien n'est remboursé au client.</div>}
              {live && (
                <label className="check od-note" style={{ display: "flex" }}>
                  <input type="checkbox" checked={form.force} onChange={(e) => setForm({ ...form, force: e.target.checked })} data-testid="admin-order-delete-force" />
                  Expédition encore active chez le transporteur ({p.live_shipments.map((s) => s.barcode || s.status).join(", ")}) : le colis ne sera pas annulé chez lui. Supprimer quand même.
                </label>
              )}
              {p.stock_units > 0 && (
                <label className="check">
                  <input type="checkbox" checked={form.restock} onChange={(e) => setForm({ ...form, restock: e.target.checked })} data-testid="admin-order-delete-restock" />
                  Remettre les {p.stock_units} article(s) en stock
                </label>
              )}
              <input className="input" required minLength={3} maxLength={300} placeholder="Motif de la suppression (journal)" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} data-testid="admin-order-delete-reason" />
              <input className="input" placeholder={`Tape ${o.number} pour confirmer`} value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} data-testid="admin-order-delete-confirm" />
              <div className="flex justify-end gap-2">
                <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Annuler</button>
                <button className="btn btn-primary btn-sm" disabled={!ok || busy} data-testid="admin-order-delete-submit"><Trash2 size={13} /> Supprimer définitivement</button>
              </div>
            </>
          )}
        </div>
      </form>
    </div>
  );
}

const copy = (text, what) => navigator.clipboard.writeText(text).then(() => toast.success(`${what} copié`), () => toast.error("Copie impossible"));

export default function OrderDetail({ order: o, me, notifyDefault, onClose, onUpdated, changeStatus, canDelete = false, onDeleted, onChat, onCredit }) {
  const [deleting, setDeleting] = useState(false);
  const api = useAuthedApi();
  const [notifyClient, setNotifyClient] = useState(notifyDefault);
  const [note, setNote] = useState(o.admin_note || "");
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState(null);

  useEffect(() => { setNote(o.admin_note || ""); }, [o.id, o.admin_note]);
  const [delivery, setDelivery] = useState({ ...NO_DELIVERY, ...o.delivery });
  useEffect(() => { setDelivery({ ...NO_DELIVERY, ...o.delivery }); }, [o.id, o.delivery]);
  const setD = (k) => (e) => setDelivery({ ...delivery, [k]: e.target.value });
  const saveDelivery = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { updated_at, ...body } = delivery;
      onUpdated(await api("patch", `/admin/orders/${o.id}/delivery`, { ...body, expected_date: body.expected_date || null }));
      toast.success("Suivi de livraison enregistré");
    } catch (err) { toast.error(apiError(err, "Échec de l'enregistrement")); }
    finally { setBusy(false); }
  };
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && (deleting ? setDeleting(false) : zoom ? setZoom(null) : onClose());
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, zoom, deleting]);

  const act = async (status) => { setBusy(true); await changeStatus(o, status, notifyClient); setBusy(false); };
  const saveNote = async () => {
    setBusy(true);
    try { onUpdated(await api("patch", `/admin/orders/${o.id}/note`, { note })); toast.success("Note enregistrée"); }
    catch { toast.error("Échec de l'enregistrement"); }
    finally { setBusy(false); }
  };
  const resend = async () => {
    setBusy(true);
    try {
      const u = await api("post", `/admin/orders/${o.id}/notify`);
      onUpdated(u);
      const fresh = (u.notifications || []).slice((o.notifications || []).length);
      notifFailures(fresh).forEach((m) => toast.error(m));
      const via = notifSentVia(fresh);
      if (via) toast.success(`Client prévenu par ${via}`);
    } catch (e) { toast.error(e?.response?.data?.detail || "Envoi impossible"); }
    finally { setBusy(false); }
  };

  const [editing, setEditing] = useState(false); // the articles
  const [attaching, setAttaching] = useState(false); // choosing a credit made without order
  const startCredit = async () => {
    setBusy(true);
    try { onCredit((await api("post", "/admin/credits", { order_id: o.id })).id); }
    catch (e) { toast.error(apiError(e, "Crédit impossible")); setBusy(false); }
  };

  const c = o.customer;
  const step = FLOW.indexOf(o.status);
  const history = o.history?.length ? o.history : [{ status: "en_attente", at: o.created_at, by: "client" }];
  const units = o.items.reduce((s, i) => s + i.qty, 0);

  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer order-drawer" data-testid={`admin-order-detail-${o.number}`}>
        <div className="drawer-head">
          <div>
            <h3 className="mono y">{o.number}</h3>
            <div className="meta">{fmtDate(o.created_at)} · {o.payment === "cash_on_delivery" ? "Paiement à la livraison" : o.payment}</div>
          </div>
          <div className="flex gap-2">
            <button className="icon-btn" onClick={() => { if (!printSlips([o])) toast.error("Autorise les fenêtres pop-up pour imprimer"); }} title="Imprimer le bon de livraison"><Printer size={15} /></button>
            {canDelete && <button className="icon-btn" onClick={() => setDeleting(true)} title="Supprimer la commande (super admin)" data-testid="admin-order-delete-open"><Trash2 size={15} /></button>}
            <button className="icon-btn" onClick={onClose} title="Fermer" data-testid="admin-order-detail-close"><X size={16} /></button>
          </div>
        </div>

        <div className="drawer-body">
          {/* Status stepper */}
          <div className={`stepper ${o.status === "annulee" ? "cancelled" : ""}`}>
            {FLOW.map((s, k) => (
              <div key={s} className={`stepper-step ${k <= step ? "done" : ""} ${k === step ? "current" : ""}`}>
                <span className="dot">{k < step || (k === step && s === "livree") ? <Check size={11} /> : k + 1}</span>
                <span className="lbl">{STATUS_LABELS[s]}</span>
              </div>
            ))}
          </div>
          {o.status === "annulee" && <div className="status annulee inline-block mt-2">Commande annulée · stock remis en vente</div>}

          <div className="flex gap-2 flex-wrap mt-4">
            {NEXT_STEP[o.status] && (
              <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => act(NEXT_STEP[o.status])} data-testid="admin-order-detail-next"><Check size={13} /> {nextLabel(o)}</button>
            )}
            {o.status === "confirmee" && (
              <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => act("en_preparation")} data-testid="admin-order-detail-prepare"><Package size={13} /> En préparation</button>
            )}
            {o.status !== "annulee" && o.status !== "livree" && (
              <button className="btn btn-ghost btn-sm danger" disabled={busy} onClick={() => act("annulee")} data-testid="admin-order-detail-cancel"><Ban size={13} /> Annuler</button>
            )}
            {o.status === "annulee" && (
              <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => act("en_attente")}><RotateCcw size={13} /> Réactiver</button>
            )}
            <select className="input orders-select" value={o.status} disabled={busy} onChange={(e) => act(e.target.value)} title="Choisir un statut">
              {Object.entries(STATUS_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <label className="check mt-3">
            <input type="checkbox" checked={notifyClient} onChange={(e) => setNotifyClient(e.target.checked)} />
            Prévenir le client lors du changement de statut <span className="meta">({o.whatsapp_consent?.accepted === false ? "WhatsApp refusé par le client" : `WhatsApp ${c.phone}`}{o.email ? ` · ${o.email}` : ""})</span>
          </label>

          {/* Customer */}
          <h4 className="od-title">Client</h4>
          <div className="od-box">
            <div><b>{c.full_name}</b></div>
            <div className="mono mt-1">{c.phone} <RiskBadge risk={o.risk} /></div>
            <div className="meta mt-1">{addressLine(c)}</div>
            {o.pickup_point && (o.pickup_point.hours || o.pickup_point.phone) && <div className="meta">{[o.pickup_point.hours, o.pickup_point.phone].filter(Boolean).join(" · ")}</div>}
            {o.email && <div className="meta">{o.email}</div>}
            {o.whatsapp_consent && <div className="meta" data-testid="admin-order-consent">Suivi WhatsApp {o.whatsapp_consent.accepted ? "accepté" : "refusé"} le {fmtDate(o.whatsapp_consent.at)}{o.whatsapp_consent.source === "admin" ? ` · noté par ${o.whatsapp_consent.by}` : ""}</div>}
            {c.note && <div className="od-note mt-2"><b>Note du client :</b> {c.note}</div>}
            <div className="flex gap-2 flex-wrap mt-3">
              <a className="btn btn-ghost btn-sm" href={`tel:${c.phone}`}><Phone size={13} /> Appeler</a>
              {onChat && <button className="btn btn-ghost btn-sm" onClick={() => onChat(c.phone)} data-testid="admin-order-chat"><MessageCircle size={13} /> Conversation</button>}
              <a className="btn btn-sm btn-wa" href={waLink(o)} target="_blank" rel="noreferrer" data-testid="admin-order-whatsapp"><MessageCircle size={13} /> WhatsApp</a>
              {o.email && <a className="btn btn-ghost btn-sm" href={`mailto:${o.email}?subject=${encodeURIComponent(`Votre commande WMARKET ${o.number}`)}`}><Mail size={13} /> E-mail</a>}
              <button className="btn btn-ghost btn-sm" onClick={() => copy(`${c.full_name}\n${c.phone}\n${addressLine(c)}`, "Adresse")}><Copy size={13} /> Adresse</button>
            </div>
            <div className="wa-templates mt-3">
              <span className="meta">Messages WhatsApp prêts :</span>
              {Object.keys(STATUS_LABELS).map((s) => (
                <a key={s} className={`pill pill-sm ${s === o.status ? "active" : ""}`} href={waLink(o, s)} target="_blank" rel="noreferrer">{STATUS_LABELS[s]}</a>
              ))}
            </div>
          </div>

          {/* Items */}
          <h4 className="od-title flex justify-between items-center gap-2"><span>Articles <span className="meta">({units} unité{units > 1 ? "s" : ""})</span></span>
            {!editing && o.status !== "annulee" && <button type="button" className="btn btn-ghost btn-sm" disabled={!!o.cash_collected} title={o.cash_collected ? "Commande encaissée : annule d'abord l'encaissement" : undefined} onClick={() => setEditing(true)} data-testid="admin-order-edit-items"><Pencil size={12} /> Modifier / ajouter</button>}</h4>
          {editing && <EditItems key={`e-${o.id}-${o.total}`} order={o} onClose={() => setEditing(false)} onUpdated={onUpdated} />}
          <div className="od-items" style={editing ? { display: "none" } : undefined}>
            {o.items.map((i, k) => (
              <div className="od-item" key={k} data-testid={`admin-order-item-${itemRef(i)}`}>
                <button className="od-img" onClick={() => setZoom(i)} title="Agrandir l'image"><img src={imgUrl(i.image)} alt={i.name} /></button>
                <div className="min-w-0">
                  {i.brand && <div className="brand">{i.brand}</div>}
                  <div className="od-name"><ProductLink id={i.product_id}>{i.name}</ProductLink></div>
                  <div className="flex gap-2 flex-wrap items-center mt-1">
                    <button className="ref-chip" onClick={() => copy(itemRef(i), "Référence")} title="Identifiant unique du produit — cliquer pour copier">{itemRef(i)}</button>
                    {i.option && <span className="opt-chip">{i.option}</span>}
                    {i.returned_qty > 0 && <span className="opt-chip">{i.returned_qty} retourné{i.returned_qty > 1 ? "s" : ""}</span>}
                    {i.loyalty_eligible === false && <span className="meta">sans points</span>}
                    <a className="meta od-link" href={`/produit/${i.product_id}`} target="_blank" rel="noreferrer">Boutique <ExternalLink size={11} /></a>
                  </div>
                </div>
                <div className="text-right mono whitespace-nowrap">
                  <div className="meta">{i.qty} × {tnd(i.price)}</div>
                  <div style={{ fontWeight: 700 }}>{tnd(i.price * i.qty)}</div>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-2">
            <div className="line"><span>Sous-total</span><span>{tnd(o.subtotal)}</span></div>
            <div className="line"><span>{o.pickup_point ? (o.pickup_point.type === "boutique" ? "Retrait en boutique" : `Point relais ${o.pickup_point.name}`) : "Livraison"}</span><span>{o.delivery_fee ? tnd(o.delivery_fee) : o.pickup_point ? "Gratuit" : "Offerte"}</span></div>
            {o.loyalty_discount > 0 && <div className="line"><span>Réduction fidélité · {pts(o.loyalty?.points_used)}</span><span>−{tnd(o.loyalty_discount)}</span></div>}
            {o.promo_discount > 0 && <div className="line"><span>Code promo · {o.promo?.code}</span><span>−{tnd(o.promo_discount)}</span></div>}
            {o.admin_discount > 0 && <div className="line"><span>Remise{o.admin_discount_rule?.type === "pourcent" && ` de ${o.admin_discount_rule.value} %`}</span><span data-testid="admin-order-discount">−{tnd(o.admin_discount)}</span></div>}
            {o.credit && <div className="line"><span>Payé à crédit · {o.credit.number}</span><span>−{tnd(o.credit.amount)}</span></div>}
            <div className="line total"><span>{o.cash_collected ? "Encaissé" : "À encaisser"}</span><b data-testid="admin-order-cash-due">{tnd(cashDue(o))}</b></div>
            {o.credit_request && <div className="od-note mt-2" data-testid="admin-order-credit-request">Le client demande à payer {o.credit_request.split ? `en ${o.credit_request.split} fois` : "à crédit"} : en attente de ta réponse.{" "}
              {onCredit && <button className="y" onClick={() => onCredit(o.credit_request.id)}>Répondre</button>}</div>}
            {onCredit && !o.credit_request && (o.credit ? <button className="btn btn-ghost btn-sm mt-2" onClick={() => onCredit(o.credit.id)}><CreditCard size={13} /> Ouvrir le crédit</button>
              : o.status !== "annulee" && !o.cash_collected && <button className="btn btn-ghost btn-sm mt-2 mr-2" disabled={busy} onClick={startCredit} data-testid="admin-order-credit"><CreditCard size={13} /> Vendre à crédit</button>)}
            {can(me, "credits.manage") && !o.credit && !o.credit_request && o.status !== "annulee" && !o.cash_collected && (
              <button className="btn btn-ghost btn-sm mt-2" aria-expanded={attaching} onClick={() => setAttaching(!attaching)} data-testid="admin-order-attach-credit"><Link2 size={13} /> Rattacher un crédit existant</button>)}
            {attaching && !o.credit && <CreditPicker order={o} onAttached={(credit) => { setAttaching(false); onUpdated({ ...o, credit }); }} />}
            {can(me, "orders.discount") && <DiscountPanel key={`d-${o.id}`} order={o} onUpdated={onUpdated} />}
          </div>

          {can(me, "finance.view") && o.status !== "annulee" && <>
            <h4 className="od-title">Encaissement</h4>
            <CollectPanel key={o.id} order={o} me={me} notify={notifyClient} onUpdated={onUpdated} /></>}

          {/* Loyalty points */}
          <h4 className="od-title">Fidélité</h4>
          <div className="meta" data-testid="admin-order-loyalty">
            <Award size={13} className="inline y" />{" "}
            {o.status === "annulee" ? "Commande annulée : aucun point gagné, points utilisés rendus au client."
              : o.status === "livree" ? `${pts(o.loyalty_points)} crédités au client.`
              : `${pts(o.loyalty_points)} seront crédités à la livraison.`}
          </div>
          {o.status === "livree" && can(me, "stock.manage") && (
            <>
              <h4 className="od-title">Retour d'articles <span className="meta">(remis en stock sauf les abîmés ; points retirés)</span></h4>
              <Returns order={o} onUpdated={onUpdated} />
            </>
          )}

          {/* Carrier: First Delivery shipment (its states are kept apart from the order status) */}
          {can(me, "shipping.manage") && o.pickup_point?.type !== "boutique" && <><h4 className="od-title">Expédition First Delivery</h4>
          <ShipmentPanel order={o} onUpdated={onUpdated} /></>}

          {/* Delivery details: shown to the client in their order tracking */}
          <h4 className="od-title">Suivi de livraison <span className="meta">(visible par le client)</span></h4>
          <form className="grid sm:grid-cols-2 gap-x-3" onSubmit={saveDelivery} data-testid="admin-order-delivery-form">
            <div className="field"><label>Transporteur</label><input className="input" maxLength={80} value={delivery.carrier} onChange={setD("carrier")} placeholder="Aramex, livreur WMARKET…" /></div>
            <div className="field"><label>N° de suivi</label><input className="input" maxLength={80} value={delivery.tracking_number} onChange={setD("tracking_number")} /></div>
            <div className="field"><label>Lien de suivi</label><input className="input" type="url" maxLength={500} value={delivery.tracking_url} onChange={setD("tracking_url")} placeholder="https://…" /></div>
            <div className="field"><label>Livraison prévue</label><input className="input" type="date" value={delivery.expected_date || ""} onChange={setD("expected_date")} /></div>
            <div className="field sm:col-span-2"><label>Message au client</label><input className="input" maxLength={500} value={delivery.note} onChange={setD("note")} placeholder="Ex. : le livreur t'appelle avant de passer" /></div>
            <button className="btn btn-ghost btn-sm w-fit" disabled={busy} data-testid="admin-order-delivery-save">Enregistrer le suivi</button>
          </form>

          {/* Internal note */}
          <h4 className="od-title">Note interne <span className="meta">(invisible pour le client)</span></h4>
          <textarea className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ex. : client rappelé, livraison prévue mardi…" data-testid="admin-order-note" />
          <button className="btn btn-ghost btn-sm mt-2" disabled={busy || note === (o.admin_note || "")} onClick={saveNote}>Enregistrer la note</button>

          {/* History */}
          <h4 className="od-title">Historique</h4>
          <ol className="timeline">
            {[...history].reverse().map((h, k) => (
              <li key={k}><span className={`status ${h.status}`}>{STATUS_LABELS[h.status]}</span> <span className="meta">{fmtDate(h.at)} · {h.by === "client" ? "commande passée par le client" : h.action === "creee_admin" ? `commande saisie par ${h.by} (${o.preorder ? `précommande ${o.preorder.number}` : "client sans compte"})` : h.by}</span></li>
            ))}
          </ol>

          {o.edits?.length > 0 && <details className="mt-2" data-testid="admin-order-edits">
            <summary className="meta cursor-pointer">Modifications des articles ({o.edits.length})</summary>
            <ol className="timeline mt-2">
              {[...o.edits].reverse().map((e, k) => <li key={k}><b>{tnd(e.total_before)} → {tnd(e.total_after)}</b> <span className="meta">{fmtDate(e.at)} · {e.by}{e.reason && ` · ${e.reason}`}</span>{e.changes.map((x) => <div className="text-sm" key={x}>{x}</div>)}</li>)}
            </ol>
          </details>}

          {/* Notifications */}
          <h4 className="od-title flex justify-between items-center">
            <span>Notifications</span>
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={resend} title="Renvoyer au client le statut actuel par e-mail et WhatsApp" data-testid="admin-order-resend"><Send size={12} /> Renvoyer au client</button>
          </h4>
          {(o.notifications || []).length === 0 ? (
            <div className="meta">Aucune notification envoyée.</div>
          ) : (
            <ul className="timeline">
              {[...o.notifications].reverse().map((n, k) => (
                <li key={k}>
                  <span className={`notif-chip ${n.ok ? "ok" : "ko"}`}>{n.channel === "whatsapp" ? "WhatsApp" : n.channel === "email" ? "E-mail" : n.channel} {n.ok ? "envoyé" : "échec"}</span>{" "}
                  <span className="meta">{fmtDate(n.at)} · {n.to}{n.error ? ` · ${n.error}` : ""}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </aside>

      {deleting && <DeleteOrder order={o} onClose={() => setDeleting(false)} onDeleted={onDeleted} />}
      {zoom && (
        <div className="modal" onClick={() => setZoom(null)} style={{ zIndex: 70, alignItems: "center" }}>
          <div className="zoom-box" onClick={(e) => e.stopPropagation()}>
            <img src={imgUrl(zoom.image)} alt={zoom.name} />
            <div className="flex justify-between items-center gap-3 mt-3">
              <div><div className="od-name"><ProductLink id={zoom.product_id}>{zoom.name}</ProductLink>{zoom.option && ` · ${zoom.option}`}</div><span className="ref-chip">{itemRef(zoom)}</span></div>
              <button className="icon-btn" onClick={() => setZoom(null)}><X size={16} /></button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
