import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useUser } from "@clerk/react";
import { toast } from "sonner";
import SplitPicker, { splitsFor } from "@/components/account/SplitPicker";
import { CheckCircle2, Banknote, Award, Tag, CreditCard } from "lucide-react";
import { useCart } from "@/context/CartContext";
import { useAuthedApi, tnd, pts, apiError, GOUVERNORATS, imgUrl, addressLine, addressToCustomer, mayAskCredit } from "@/lib/api";
import DeliveryChoice, { useDelivery } from "@/components/shop/DeliveryChoice";
import LocalityPicker from "@/components/shop/LocalityPicker";
import { trackBeginCheckout, trackPurchase } from "@/lib/analytics";

const Field = ({ label, children }) => <div className="field"><label>{label}</label>{children}</div>;

export default function Checkout() {
  const { items, subtotal, clear, refresh } = useCart();
  const { user } = useUser();
  const api = useAuthedApi();
  const [profilePhone, setProfilePhone] = useState("");
  const blank = { full_name: user?.fullName || "", phone: profilePhone, city: "Tunis", delegation: "", locality: "", postal_code: "", address: "", locality_id: null };
  const [form, setForm] = useState({ ...blank, note: "" });
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(null);
  const [addresses, setAddresses] = useState([]);
  const [picked, setPicked] = useState(""); // id of the saved address used, "" = typed by hand
  const [saveAddress, setSaveAddress] = useState(false);
  const [whatsapp, setWhatsapp] = useState(false); // explicit consent: never ticked in advance
  const [loyalty, setLoyalty] = useState(null); // the client's loyalty account
  const [tierId, setTierId] = useState(""); // points converted into a discount, "" = none
  const [code, setCode] = useState("");
  const [promo, setPromo] = useState(null); // { code, discount, subtotal } checked by the server for this basket
  const [checking, setChecking] = useState(false);
  const [credit, setCredit] = useState({ open: false, areas: [] }); // who may ask for a credit: the clients on the shop's list, and the towns it opened
  const [onCredit, setOnCredit] = useState(false);
  const [split, setSplit] = useState(undefined); // undefined = not chosen yet: the first offered
  const [creditNote, setCreditNote] = useState("");
  // Typing in a field means the order no longer uses the saved address as is
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value, ...(k === "city" ? { locality_id: null } : {}) }); if (k !== "note") setPicked(""); };
  const pickLocality = (l) => { setForm({ ...form, locality_id: l ? l.locality_id : null, ...(l ? { delegation: l.delegation, locality: l.locality } : {}) }); setPicked(""); };
  const pick = (a) => { setForm((f) => ({ ...f, ...(a ? addressToCustomer(a) : blank) })); setPicked(a ? a.id : ""); };

  useEffect(() => { if (items.length) trackBeginCheckout(items, subtotal); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { refresh(); }, [refresh]); // what was sold to somebody else leaves the cart before ordering

  // Saved addresses: the default one fills the form
  useEffect(() => {
    api("get", "/addresses").then((list) => {
      setAddresses(list);
      if (list[0]) pick(list[0]); else setSaveAddress(true);
    }).catch(() => {});
    // No saved address: the phone number of the profile, unless one is already there
    api("get", "/me").then((me) => { if (me.phone) { setProfilePhone(me.phone); setForm((f) => (f.phone ? f : { ...f, phone: me.phone })); } }).catch(() => {});
    api("get", "/loyalty/me").then(setLoyalty).catch(() => {});
    api("get", "/credits/me").then((r) => setCredit(r)).catch(() => {});
  }, [api]); // eslint-disable-line react-hooks/exhaustive-deps
  const choice = useDelivery(form.city, subtotal);
  const { fee: delivery, point } = choice;
  const home = !point;
  // A tier is usable once the minimum is reached, with enough points, and when its value does not exceed the articles
  const usable = (t) => loyalty && loyalty.can_redeem && loyalty.balance >= t.points && t.value <= subtotal;
  const tier = loyalty?.tiers.find((t) => t.id === tierId && usable(t));
  const promoOk = promo && promo.subtotal === Math.round(subtotal * 1000) / 1000 ? promo : null; // the basket changed: check again
  const discount = tier ? tier.value : promoOk ? promoOk.discount : 0;
  const total = subtotal + delivery - discount;
  const creditOpen = mayAskCredit(credit, choice.relay ? { ...choice.relay, city: choice.relay.gouvernorat } : form, choice.way);
  const asking = creditOpen && onCredit;
  const splits = splitsFor(total, credit.splits, credit.split_min);
  const chosenSplit = split === undefined || !splits.includes(split) ? (split === null ? null : splits[0] || null) : split;

  const lines = () => items.map((i) => ({ product_id: i.id, qty: i.qty, option: i.option }));
  const applyCode = async () => {
    if (!code.trim()) return;
    setChecking(true);
    try { setPromo(await api("post", "/promos/check", { code, items: lines() })); setTierId(""); }
    catch (err) { setPromo(null); toast.error(apiError(err, "Code promo refusé")); }
    finally { setChecking(false); }
  };

  const submit = async (e) => {
    e.preventDefault();
    if (code.trim() && !tier && !promoOk) return toast.error("Applique ton code promo ou efface-le avant de confirmer");
    if (!/^[0-9+\s]{8,}$/.test(form.phone)) return toast.error("Numéro de téléphone invalide");
    setLoading(true);
    try {
      const order = await api("post", "/orders", {
        items: lines(), customer: form, ...choice.body, promo_code: promoOk && !tier ? promoOk.code : null, loyalty_tier: tier ? tier.id : null, whatsapp_consent: whatsapp,
        ...(asking ? { credit_request: creditNote, credit_split: chosenSplit } : {}) });
      if (home && !picked && saveAddress && form.delegation && form.locality && /^\d{4}$/.test(form.postal_code)) {
        const { note, city, ...rest } = form;
        api("post", "/addresses", { ...rest, gouvernorat: city }).catch(() => toast.error("Commande envoyée, mais l'adresse n'a pas pu être enregistrée"));
      }
      trackPurchase(order, items);
      clear();
      setDone(order);
    } catch (err) {
      if (err.response?.status === 403 && asking) { setCredit({ open: false, areas: [] }); setOnCredit(false); } // taken off the list in the meantime
      if (err.response?.status === 409 && !home) choice.reload(); // the place is no longer offered
      toast.error(err.response?.data?.detail?.toString() || "Erreur lors de la commande");
      if (err.response?.status === 400) refresh(); // the stock may be short
    } finally { setLoading(false); }
  };

  if (done) return (
    <div className="wrap" style={{ maxWidth: 640, paddingTop: 80 }} data-testid="order-success">
      <div className="panel text-center" style={{ padding: 40 }}>
        <CheckCircle2 size={44} className="y mx-auto mb-4" />
        <span className="eyebrow">Commande reçue</span>
        <h1 className="section-title" style={{ marginTop: 12 }}>Merci {done.customer.full_name.split(" ")[0]} !</h1>
        <p className="text-[color:var(--texte-2)]">Ta commande <b className="y mono" data-testid="order-success-number">{done.number}</b> d'un total de <b>{tnd(done.total)}</b> est en attente de confirmation. Nous t'appelons au {done.customer.phone}.</p>
        {done.pickup_point && <p className="od-note mt-4" data-testid="order-success-pickup">{[addressLine(done.customer), done.pickup_point.hours, done.pickup_point.phone].filter(Boolean).join(" · ")}. Attends notre message avant de venir.</p>}
        {done.credit_request && <p className="od-note mt-4" data-testid="order-success-credit">Ta demande de crédit <b>{done.credit_request}</b> est envoyée. WMARKET l'étudie et te répond ; sans accord, la commande se paie {done.pickup_point ? "au retrait" : "à la livraison"}.</p>}
        {done.credit_request === null && <p className="od-note mt-4">La commande est bien passée, mais la demande de crédit n'a pas pu être envoyée : refais-la depuis « Mes commandes ».</p>}
        {done.loyalty_points > 0 && <p className="meta mt-3"><Award size={13} className="inline y" /> {pts(done.loyalty_points)} fidélité à gagner à la livraison.</p>}
        <div className="flex gap-3 justify-center mt-8 flex-wrap">
          <Link to="/compte?tab=commandes" className="btn btn-primary" data-testid="order-success-orders-link">Mes commandes</Link>
          <Link to="/" className="btn btn-ghost">Continuer mes achats</Link>
        </div>
      </div>
    </div>
  );

  if (!items.length) return <div className="wrap empty" data-testid="checkout-empty">Ton panier est vide. <Link to="/#catalogue" className="y">Voir le catalogue</Link></div>;

  return (
    <div className="wrap" style={{ paddingTop: 56 }} data-testid="checkout-page">
      <span className="eyebrow">{`Paiement ${home ? "à la livraison" : "au retrait"}${creditOpen ? " ou en plusieurs fois" : ""}`}</span>
      <h1 className="section-title">Finaliser la commande</h1>
      <div className="grid lg:grid-cols-[1.3fr_1fr] gap-8">
        <form className="panel" onSubmit={submit} data-testid="checkout-form">
          {addresses.length > 0 && (
            <div className="field" data-testid="checkout-saved-addresses">
              <label>Mes adresses</label>
              <div className="grid sm:grid-cols-2 gap-2">
                {addresses.map((a) => (
                  <button type="button" key={a.id} className={`address-pick ${picked === a.id ? "active" : ""}`} onClick={() => pick(a)} data-testid={`checkout-address-${a.id}`}>
                    <b>{a.label || a.full_name}</b>{a.is_default && <span className="meta"> · par défaut</span>}<div className="meta">{addressLine(a)}</div>
                  </button>
                ))}
                <button type="button" className={`address-pick ${picked === "" ? "active" : ""}`} onClick={() => pick(null)} data-testid="checkout-address-new">
                  <b>+ Nouvelle adresse</b><div className="meta">Saisir une autre adresse</div>
                </button>
              </div>
            </div>
          )}
          <Field label="Nom complet"><input className="input" required value={form.full_name} onChange={set("full_name")} data-testid="checkout-name-input" /></Field>
          <Field label="Téléphone"><input className="input" required placeholder="+216 20 000 000" value={form.phone} onChange={set("phone")} data-testid="checkout-phone-input" /></Field>
          <label className="check mb-4"><input type="checkbox" checked={whatsapp} onChange={(e) => setWhatsapp(e.target.checked)} data-testid="checkout-whatsapp-consent" />
            J'accepte de recevoir le suivi de ma commande sur WhatsApp à ce numéro. <span className="meta">(facultatif)</span></label>
          <Field label="Gouvernorat">
            <select className="input" value={form.city} onChange={set("city")} data-testid="checkout-city-select">
              {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
            </select>
          </Field>
          <DeliveryChoice choice={choice} testid="checkout-delivery" />
          {home && <>
          <LocalityPicker gouvernorat={form.city} value={form.locality_id} onChange={pickLocality} required testid="checkout-locality" />
          <div className="grid sm:grid-cols-3 gap-x-4">
            <Field label="Délégation"><input className="input" value={form.delegation} onChange={set("delegation")} placeholder="La Soukra" data-testid="checkout-delegation-input" /></Field>
            <Field label="Ville"><input className="input" value={form.locality} onChange={set("locality")} placeholder="Chotrana" data-testid="checkout-locality-input" /></Field>
            <Field label="Code postal"><input className="input" value={form.postal_code} onChange={set("postal_code")} pattern="\d{4}" maxLength={4} inputMode="numeric" title="4 chiffres" placeholder="2036" data-testid="checkout-postal-input" /></Field>
          </div>
          <Field label="Adresse détaillée"><input className="input" required minLength={4} value={form.address} onChange={set("address")} placeholder="Rue, numéro, immeuble, étage…" data-testid="checkout-address-input" /></Field>
          {!picked && (
            <label className="check mb-4"><input type="checkbox" checked={saveAddress} onChange={(e) => setSaveAddress(e.target.checked)} data-testid="checkout-save-address" />
              Enregistrer cette adresse dans mon espace client <span className="meta">(délégation, ville et code postal requis)</span></label>
          )}
          </>}
          <Field label="Note (optionnel)"><textarea className="input" value={form.note} onChange={set("note")} data-testid="checkout-note-input" /></Field>
          {loyalty && loyalty.tiers.length > 0 && (
            <div className="field" data-testid="checkout-loyalty">
              <label><Award size={13} className="inline y" /> Mes points fidélité · <span className="y">{pts(loyalty.balance)}</span></label>
              {!loyalty.can_redeem && (
                <div className="meta mb-2" data-testid="checkout-loyalty-locked">
                  Tes points sont utilisables à partir de {pts(loyalty.min_balance)} cumulés : encore {pts(loyalty.min_balance - loyalty.balance)}.
                </div>
              )}
              <div className="grid sm:grid-cols-2 gap-2">
                <button type="button" className={`address-pick ${!tier ? "active" : ""}`} onClick={() => setTierId("")} data-testid="checkout-loyalty-none">
                  <b>Garder mes points</b><div className="meta">Pas de réduction</div>
                </button>
                {loyalty.tiers.map((t) => (
                  <button type="button" key={t.id} disabled={!usable(t)} className={`address-pick ${tier?.id === t.id ? "active" : ""}`}
                    onClick={() => { setTierId(t.id); setPromo(null); setCode(""); }} data-testid={`checkout-loyalty-${t.id}`}>
                    <b>−{tnd(t.value)}</b> <span className="meta">pour {pts(t.points)}</span>
                    <div className="meta">{!loyalty.can_redeem ? `Dès ${pts(loyalty.min_balance)} cumulés` : loyalty.balance < t.points ? `Il te manque ${pts(t.points - loyalty.balance)}` : t.value > subtotal ? "Supérieur au montant des articles" : `Reste ${pts(loyalty.balance - t.points)}`}</div>
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="field" data-testid="checkout-promo">
            <label><Tag size={13} className="inline y" /> Code promo (facultatif)</label>
            <div className="flex gap-2">
              <input className="input mono" maxLength={40} value={code} onChange={(e) => { setCode(e.target.value.toUpperCase()); setPromo(null); }}
                onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); applyCode(); } }} data-testid="checkout-promo-input" />
              <button type="button" className="btn btn-ghost btn-sm" disabled={checking || !code.trim()} onClick={applyCode} data-testid="checkout-promo-apply">{checking ? "…" : "Appliquer"}</button>
            </div>
            {promoOk && <div className="meta y" data-testid="checkout-promo-ok">Code {promoOk.code} appliqué : −{tnd(promoOk.discount)}</div>}
            {loyalty?.tiers.length > 0 && <div className="meta">Non cumulable avec une réduction fidélité.</div>}
          </div>
          {creditOpen && (
            <div className="field" data-testid="checkout-payment">
              <label>Paiement</label>
              <div className="grid sm:grid-cols-2 gap-2">
                <button type="button" aria-pressed={!onCredit} className={`address-pick ${!onCredit ? "active" : ""}`} onClick={() => setOnCredit(false)} data-testid="checkout-pay-cash">
                  <b><Banknote size={14} className="inline y" /> {home ? "À la livraison" : "Au retrait"}</b><div className="meta">{home ? "En espèces au livreur" : "En espèces"}</div>
                </button>
                <button type="button" aria-pressed={onCredit} className={`address-pick ${onCredit ? "active" : ""}`} onClick={() => setOnCredit(true)} data-testid="checkout-pay-credit">
                  <b><CreditCard size={14} className="inline y" /> {splits.length ? "En plusieurs fois" : "Demander un crédit"}</b><div className="meta">Sous réserve d'accord de WMARKET</div>
                </button>
              </div>
              {onCredit && <div className="mt-3">
                {splits.length > 0 && <SplitPicker total={total} options={splits} value={chosenSplit} onChange={setSplit} />}
                <label htmlFor="checkout-credit-note">{chosenSplit ? "Un message pour WMARKET ? (facultatif)" : "Comment souhaites-tu payer ? (facultatif)"}</label>
                <textarea id="checkout-credit-note" className="input" rows={2} maxLength={500} placeholder="Ex. : le 5 de chaque mois" value={creditNote} onChange={(e) => setCreditNote(e.target.value)} data-testid="checkout-credit-note" />
              </div>}
            </div>
          )}
          <div className="flex items-center gap-2 meta mb-5"><Banknote size={15} className="y" /> {asking ? `WMARKET étudie ta demande après la commande. Sans accord, tu paies en espèces ${home ? "au livreur" : "au retrait"}.` : home ? "Tu paies en espèces au livreur à la réception." : "Tu paies en espèces en retirant ta commande."}</div>
          <button className="btn btn-primary w-full" disabled={loading} data-testid="checkout-submit-button">{loading ? "Envoi…" : `Confirmer · ${tnd(total)}`}</button>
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
            <div className="line"><span>{choice.label}</span><span>{delivery === 0 ? (choice.point ? "Gratuit" : "Gratuite") : tnd(delivery)}</span></div>
            {tier && <div className="line"><span>Réduction fidélité · {pts(tier.points)}</span><span className="y" data-testid="checkout-loyalty-discount">−{tnd(discount)}</span></div>}
            {!tier && promoOk && <div className="line"><span>Code promo · {promoOk.code}</span><span className="y" data-testid="checkout-promo-discount">−{tnd(discount)}</span></div>}
            <div className="line total"><span>Total</span><b data-testid="checkout-total">{tnd(total)}</b></div>
          </div>
        </div>
      </div>
    </div>
  );
}
