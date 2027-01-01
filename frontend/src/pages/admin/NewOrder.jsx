import { useEffect, useState } from "react";
import { toast } from "sonner";
import { X, Search, Plus, Minus, Trash2, ShoppingBag } from "lucide-react";
import { useAuthedApi, tnd, imgUrl, GOUVERNORATS, apiError, can, PRODUCT_STATUS_LABELS } from "@/lib/api";
import DeliveryChoice, { useDelivery } from "@/components/shop/DeliveryChoice";
import LocalityPicker from "@/components/shop/LocalityPicker";
import { notifFailures } from "@/pages/admin/orderUtils";
import ProductLink from "@/pages/admin/ProductLink";

const Field = ({ label, children }) => <div className="field"><label>{label}</label>{children}</div>;
const BLANK = { full_name: "", phone: "", city: "Tunis", delegation: "", locality: "", postal_code: "", address: "", locality_id: null, note: "" };

const stockText = (p) => (p.stock > 0 ? `${p.stock} en stock` : p.outside > 0 ? `Vendu hors site (${p.outside})` : "Plus en stock");
const offSale = (p) => p.status && p.status !== "active" && ` · ${PRODUCT_STATUS_LABELS[p.status]}`;

/**
 * An order entered by the admin for a client who has no account (phone, WhatsApp, shop counter).
 * `preorder`: the request it answers, which fills the form; the order then goes to that client's account, if any.
 * Prices, stock and delivery fee are those of the site: the server recomputes them.
 * An admin also finds the products no longer on sale, and can enter a sale already made (« sold »: the stock left does not move).
 */
export default function NewOrder({ me, preorder, onClose, onCreated }) {
  const api = useAuthedApi();
  const [customer, setCustomer] = useState({ ...BLANK, ...preorder?.customer });
  const [email, setEmail] = useState(preorder?.email || "");
  const [adminNote, setAdminNote] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [notifyClient, setNotifyClient] = useState(true);
  const [consent, setConsent] = useState(false);
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [lines, setLines] = useState([]); // { product, option, qty, sold }
  const every = can(me, "products.manage"); // products off sale or already sold: admins only
  const [busy, setBusy] = useState(false);

  // The product of the pre-order, at today's price
  useEffect(() => {
    if (preorder?.kind !== "stock") return;
    const [i] = preorder.items;
    api("get", `/products/${i.product_id}`).then((p) => setLines([{ product: p, option: i.option, qty: i.qty }]))
      .catch(() => toast.error("Article précommandé introuvable"));
  }, [api, preorder]);

  // Product search among the products on sale (same list and prices as the shop); all of them for an admin
  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      (every ? api("get", "/admin/orders/products", null, { params: { q: q.trim() } }) : api("get", "/products", null, { params: { q: q.trim(), limit: 12 } }).then((list) => list.filter((p) => p.available)))
        .then((list) => live && setResults(list))
        .catch(() => live && setResults([]));
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [api, q, every]);

  const set = (k) => (e) => setCustomer({ ...customer, [k]: e.target.value, ...(k === "city" ? { locality_id: null } : {}) });
  const pickLocality = (l) => setCustomer({ ...customer, locality_id: l ? l.locality_id : null, ...(l ? { delegation: l.delegation, locality: l.locality } : {}) });

  const add = (p) => {
    const option = p.options?.[0] || "";
    const sold = every && p.stock <= 0;
    const k = lines.findIndex((l) => l.product.id === p.id && l.option === option && !!l.sold === sold);
    if (k >= 0) setLines(lines.map((l, j) => (j === k ? { ...l, qty: Math.min(50, l.qty + 1) } : l)));
    else setLines([...lines, { product: p, option, qty: 1, sold }]);
    setQ("");
  };
  const update = (k, change) => setLines(lines.map((l, j) => (j === k ? { ...l, ...change } : l)));
  const remove = (k) => setLines(lines.filter((_, j) => j !== k));

  // Changed from its page: the line must show the price and stock the order will use
  const refresh = (id) => (every ? api("get", `/admin/orders/products?ids=${id}`).then(([p]) => p || Promise.reject(new Error("gone"))) : api("get", `/products/${id}`))
    .then((p) => setLines((all) => all.map((l) => (l.product.id === id ? { ...l, product: p } : l))))
    .catch(() => toast.warning("Ce produit n'est plus en vente : retire-le de la commande"));
  const subtotal = lines.reduce((s, l) => s + l.product.price * l.qty, 0);
  const choice = useDelivery(customer.city, subtotal);
  const { way, fee: delivery } = choice;
  const total = subtotal + delivery;
  const sold = lines.some((l) => l.sold); // such an order is confirmed at once

  const submit = async (e) => {
    e.preventDefault();
    if (!lines.length) return toast.error("Ajoute au moins un article");
    if (!/^[0-9+\s]{8,}$/.test(customer.phone)) return toast.error("Numéro de téléphone invalide");
    setBusy(true);
    try {
      const order = await api("post", "/admin/orders", {
        items: lines.map((l) => ({ product_id: l.product.id, qty: l.qty, option: l.option, sold: !!l.sold })),
        customer, ...choice.body, email: email.trim(), confirm: confirm || sold, notify: notifyClient, admin_note: adminNote, whatsapp_consent: consent, preorder_id: preorder?.id,
      });
      notifFailures(order.notifications).forEach((m) => toast.error(m));
      toast.success(`Commande ${order.number} créée · ${tnd(order.total)}`);
      onCreated(order);
    } catch (err) { toast.error(apiError(err, "Création de la commande impossible")); }
    finally { setBusy(false); }
  };

  return (
    <div className="modal" onClick={onClose}>
      <form className="modal-box modal-wide" onClick={(e) => e.stopPropagation()} onSubmit={submit} data-testid="admin-new-order">
        <div className="modal-head">
          <h3 className="display" style={{ fontSize: 20 }}>{preorder ? `Commande · précommande ${preorder.number}` : "Nouvelle commande"}</h3>
          <button type="button" className="icon-btn" onClick={onClose} title="Fermer"><X size={16} /></button>
        </div>
        <div style={{ padding: "18px 22px" }} className="grid gap-4">
          <div className="od-note">{preorder ? (
            <>{preorder.user_id ? `La commande apparaîtra dans l'espace client de ${preorder.customer.full_name}, avec ses points fidélité.` : `${preorder.customer.full_name} n'a pas de compte : pas de points fidélité ni d'espace client.`} Demande l'adresse de livraison.
              {preorder.offer && <> Offre acceptée : <b>{tnd(preorder.offer.total)}</b>, livraison {tnd(preorder.offer.delivery_fee)} comprise. Vérifie que le total correspond.</>}</>
          ) : <>Commande saisie pour un client sans compte (téléphone, WhatsApp, boutique). Elle n'est liée à aucun compte : pas de points fidélité ni d'espace client. Paiement à la livraison ou au retrait.</>}</div>

          {/* Articles */}
          <div className="od-box">
            <label className="eyebrow">Articles</label>
            <div className="search mt-2" style={{ position: "relative" }}>
              <Search size={15} />
              <input placeholder="Rechercher un produit : nom, marque, référence…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="admin-new-order-search" />
            </div>
            {results.length > 0 && (
              <div className="grid gap-1 mt-2" data-testid="admin-new-order-results">
                {results.map((p) => (
                  <button type="button" key={p.id} className="address-pick flex items-center gap-3" onClick={() => add(p)} disabled={p.stock <= 0 && !every} data-testid={`admin-new-order-add-${p.id}`}>
                    <img src={imgUrl(p.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm" />
                    <span className="flex-1 min-w-0"><b>{p.name}</b> <span className="meta">· {p.brand} · {p.sku}</span>
                      <div className="meta">{stockText(p)}{offSale(p)}{p.stock <= 0 && every && " · sera ajouté comme déjà vendu"}</div></span>
                    <span className="mono">{tnd(p.price)}</span>
                  </button>
                ))}
              </div>
            )}
            {q.trim().length >= 2 && results.length === 0 && <div className="meta mt-2">Aucun produit {every ? "trouvé" : "en vente"} pour « {q} ».</div>}

            {lines.length === 0 ? (
              <div className="meta mt-3 flex items-center gap-2"><ShoppingBag size={14} /> Aucun article pour l'instant.</div>
            ) : (
              <div className="mt-3">
                {lines.map((l, k) => (
                  <div key={`${l.product.id}-${k}`} className="flex gap-3 items-center py-2 border-b border-[var(--ligne)]" data-testid={`admin-new-order-line-${k}`}>
                    <img src={imgUrl(l.product.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm" />
                    <div className="flex-1 min-w-0 text-sm"><ProductLink id={l.product.id} onSaved={() => refresh(l.product.id)}>{l.product.name}</ProductLink><div className="meta">{tnd(l.product.price)} · {stockText(l.product)}{offSale(l.product)}</div>
                      {every && <label className="check mt-1"><input type="checkbox" checked={!!l.sold} onChange={(e) => update(k, { sold: e.target.checked })} data-testid={`admin-new-order-sold-${k}`} /> Déjà vendu (ne pas retirer du stock)</label>}</div>
                    {(l.product.options?.length > 0 || l.option) && (
                      <select className="input" style={{ width: 90, padding: "6px 8px" }} value={l.option} onChange={(e) => update(k, { option: e.target.value })} aria-label="Option">
                        {/* a pre-order may ask for a size the product does not list */}
                        {[...new Set([...(l.product.options || []), l.option, ...(preorder?.items || []).filter((i) => i.product_id === l.product.id).map((i) => i.option)])].filter(Boolean).map((o) => <option key={o}>{o}</option>)}
                      </select>
                    )}
                    <div className="flex items-center gap-1">
                      <button type="button" className="icon-btn sm" onClick={() => update(k, { qty: Math.max(1, l.qty - 1) })} title="Moins"><Minus size={12} /></button>
                      <span className="mono" style={{ minWidth: 24, textAlign: "center" }}>{l.qty}</span>
                      <button type="button" className="icon-btn sm" onClick={() => update(k, { qty: Math.min(50, l.qty + 1) })} title="Plus"><Plus size={12} /></button>
                    </div>
                    <div className="mono text-sm" style={{ minWidth: 80, textAlign: "right" }}>{tnd(l.product.price * l.qty)}</div>
                    <button type="button" className="icon-btn sm" onClick={() => remove(k)} title="Retirer"><Trash2 size={12} /></button>
                  </div>
                ))}
                <div className="mt-3">
                  <div className="line"><span>Sous-total</span><span>{tnd(subtotal)}</span></div>
                  <div className="line"><span>{choice.label}</span><span>{delivery === 0 ? (choice.point ? "Gratuit" : "Gratuite") : tnd(delivery)}</span></div>
                  <div className="line total"><span>Total à encaisser</span><b data-testid="admin-new-order-total">{tnd(total)}</b></div>
                </div>
              </div>
            )}
          </div>

          {/* Client */}
          <div className="od-box">
            <label className="eyebrow">Client et livraison</label>
            <div className="grid sm:grid-cols-2 gap-x-4 mt-2">
              <Field label="Nom complet *"><input className="input" required minLength={2} value={customer.full_name} onChange={set("full_name")} data-testid="admin-new-order-name" /></Field>
              <Field label="Téléphone *"><input className="input" required placeholder="+216 20 000 000" value={customer.phone} onChange={set("phone")} data-testid="admin-new-order-phone" /></Field>
            </div>
            <Field label="E-mail (facultatif, pour envoyer la confirmation)">
              <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} data-testid="admin-new-order-email" />
            </Field>
            <Field label="Gouvernorat">
              <select className="input" value={customer.city} onChange={set("city")} data-testid="admin-new-order-city">
                {GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}
              </select>
            </Field>
            <DeliveryChoice choice={choice} testid="admin-new-order-delivery" />
            {!choice.relays.length && <p className="meta mb-3">Aucun point relais dans le gouvernorat {customer.city}.</p>}
            {way === "domicile" && <>
            <LocalityPicker gouvernorat={customer.city} value={customer.locality_id} onChange={pickLocality} testid="admin-new-order-locality" />
            <div className="grid sm:grid-cols-3 gap-x-4">
              <Field label="Délégation"><input className="input" value={customer.delegation} onChange={set("delegation")} /></Field>
              <Field label="Ville"><input className="input" value={customer.locality} onChange={set("locality")} /></Field>
              <Field label="Code postal"><input className="input" value={customer.postal_code} onChange={set("postal_code")} pattern="\d{4}" maxLength={4} inputMode="numeric" title="4 chiffres" /></Field>
            </div>
            <Field label="Adresse détaillée *"><input className="input" required minLength={4} value={customer.address} onChange={set("address")} placeholder="Rue, numéro, immeuble, étage…" data-testid="admin-new-order-address" /></Field>
            </>}
            <Field label="Note du client (visible sur le bon de livraison)"><textarea className="input" value={customer.note} onChange={set("note")} /></Field>
            <Field label="Note interne (admin uniquement)"><textarea className="input" maxLength={2000} value={adminNote} onChange={(e) => setAdminNote(e.target.value)} /></Field>
          </div>

          <label className="check">
            <input type="checkbox" checked={confirm || sold} disabled={sold} onChange={(e) => setConfirm(e.target.checked)} data-testid="admin-new-order-confirm" />
            Créer directement en « Confirmée » <span className="meta">{sold ? "(obligatoire avec un article déjà vendu)" : "(le stock est réservé tout de suite)"}</span>
          </label>
          <label className="check">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} data-testid="admin-new-order-consent" />
            Le client accepte de recevoir le suivi sur WhatsApp <span className="meta">(demande-lui ; sa réponse est enregistrée)</span>
          </label>
          <label className="check">
            <input type="checkbox" checked={notifyClient} onChange={(e) => setNotifyClient(e.target.checked)} data-testid="admin-new-order-notify" />
            Prévenir le client <span className="meta">(WhatsApp s'il a donné son accord{email.trim() ? ", et e-mail" : ""})</span>
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Annuler</button>
            <button className="btn btn-primary btn-sm" disabled={busy || !lines.length} data-testid="admin-new-order-submit">
              {busy ? "Création…" : `Créer la commande · ${tnd(total)}`}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
