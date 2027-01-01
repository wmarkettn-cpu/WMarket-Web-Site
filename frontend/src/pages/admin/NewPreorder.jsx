import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowLeft, ArrowRight, X, Search, Plus, Trash2, UserCheck } from "lucide-react";
import { useAuthedApi, tnd, imgUrl, GOUVERNORATS, apiError } from "@/lib/api";
import ProductLink from "@/pages/admin/ProductLink";
import CartEditor, { SitePicker } from "@/components/preorder/CartEditor";
import CartReview from "@/components/preorder/CartReview";
import { CartStepper, useCartSteps } from "@/components/preorder/CartSteps";
import { cartBody, emptyCart, isLink, linkIn } from "@/lib/webCarts";

const MAX_ITEMS = 10;
const BLANK = { name: "", url: "", option: "", qty: 1 };

/** What `path` finds for `q`, or null while there is nothing to show. */
function useSearch(path, q) {
  const api = useAuthedApi();
  const [found, setFound] = useState(null);
  useEffect(() => {
    setFound(null);
    if (q.trim().length < 2) return undefined;
    let live = true;
    const t = setTimeout(() => api("get", path, null, { params: { q: q.trim(), limit: 12 } })
      .then((r) => live && setFound(r)).catch((e) => live && toast.error(apiError(e, "Recherche impossible"))), 250);
    return () => { live = false; clearTimeout(t); };
  }, [api, path, q]);
  return found;
}

/** A pre-order entered by the shop for a client, with or without an account: a product of the shop, or articles to quote. */
export default function NewPreorder({ onClose, onCreated }) {
  const api = useAuthedApi();
  const [kind, setKind] = useState("stock");
  const [q, setQ] = useState("");
  const [product, setProduct] = useState(null);
  const [option, setOption] = useState("");
  const [qty, setQty] = useState(1);
  const [items, setItems] = useState([BLANK]);
  const [site, setSite] = useState("shein");
  const [cart, setCart] = useState(emptyCart());
  const [who, setWho] = useState("");
  const [account, setAccount] = useState(null);
  const [customer, setCustomer] = useState({ full_name: "", phone: "", city: "Tunis" });
  const [email, setEmail] = useState("");
  const [note, setNote] = useState("");
  const [adminNote, setAdminNote] = useState("");
  const [busy, setBusy] = useState(false);
  const steps = useCartSteps(site, cart, true);
  const step = kind === "web" && site !== "autre" ? steps.step : 0; // 0: everything on a single page
  const products = useSearch("/products", q)?.filter((p) => p.available);
  const accounts = useSearch("/admin/preorders/clients", who);

  const set = (k) => (e) => setCustomer({ ...customer, [k]: e.target.value });
  const setItem = (k, field) => (e) => setItems(items.map((i, j) => (j === k ? { ...i, [field]: e.target.value } : i)));
  const pickProduct = (p) => { setProduct(p); setOption(""); setQ(""); };
  const pickAccount = (a) => {
    setAccount(a);
    setWho("");
    setCustomer({ full_name: a.name || customer.full_name, phone: a.phone || customer.phone, city: GOUVERNORATS.includes(a.city) ? a.city : customer.city });
  };

  const submit = async (e) => {
    e.preventDefault();
    if (step > 0 && steps.justMoved()) return undefined;
    if (step === 1 || step === 2) return steps.next();
    if (kind === "stock" && !product) return toast.error("Choisis le produit à précommander");
    const web = kind === "web" && site !== "autre" ? { ...cart, url: linkIn(cart.url) } : null;
    if (!/^[0-9+\s]{8,20}$/.test(customer.phone)) return toast.error("Numéro de téléphone invalide");
    setBusy(true);
    try {
      const doc = await api("post", "/admin/preorders", {
        ...(kind === "stock" ? { product_id: product.id, option, qty: Number(qty) } : web ? cartBody(site, web) : { items: items.map((i) => ({ ...i, url: i.url.trim(), qty: Number(i.qty) })) }),
        user_id: account?.user_id, email: account ? "" : email.trim(), customer, note, admin_note: adminNote,
      });
      toast.success(`Précommande ${doc.number} créée`);
      onCreated(doc);
    } catch (err) { toast.error(apiError(err, "Création de la précommande impossible")); }
    finally { setBusy(false); }
  };

  return (
    <div className="modal">
      <form className="modal-box modal-wide" role="dialog" aria-modal="true" aria-label="Nouvelle précommande" onSubmit={submit} data-testid="admin-new-preorder">
        <div className="modal-head">
          <h3>Nouvelle précommande</h3>
          <button type="button" className="icon-btn" onClick={onClose} title="Fermer" aria-label="Fermer"><X size={16} /></button>
        </div>
        <div style={{ padding: "18px 22px" }} className="grid gap-4">
          {step > 0 && <CartStepper step={step} last="Client" />}
          {step < 2 && <div className="pills">
            {[["stock", "Produit de la boutique"], ["web", "Article à chercher (devis)"]].map(([k, label]) => (
              <button type="button" key={k} className={`pill ${kind === k ? "active" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)} data-testid={`new-preorder-kind-${k}`}>{label}</button>
            ))}
          </div>}

          {kind === "stock" ? (
            <div className="od-box">
              <label className="eyebrow" htmlFor="np-search">Produit</label>
              {product ? (
                <>
                  <div className="flex gap-3 items-center mt-2 mb-3" data-testid="new-preorder-product">
                    <img src={imgUrl(product.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm" />
                    <div className="flex-1 min-w-0 text-sm"><b><ProductLink id={product.id} onSaved={() => api("get", `/products/${product.id}`).then(setProduct).catch(() => { setProduct(null); toast.warning("Ce produit n'est plus en vente"); })}>{product.name}</ProductLink></b><div className="meta">{tnd(product.price)} · {product.stock > 0 ? `${product.stock} en stock` : "Rupture de stock"}</div></div>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setProduct(null)}>Changer</button>
                  </div>
                  {product.stock > 0 && <div className="od-note mb-3">Ce produit est en stock. Continue seulement si la taille ou la quantité voulue manque ; sinon, saisis plutôt une commande.</div>}
                  <div className="grid sm:grid-cols-2 gap-x-4">
                    <div className="field"><label htmlFor="np-option">Taille, couleur…{product.options?.length > 0 && " *"}</label>
                      <input id="np-option" className="input" list="np-options" required={product.options?.length > 0} maxLength={80} value={option} onChange={(e) => setOption(e.target.value)} data-testid="new-preorder-option" />
                      <datalist id="np-options">{product.options?.map((o) => <option key={o} value={o} />)}</datalist></div>
                    <div className="field"><label htmlFor="np-qty">Quantité</label><input id="np-qty" className="input" type="number" required min={1} max={50} value={qty} onChange={(e) => setQty(e.target.value)} data-testid="new-preorder-qty" /></div>
                  </div>
                </>
              ) : (
                <>
                  <div className="search mt-2"><Search size={15} /><input id="np-search" placeholder="Nom, marque, référence…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} data-testid="new-preorder-search" /></div>
                  <div className="grid gap-1 mt-2">
                    {products?.map((p) => (
                      <button type="button" key={p.id} className="address-pick flex items-center gap-3" onClick={() => pickProduct(p)} data-testid={`new-preorder-add-${p.id}`}>
                        <img src={imgUrl(p.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm" />
                        <span className="flex-1 min-w-0"><b>{p.name}</b> <span className="meta">· {p.brand} · {p.sku}</span>
                          <div className="meta">{p.stock > 0 ? `${p.stock} en stock` : "Rupture de stock"}</div></span>
                        <span className="mono">{tnd(p.price)}</span>
                      </button>
                    ))}
                  </div>
                  {products?.length === 0 && <div className="meta mt-2">Aucun produit en vente pour « {q} ».</div>}
                </>
              )}
            </div>
          ) : (
            <div className="od-box">
              {step < 2 && <><p className="meta mb-3">Tu indiqueras les prix et la date de réception juste après, dans l'offre.</p>
              <div className="mb-4"><SitePicker site={site} onChange={setSite} prefix="new-preorder" /></div></>}
              {step === 2 && <p className="meta mb-3">Vérifie avec le client la taille, la couleur et la quantité de chaque article.</p>}
              {step === 3 && <CartReview site={site} cart={cart} shop />}
              {site !== "autre" && <CartEditor key={site} part={["source", "items", "none"][step - 1]} onRead={steps.onRead} site={site} cart={cart} onChange={setCart} onShein={(url) => { setCart((c) => ({ ...c, url })); setSite("shein"); }} shop />}
              {site === "autre" && items.map((i, k) => (
                <div key={k} className="mb-3 pb-2 border-b border-[var(--ligne)]">
                  <div className="flex justify-between items-center mb-2"><span className="eyebrow">Article {k + 1}</span>
                    {items.length > 1 && <button type="button" className="icon-btn sm" onClick={() => setItems(items.filter((_, j) => j !== k))} title="Retirer" aria-label={`Retirer l'article ${k + 1}`}><Trash2 size={12} /></button>}</div>
                  <div className="grid sm:grid-cols-2 gap-x-4">
                    <div className="field"><label htmlFor={`np-name-${k}`}>Nom de l'article *</label><input id={`np-name-${k}`} className="input" required minLength={2} maxLength={200} value={i.name} onChange={setItem(k, "name")} data-testid={`new-preorder-name-${k}`} /></div>
                    <div className="field"><label htmlFor={`np-url-${k}`}>Lien (facultatif)</label><input id={`np-url-${k}`} className="input" type="url" pattern="[Hh][Tt][Tt][Pp][Ss]?://.+" title="Le lien commence par https://" maxLength={2000} placeholder="https://…" value={i.url} onChange={setItem(k, "url")} data-testid={`new-preorder-url-${k}`} /></div>
                    <div className="field"><label htmlFor={`np-opt-${k}`}>Taille, couleur…</label><input id={`np-opt-${k}`} className="input" maxLength={120} value={i.option} onChange={setItem(k, "option")} /></div>
                    <div className="field"><label htmlFor={`np-qty-${k}`}>Quantité</label><input id={`np-qty-${k}`} className="input" type="number" required min={1} max={50} value={i.qty} onChange={setItem(k, "qty")} /></div>
                  </div>
                </div>
              ))}
              {site === "autre" && items.length < MAX_ITEMS && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setItems([...items, BLANK])}><Plus size={13} /> Ajouter un article</button>}
            </div>
          )}

          {(step === 0 || step === 3) && <div className="od-box">
            <label className="eyebrow" htmlFor="np-who">Client</label>
            {account ? (
              <div className="od-note mt-2 mb-3 flex items-center gap-2 flex-wrap" data-testid="new-preorder-account">
                <UserCheck size={14} /><span className="flex-1 min-w-0">Compte de <b>{account.name || account.email}</b> : le client suivra la précommande dans son espace client.</span>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAccount(null)}>Détacher</button>
              </div>
            ) : (
              <>
                <div className="search mt-2"><Search size={15} /><input id="np-who" placeholder="Chercher son compte : nom, e-mail, téléphone…" value={who} onChange={(e) => setWho(e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} data-testid="new-preorder-client-search" /></div>
                <div className="grid gap-1 mt-2">
                  {accounts?.map((a) => (
                    <button type="button" key={a.user_id} className="address-pick text-left" onClick={() => pickAccount(a)} data-testid={`new-preorder-client-${a.user_id}`}><b>{a.name || "Sans nom"}</b> <span className="meta">{[a.email, a.phone].filter(Boolean).join(" · ")}</span></button>
                  ))}
                </div>
                <p className="meta mt-2 mb-3">{accounts?.length === 0 ? "Aucun compte trouvé. " : ""}Pas de compte ? Remplis simplement ses coordonnées.</p>
              </>
            )}
            <div className="grid sm:grid-cols-2 gap-x-4">
              <div className="field"><label htmlFor="np-name">Nom complet *</label><input id="np-name" className="input" required minLength={2} maxLength={120} value={customer.full_name} onChange={set("full_name")} data-testid="new-preorder-client-name" /></div>
              <div className="field"><label htmlFor="np-phone">Téléphone *</label><input id="np-phone" className="input" type="tel" required placeholder="+216 20 000 000" value={customer.phone} onChange={set("phone")} data-testid="new-preorder-client-phone" /></div>
              <div className="field"><label htmlFor="np-city">Gouvernorat</label><select id="np-city" className="input" value={customer.city} onChange={set("city")}>{GOUVERNORATS.map((g) => <option key={g}>{g}</option>)}</select></div>
              {!account && <div className="field"><label htmlFor="np-email">E-mail (facultatif)</label><input id="np-email" className="input" type="email" maxLength={200} value={email} onChange={(e) => setEmail(e.target.value)} /></div>}
            </div>
            <div className="field"><label htmlFor="np-note">Demande du client{account && " (visible par le client)"}</label><textarea id="np-note" className="input" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
            <div className="field"><label htmlFor="np-admin-note">Note interne (invisible pour le client)</label><textarea id="np-admin-note" className="input" maxLength={2000} value={adminNote} onChange={(e) => setAdminNote(e.target.value)} /></div>
          </div>}

          <div className="flex justify-end gap-2 flex-wrap">
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Annuler</button>
            {step === 1 && !cart.items.length && isLink(linkIn(cart.url)) && <button type="button" className="btn btn-ghost btn-sm" onClick={() => steps.next(true)} data-testid="cart-step-link">Continuer avec le lien seul</button>}
            {step > 1 && <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => steps.setStep(step === 3 && !cart.items.length ? 1 : step - 1)} data-testid="cart-step-back"><ArrowLeft size={13} /> Retour</button>}
            {step === 1 || step === 2 ? <button className="btn btn-primary btn-sm" data-testid="cart-step-next">{step === 1 ? "Voir les articles" : "Continuer"} <ArrowRight size={13} /></button>
              : <button className="btn btn-primary btn-sm" disabled={busy} data-testid="new-preorder-submit">{busy ? "Création…" : "Créer la précommande"}</button>}
          </div>
        </div>
      </form>
    </div>
  );
}
