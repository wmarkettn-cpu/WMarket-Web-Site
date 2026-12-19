import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useUser } from "@clerk/react";
import { toast } from "sonner";
import { Pencil, X, Minus, Plus, Trash2 } from "lucide-react";
import { useAuthedApi, tnd, imgUrl, deliveryFor, STATUS_LABELS, GOUVERNORATS } from "@/lib/api";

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
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const setQty = (k, qty) => setItems(items.map((i, j) => (j === k ? { ...i, qty: Math.max(1, Math.min(50, qty)) } : i)));
  const subtotal = items.reduce((s, i) => s + i.price * i.qty, 0);
  const delivery = deliveryFor(subtotal);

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
      <div className="line total"><span>Nouveau total</span><b>{tnd(subtotal + delivery)}</b></div>
      <div className="grid sm:grid-cols-2 gap-x-4 mt-4">
        <div className="field"><label>Nom complet</label><input className="input" required minLength={2} value={form.full_name} onChange={set("full_name")} /></div>
        <div className="field"><label>Téléphone</label><input className="input" required value={form.phone} onChange={set("phone")} /></div>
        <div className="field"><label>Gouvernorat</label>
          <select className="input" value={form.city} onChange={set("city")}>
            {!GOUVERNORATS.includes(form.city) && <option>{form.city}</option>}
            {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
          </select>
        </div>
        <div className="field"><label>Adresse</label><input className="input" required minLength={4} value={form.address} onChange={set("address")} /></div>
      </div>
      <div className="field"><label>Note (facultatif)</label><input className="input" value={form.note} onChange={set("note")} /></div>
      <div className="flex gap-3 justify-end flex-wrap mt-2">
        <button type="button" className="btn btn-ghost" onClick={onClose}>Fermer</button>
        <button className="btn btn-primary" disabled={saving} data-testid={`account-order-save-${order.number}`}>{saving ? "Enregistrement…" : "Enregistrer"}</button>
      </div>
    </form>
  );
}

function OrderCard({ order: o, onChange }) {
  const api = useAuthedApi();
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const pending = o.status === "en_attente";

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
          <div className="line total"><span>Total · à payer à la livraison</span><b>{tnd(o.total)}</b></div>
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

export default function Account() {
  const api = useAuthedApi();
  const { user } = useUser();
  const [orders, setOrders] = useState(null);
  useEffect(() => { api("get", "/orders/me").then(setOrders).catch(() => setOrders([])); }, [api]);
  const replace = (n) => setOrders((prev) => prev.map((o) => (o.id === n.id ? n : o)));

  return (
    <div className="wrap" style={{ paddingTop: 56 }} data-testid="account-page">
      <span className="eyebrow">Mon compte · {user?.primaryEmailAddress?.emailAddress}</span>
      <h1 className="section-title">Mes commandes</h1>
      {orders && orders.length === 0 && <div className="empty" data-testid="account-no-orders">Aucune commande pour l'instant. <Link to="/#catalogue" className="y">Commencer</Link></div>}
      <div className="grid gap-4">
        {orders?.map((o) => <OrderCard key={o.id} order={o} onChange={replace} />)}
      </div>
    </div>
  );
}
