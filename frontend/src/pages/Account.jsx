import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useUser } from "@clerk/react";
import { toast } from "sonner";
import { Pencil, X, Minus, Plus, Trash2, Check, Truck, ExternalLink, ChevronDown, ChevronUp, Package, MapPin, Heart, Award, CreditCard, Clock, LayoutDashboard } from "lucide-react";
import { useAuthedApi, tnd, cashDue, imgUrl, deliveryFor, STATUS_LABELS, GOUVERNORATS, ORDER_FLOW, addressLine, mayAskCredit, fmtDate, fmtDateTime, pts } from "@/lib/api";
import { useWishlist } from "@/context/WishlistContext";
import { useMe } from "@/hooks/useMe";
import Dashboard from "@/components/account/Dashboard";
import AddressBook from "@/components/account/AddressBook";
import WishlistList from "@/components/account/WishlistList";
import CreditList, { AskCredit, CreditState } from "@/components/account/CreditList";
import LoyaltyPanel from "@/components/account/LoyaltyPanel";
import LocalityPicker from "@/components/shop/LocalityPicker";
import PreorderList from "@/components/account/PreorderList";
import OrderReview from "@/components/account/OrderReview";

const errMsg = (err, fallback) => {
  if (!err.response) return "Serveur injoignable : vérifie ta connexion et réessaie";
  const d = err.response.data?.detail;
  if (Array.isArray(d)) return d.map((e) => e.msg).join(" · ") || fallback; // validation errors
  return (typeof d === "string" && d) || `${fallback} (erreur ${err.response.status})`;
};

// The client can change or cancel an order while the shop has not confirmed it.
function OrderEditor({ order, onSaved, onClose }) {
  const api = useAuthedApi();
  const [items, setItems] = useState(order.items.map((i) => ({ ...i })));
  const [form, setForm] = useState({ note: "", ...order.customer });
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value, ...(k === "city" ? { locality_id: null } : {}) });
  const pickLocality = (l) => setForm({ ...form, locality_id: l ? l.locality_id : null, ...(l ? { delegation: l.delegation, locality: l.locality } : {}) });
  const setQty = (k, qty) => setItems(items.map((i, j) => (j === k ? { ...i, qty: Math.max(1, Math.min(50, qty)) } : i)));
  const subtotal = items.reduce((s, i) => s + i.price * i.qty, 0);
  const delivery = deliveryFor(subtotal, order.pickup_point);
  const promo = order.promo; // same rule as the server (backend/promos.py)
  const promoOff = !promo ? 0 : Math.round(Math.min(subtotal, promo.max_discount || Infinity, promo.type === "percent" ? (subtotal * promo.value) / 100 : promo.value) * 1000) / 1000;
  const tooLow = promo && subtotal < (promo.min_subtotal || 0);
  const discount = (order.loyalty_discount || 0) + (tooLow ? 0 : promoOff);
  const gift = order.admin_discount_rule; // same rule as amount_of (backend/discounts.py)
  const left = Math.max(0, subtotal - discount);
  const giftOff = !gift ? 0 : Math.round(Math.min(left, gift.type === "pourcent" ? (left * gift.value) / 100 : gift.value) * 1000) / 1000;

  const save = async (e) => {
    e.preventDefault();
    if (!items.length) return toast.error("Il faut au moins un article : pour tout retirer, annule la commande");
    if (!/^[0-9+\s]{8,}$/.test(form.phone)) return toast.error("Numéro de téléphone invalide");
    setSaving(true);
    try {
      const o = await api("put", `/orders/${order.id}`, {
        items: items.map((i) => ({ product_id: i.product_id, qty: i.qty, option: i.option })), customer: form });
      toast.success("Commande modifiée");
      onSaved(o);
    } catch (err) {
      toast.error(errMsg(err, "Impossible de modifier la commande"));
    } finally { setSaving(false); }
  };

  return (
    <form onSubmit={save} data-testid={`account-order-editor-${order.number}`}>
      {items.map((i, k) => (
        <div key={`${i.product_id}-${i.option}`} className="line items-center gap-3">
          <span className="flex items-center gap-3 min-w-0">
            {i.image && <img src={imgUrl(i.image)} alt="" className="w-11 h-11 object-cover rounded-sm bg-white shrink-0" />}
            <span>{i.name}{i.option && ` · ${i.option}`}</span>
          </span>
          <span className="flex items-center gap-3">
            <span className="qty">
              <button type="button" onClick={() => setQty(k, i.qty - 1)} aria-label="Moins"><Minus size={13} /></button>
              <span>{i.qty}</span>
              <button type="button" onClick={() => setQty(k, i.qty + 1)} aria-label="Plus"><Plus size={13} /></button>
            </span>
            <button type="button" className="meta hover:text-[var(--jaune)]" onClick={() => setItems(items.filter((_, j) => j !== k))}
              aria-label="Retirer l'article" data-testid={`account-edit-remove-${k}`}><Trash2 size={15} /></button>
          </span>
        </div>
      ))}
      <div className="line"><span>Livraison</span><span>{delivery === 0 ? "Gratuite" : tnd(delivery)}</span></div>
      {tooLow && <div className="od-note">Le code {promo.code} est valable à partir de {tnd(promo.min_subtotal)} d'articles.</div>}
      {discount > 0 && <div className="line"><span>{promo ? `Code promo ${promo.code}` : "Réduction fidélité"}</span><span className="y">−{tnd(discount)}</span></div>}
      {giftOff > 0 && <div className="line"><span>Remise WMARKET</span><span className="y">−{tnd(giftOff)}</span></div>}
      <div className="line total"><span>Nouveau total</span><b>{tnd(subtotal + delivery - discount - giftOff)}</b></div>
      <div className="grid sm:grid-cols-2 gap-x-4 mt-4">
        <div className="field"><label>Nom complet</label><input className="input" required minLength={2} value={form.full_name} onChange={set("full_name")} /></div>
        <div className="field"><label>Téléphone</label><input className="input" required value={form.phone} onChange={set("phone")} /></div>
        {order.pickup_point ? <div className="od-note sm:col-span-2 mb-3">{addressLine(order.customer)}</div> : <>
        <div className="field"><label>Gouvernorat</label>
          <select className="input" value={form.city} onChange={set("city")}>
            {!GOUVERNORATS.includes(form.city) && <option>{form.city}</option>}
            {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
          </select>
        </div>
        <div className="sm:col-span-2"><LocalityPicker gouvernorat={form.city} value={form.locality_id} onChange={pickLocality} required testid="account-order-locality" /></div>
        <div className="field"><label>Délégation</label><input className="input" value={form.delegation || ""} onChange={set("delegation")} /></div>
        <div className="field"><label>Ville</label><input className="input" value={form.locality || ""} onChange={set("locality")} /></div>
        <div className="field"><label>Code postal</label><input className="input" pattern="\d{4}" maxLength={4} inputMode="numeric" title="4 chiffres" value={form.postal_code || ""} onChange={set("postal_code")} /></div>
        <div className="field"><label>Adresse</label><input className="input" required minLength={4} value={form.address} onChange={set("address")} /></div></>}
      </div>
      <div className="field"><label>Note (facultatif)</label><input className="input" value={form.note} onChange={set("note")} /></div>
      <div className="flex gap-3 justify-end flex-wrap mt-2">
        <button type="button" className="btn btn-ghost" onClick={onClose}>Fermer</button>
        <button className="btn btn-primary" disabled={saving} data-testid={`account-order-save-${order.number}`}>{saving ? "Enregistrement…" : "Enregistrer"}</button>
      </div>
    </form>
  );
}

const ACTION_LABELS = { modifiee: "Commande modifiée par toi", annulee: "Commande annulée par toi", creee_admin: "Commande créée par WMARKET" };

// Order tracking: progress, status history and delivery details once the shop has entered them
function OrderTracking({ order: o }) {
  const step = ORDER_FLOW.indexOf(o.status);
  const d = o.delivery;
  return (
    <div className="mt-4" data-testid={`account-order-tracking-${o.number}`}>
      <div className={`stepper ${o.status === "annulee" ? "cancelled" : ""}`}>
        {ORDER_FLOW.map((s, k) => (
          <div key={s} className={`stepper-step ${k <= step ? "done" : ""} ${k === step ? "current" : ""}`}>
            <span className="dot">{k < step || (k === step && s === "livree") ? <Check size={11} /> : k + 1}</span>
            <span className="lbl">{STATUS_LABELS[s]}</span>
          </div>
        ))}
      </div>

      <h4 className="od-title">Livraison</h4>
      <div className="od-box text-sm" data-testid={`account-order-delivery-${o.number}`}>
        <div><b>{o.customer.full_name}</b> · <span className="mono">{o.customer.phone}</span></div>
        <div className="meta mt-1">{addressLine(o.customer)}</div>
        {d ? (
          <div className="grid gap-1 mt-3">
            {d.carrier && <div><Truck size={13} className="y inline mr-2" />Transporteur : <b>{d.carrier}</b></div>}
            {d.tracking_number && <div>N° de suivi : {d.tracking_url
              ? <a className="y mono" href={d.tracking_url} target="_blank" rel="noreferrer">{d.tracking_number} <ExternalLink size={11} className="inline" /></a>
              : <span className="mono y">{d.tracking_number}</span>}</div>}
            {!d.tracking_number && d.tracking_url && <a className="y" href={d.tracking_url} target="_blank" rel="noreferrer">Suivre le colis <ExternalLink size={11} className="inline" /></a>}
            {d.expected_date && <div>Livraison prévue le <b>{fmtDate(d.expected_date)}</b></div>}
            {d.note && <div className="meta">{d.note}</div>}
          </div>
        ) : o.pickup_point ? (
          <div className="meta mt-2">{[o.pickup_point.hours, o.pickup_point.phone].filter(Boolean).join(" · ")}</div>
        ) : (
          <div className="meta mt-2">Les informations du transporteur apparaîtront ici dès l'expédition.</div>
        )}
      </div>

      <h4 className="od-title">Historique</h4>
      <ol className="timeline" data-testid={`account-order-history-${o.number}`}>
        {[...o.history].reverse().map((h, k) => (
          <li key={k}>
            <span className={`status ${h.status}`}>{STATUS_LABELS[h.status]}</span>{" "}
            <span className="meta">{fmtDateTime(h.at)} · {h.action ? ACTION_LABELS[h.action] : h.by === "client" ? "commande passée" : "mise à jour par WMARKET"}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function OrderCard({ order: o, onChange, review, onReviewed, askReview, credits, onCredit }) {
  const api = useAuthedApi();
  const [editing, setEditing] = useState(false);
  const [tracking, setTracking] = useState(false);
  const [busy, setBusy] = useState(false);
  const pending = o.status === "en_attente" && !o.credit; // on credit: the shop makes the changes
  const asked = (credits.items || []).some((c) => c.order_id === o.id && ["demande", "active", "soldee"].includes(c.status));
  const lastAsk = (credits.items || []).find((c) => c.order_id === o.id); // newest first
  const canAsk = mayAskCredit(credits, o.customer, o.pickup_point?.type) && !asked && ["en_attente", "confirmee", "en_preparation"].includes(o.status);

  const cancel = async () => {
    if (!window.confirm(`Annuler la commande ${o.number} ?`)) return;
    setBusy(true);
    try {
      onChange(await api("post", `/orders/${o.id}/cancel`));
      toast.success("Commande annulée");
    } catch (err) {
      toast.error(errMsg(err, "Impossible d'annuler la commande"));
    } finally { setBusy(false); }
  };

  return (
    <div className="panel" data-testid={`account-order-${o.number}`}>
      <div className="flex justify-between items-start flex-wrap gap-3 mb-3">
        <div>
          <div className="mono y" style={{ fontWeight: 700 }}>{o.number}</div>
          <div className="meta">{new Date(o.created_at).toLocaleString("fr-TN")}</div>
        </div>
        <span className={`status ${o.status}`} data-testid={`account-order-status-${o.number}`}>{STATUS_LABELS[o.status]}</span>
      </div>
      {editing ? (
        <OrderEditor order={o} onClose={() => setEditing(false)} onSaved={(n) => { onChange(n); setEditing(false); }} />
      ) : (
        <>
          {o.items.map((i, k) => (
            <div key={k} className="line items-center gap-3">
              <span className="flex items-center gap-3 min-w-0">
                {i.image && <Link to={`/produit/${i.product_id}`}><img src={imgUrl(i.image)} alt="" className="w-11 h-11 object-cover rounded-sm bg-white shrink-0" /></Link>}
                <span>{i.name}{i.option && ` · ${i.option}`} × {i.qty}</span>
              </span>
              <span className="whitespace-nowrap">{tnd(i.price * i.qty)}</span>
            </div>
          ))}
          <div className="line"><span>Livraison</span><span>{tnd(o.delivery_fee)}</span></div>
          {o.loyalty_discount > 0 && <div className="line"><span>Réduction fidélité · {pts(o.loyalty?.points_used)}</span><span className="y">−{tnd(o.loyalty_discount)}</span></div>}
          {o.promo_discount > 0 && <div className="line"><span>Code promo · {o.promo?.code}</span><span className="y">−{tnd(o.promo_discount)}</span></div>}
          {o.admin_discount > 0 && <div className="line"><span>Remise WMARKET</span><span className="y">−{tnd(o.admin_discount)}</span></div>}
          {o.credit && <div className="line"><span>Payé à crédit · <Link className="y" to="/compte?tab=credits">{o.credit.number}</Link></span><span>−{tnd(o.credit.amount)}</span></div>}
          <div className="line total"><span>Total · à payer {o.pickup_point ? "au retrait" : "à la livraison"}</span><b>{tnd(cashDue(o))}</b></div>
          {o.status !== "annulee" && <CreditState c={lastAsk} />}
          {canAsk && <AskCredit order={o} offer={credits} onAsked={onCredit} />}
          {o.status !== "annulee" && o.loyalty_points > 0 && (
            <div className="meta mt-1" data-testid={`account-order-points-${o.number}`}>
              <Award size={12} className="inline y" /> {pts(o.loyalty_points)} {o.status === "livree" ? "gagnés" : "à gagner à la livraison"}
            </div>
          )}
          <button className="track-toggle mt-3" onClick={() => setTracking(!tracking)} aria-expanded={tracking} data-testid={`account-order-track-${o.number}`}>
            {tracking ? <ChevronUp size={14} /> : <ChevronDown size={14} />} Suivi de la commande
          </button>
          {tracking && <OrderTracking order={o} />}
          <OrderReview order={o} review={review} onCreated={onReviewed}
            autoOpen={Boolean(askReview)} initialRating={askReview?.rating || 0} />
          {pending && (
            <div className="flex gap-3 justify-between items-center flex-wrap mt-4">
              <span className="meta">Modifiable tant que la commande n'est pas confirmée.</span>
              <span className="flex gap-3">
                <button className="btn btn-ghost" onClick={cancel} disabled={busy} data-testid={`account-order-cancel-${o.number}`}><X size={14} /> Annuler</button>
                <button className="btn btn-primary" onClick={() => setEditing(true)} disabled={busy} data-testid={`account-order-edit-${o.number}`}><Pencil size={14} /> Modifier</button>
              </span>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Orders({ credits, onCredit }) {
  const api = useAuthedApi();
  const [orders, setOrders] = useState(null);
  const [reviews, setReviews] = useState({});
  const [params] = useSearchParams();
  useEffect(() => { api("get", "/orders/me").then(setOrders).catch(() => setOrders([])); }, [api]);
  useEffect(() => {
    api("get", "/v1/reviews/me").then((list) => setReviews(Object.fromEntries(list.map((r) => [r.order_id, r])))).catch(() => {});
  }, [api]);
  const replace = (n) => setOrders((prev) => prev.map((o) => (o.id === n.id ? n : o)));
  // Link of the review request e-mail: /compte?avis=<order id>&note=<1-5>
  const askId = params.get("avis");
  const askRating = Math.min(5, Math.max(0, parseInt(params.get("note"), 10) || 0));
  const toReview = (orders || []).filter((o) => o.status === "livree" && !reviews[o.id]).length;

  if (!orders) return <div className="meta">Chargement…</div>;
  if (!orders.length) return <div className="empty" data-testid="account-no-orders">Aucune commande pour l'instant. <Link to="/#catalogue" className="y">Commencer</Link></div>;
  return (
    <div className="grid gap-4">
      {toReview > 0 && (
        <div className="review-banner" data-testid="account-review-banner">
          ★ {toReview === 1 ? "1 commande livrée attend ton avis" : `${toReview} commandes livrées attendent ton avis`} : ta note aide les autres clients.
        </div>
      )}
      {orders.map((o) => (
        <OrderCard key={o.id} order={o} credits={credits} onCredit={onCredit} onChange={replace} review={reviews[o.id]}
          onReviewed={(r) => setReviews((prev) => ({ ...prev, [r.order_id]: r }))}
          askReview={askId === o.id ? { rating: askRating } : null} />
      ))}
    </div>
  );
}

const TABS = [
  ["tableau", "Tableau de bord", LayoutDashboard],
  ["commandes", "Mes commandes", Package],
  ["precommandes", "Mes précommandes", Clock],
  ["credits", "Mes crédits", CreditCard],
  ["adresses", "Mes adresses", MapPin],
  ["favoris", "Mes favoris", Heart],
  ["fidelite", "Ma fidélité", Award],
];

export default function Account() {
  const { user } = useUser();
  const { count } = useWishlist();
  const me = useMe();
  const api = useAuthedApi();
  const [credits, setCredits] = useState({ open: false, items: null });
  useEffect(() => { api("get", "/credits/me").then(setCredits).catch(() => setCredits({ open: false, items: [] })); }, [api]);
  const putCredit = (c) => setCredits((prev) => ({ ...prev, items: [c, ...(prev.items || []).filter((x) => x.id !== c.id)] }));
  const [params, setParams] = useSearchParams();
  const tab = TABS.some(([k]) => k === params.get("tab")) ? params.get("tab") : params.has("avis") ? "commandes" : "tableau";
  const title = TABS.find(([k]) => k === tab)[1];

  return (
    <div className="wrap" style={{ paddingTop: 56 }} data-testid="account-page">
      <span className="eyebrow">Espace client · {user?.primaryEmailAddress?.emailAddress}</span>
      <h1 className="section-title">{title}</h1>
      {me?.blocked && (
        <div className="od-note mb-6" data-testid="account-blocked">
          Ton compte est suspendu{me.blocked_reason ? ` (motif : ${me.blocked_reason})` : ""} : tu ne peux plus commander ni consulter ton espace client. Contacte WMARKET pour en savoir plus.
        </div>
      )}
      <div className="pills account-tabs mb-6" role="tablist">
        {TABS.filter(([k]) => k !== "credits" || credits.open || credits.items?.length || tab === k).map(([k, label, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={`pill ${tab === k ? "active" : ""}`}
            onClick={() => setParams(k === "tableau" ? {} : { tab: k })} data-testid={`account-tab-${k}`}>
            <Icon size={14} /> {label}{k === "favoris" && count > 0 && <span className="pill-count">{count}</span>}
          </button>
        ))}
      </div>
      {tab === "tableau" && <Dashboard />}
      {tab === "commandes" && <Orders credits={credits} onCredit={putCredit} />}
      {tab === "precommandes" && <PreorderList />}
      {tab === "credits" && <CreditList items={credits.items} onChange={putCredit} />}
      {tab === "adresses" && <AddressBook />}
      {tab === "favoris" && <WishlistList />}
      {tab === "fidelite" && <LoyaltyPanel />}
    </div>
  );
}
