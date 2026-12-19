import { useState } from "react";
import { Link } from "react-router-dom";
import { useUser } from "@clerk/react";
import { toast } from "sonner";
import { CheckCircle2, Banknote } from "lucide-react";
import { useCart } from "@/context/CartContext";
import { useAuthedApi, tnd, deliveryFor, GOUVERNORATS, imgUrl } from "@/lib/api";

const Field = ({ label, children }) => <div className="field"><label>{label}</label>{children}</div>;

export default function Checkout() {
  const { items, subtotal, clear } = useCart();
  const { user } = useUser();
  const api = useAuthedApi();
  const [form, setForm] = useState({ full_name: user?.fullName || "", phone: "", city: "Tunis", address: "", note: "" });
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const delivery = deliveryFor(subtotal);

  const submit = async (e) => {
    e.preventDefault();
    if (!/^[0-9+\s]{8,}$/.test(form.phone)) return toast.error("Numéro de téléphone invalide");
    setLoading(true);
    try {
      const order = await api("post", "/orders", { items: items.map((i) => ({ product_id: i.id, qty: i.qty, option: i.option })), customer: form });
      clear();
      setDone(order);
    } catch (err) {
      toast.error(err.response?.data?.detail?.toString() || "Erreur lors de la commande");
    } finally { setLoading(false); }
  };

  if (done) return (
    <div className="wrap" style={{ maxWidth: 640, paddingTop: 80 }} data-testid="order-success">
      <div className="panel text-center" style={{ padding: 40 }}>
        <CheckCircle2 size={44} className="y mx-auto mb-4" />
        <span className="eyebrow">Commande reçue</span>
        <h1 className="section-title" style={{ marginTop: 12 }}>Merci {done.customer.full_name.split(" ")[0]} !</h1>
        <p className="text-[color:var(--texte-2)]">Ta commande <b className="y mono" data-testid="order-success-number">{done.number}</b> d'un total de <b>{tnd(done.total)}</b> est en attente de confirmation. Nous t'appelons au {done.customer.phone}.</p>
        <div className="flex gap-3 justify-center mt-8 flex-wrap">
          <Link to="/compte" className="btn btn-primary" data-testid="order-success-orders-link">Mes commandes</Link>
          <Link to="/" className="btn btn-ghost">Continuer mes achats</Link>
        </div>
      </div>
    </div>
  );

  if (!items.length) return <div className="wrap empty" data-testid="checkout-empty">Ton panier est vide. <Link to="/#catalogue" className="y">Voir le catalogue</Link></div>;

  return (
    <div className="wrap" style={{ paddingTop: 56 }} data-testid="checkout-page">
      <span className="eyebrow">Paiement à la livraison</span>
      <h1 className="section-title">Finaliser la commande</h1>
      <div className="grid lg:grid-cols-[1.3fr_1fr] gap-8">
        <form className="panel" onSubmit={submit} data-testid="checkout-form">
          <Field label="Nom complet"><input className="input" required value={form.full_name} onChange={set("full_name")} data-testid="checkout-name-input" /></Field>
          <Field label="Téléphone"><input className="input" required placeholder="+216 20 000 000" value={form.phone} onChange={set("phone")} data-testid="checkout-phone-input" /></Field>
          <Field label="Gouvernorat">
            <select className="input" value={form.city} onChange={set("city")} data-testid="checkout-city-select">
              {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
            </select>
          </Field>
          <Field label="Adresse complète"><input className="input" required value={form.address} onChange={set("address")} placeholder="Rue, numéro, ville, code postal" data-testid="checkout-address-input" /></Field>
          <Field label="Note (optionnel)"><textarea className="input" value={form.note} onChange={set("note")} data-testid="checkout-note-input" /></Field>
          <div className="flex items-center gap-2 meta mb-5"><Banknote size={15} className="y" /> Tu paies en espèces au livreur à la réception.</div>
          <button className="btn btn-primary w-full" disabled={loading} data-testid="checkout-submit-button">{loading ? "Envoi…" : `Confirmer · ${tnd(subtotal + delivery)}`}</button>
        </form>
        <div className="panel h-fit" data-testid="checkout-summary">
          <h3 className="display mb-4" style={{ fontSize: 20 }}>Récapitulatif</h3>
          {items.map((i) => (
            <div key={`${i.id}-${i.option}`} className="flex gap-3 items-center py-2 border-b border-[var(--ligne)]">
              <img src={imgUrl(i.image)} alt="" className="w-12 h-12 object-cover rounded-sm" />
              <div className="flex-1 text-sm">{i.name}{i.option && <span className="meta"> · {i.option}</span>}<div className="meta">× {i.qty}</div></div>
              <div className="mono text-sm">{tnd(i.price * i.qty)}</div>
            </div>
          ))}
          <div className="mt-4">
            <div className="line"><span>Sous-total</span><span>{tnd(subtotal)}</span></div>
            <div className="line"><span>Livraison</span><span>{delivery === 0 ? "Gratuite" : tnd(delivery)}</span></div>
            <div className="line total"><span>Total</span><b data-testid="checkout-total">{tnd(subtotal + delivery)}</b></div>
          </div>
        </div>
      </div>
    </div>
  );
}
