import { useRef, useState } from "react";
import { toast } from "sonner";
import { X, Upload, Star, ChevronLeft, ChevronRight, Bell, Camera, Images, Sparkles } from "lucide-react";
import { useAuthedApi, apiError, imgUrl, tnd, fmtDate, fmtDateTime, todayTn, GENDERS, DEFAULT_DESCRIPTION } from "@/lib/api";
import { shrinkPhoto } from "@/lib/photo";

const EMPTY = {
  sku: "", name: "", name_ar: "", brand: "", category: "electronique", subcategory: "", price: "", promo_price: "", promo_start: "", promo_end: "",
  stock: 10, low_stock_threshold: 3, description: DEFAULT_DESCRIPTION, description_ar: "", details: "", images: [], options: [], featured: false,
  condition: "neuf", gender: "", status: "active", loyalty_eligible: true, purchase_price: "", purchase_order_id: "", purchase_qty: "", purchase_sold: "", purchase_sold_price: "",
};

const MAX_PHOTOS = 4; // read by the AI at once (same limit as the backend)
const AI_FIELDS = ["name", "name_ar", "brand", "category", "subcategory", "gender", "price", "description", "description_ar"];
const CONFIDENCE = { haute: "Produit identifié", moyenne: "Produit reconnu en partie", faible: "Produit peu reconnaissable" };

/** Promotion state shown live in the form (same rules as the backend). */
function promoInfo(f) {
  const price = Number(f.price), promo = Number(f.promo_price);
  if (f.promo_price === "" || !promo) return null;
  if (!price || promo >= price) return { error: "Le prix promotionnel doit être inférieur au prix normal" };
  if (f.promo_start && f.promo_end && f.promo_end < f.promo_start) return { error: "La date de fin doit être après la date de début" };
  const today = todayTn();
  const state = f.promo_start && f.promo_start > today ? `programmée à partir du ${fmtDate(f.promo_start)}`
    : f.promo_end && f.promo_end < today ? "terminée (prix normal appliqué)"
    : f.promo_end ? `en cours jusqu'au ${fmtDate(f.promo_end)}` : "en cours, sans date de fin";
  return { off: Math.round((1 - promo / price) * 100), state };
}

export default function ProductForm({ product, cats, subcategories = {}, purchaseOrders = [], onClose, onSaved }) {
  const api = useAuthedApi();
  const firstCategory = cats.some((c) => c.slug === EMPTY.category) ? EMPTY.category : cats[0]?.slug || "";
  const [f, setF] = useState({
    ...EMPTY, category: firstCategory, ...product,
    promo_price: product.promo_price ?? "", promo_start: product.promo_start || "", promo_end: product.promo_end || "",
    status: product.status === "inactive" ? "inactive" : "active", options: product.options || [],
    purchase_price: product.purchase_price ?? "", purchase_order_id: product.purchase_order_id || "", purchase_qty: product.purchase_qty ?? "",
    purchase_sold: product.purchase_sold || "", purchase_sold_price: product.purchase_sold_price ?? "",
  });
  const [optText, setOptText] = useState((product.options || []).join(", "));
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");  // photo analysis in progress: what it is doing
  const [ai, setAi] = useState(null);  // last proposal read from the photos
  // Values the AI may replace: the form's defaults, then its own proposals. Anything typed by the admin is kept.
  const untouched = useRef({ ...EMPTY, category: firstCategory, options: "", ...(product.name ? { category: null } : {}) });
  const latest = useRef();  // the form as it is now: the admin may type while the photos are being read
  latest.current = { f, optText };
  const [announce, setAnnounce] = useState(false);  // notify every client once the product is saved
  const set = (k) => (e) => setF((prev) => ({ ...prev, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const promo = promoInfo(f);
  const margin = f.purchase_price !== "" && Number(f.price) > 0 ? (promo && !promo.error ? Number(f.promo_price) : Number(f.price)) - Number(f.purchase_price) : null;
  const gendered = !!cats.find((c) => c.slug === f.category)?.gendered;
  const subs = subcategories[f.category] || [];
  const ownImages = f.images.filter((src) => src.startsWith("/api/files/"));  // the AI only reads images stored on the site

  const sendImages = async (files) => {
    const urls = [];
    for (const file of files) {
      const fd = new FormData();
      fd.append("file", await shrinkPhoto(file));
      const { url } = await api("post", "/admin/upload", fd);
      urls.push(url);
      setF((prev) => ({ ...prev, images: [...prev.images, url] }));
    }
    return urls;
  };

  const upload = async (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    if (!files.length) return;
    setBusy(true);
    try { await sendImages(files); }
    catch (err) { toast.error(apiError(err, "Échec de l'envoi de l'image")); }
    finally { setBusy(false); }
  };

  const applyProposal = (p) => {
    const free = (k, current) => current === "" || current === untouched.current[k];
    const values = { ...p, price: p.price ?? "", description: p.description && `${p.description}\n${DEFAULT_DESCRIPTION}` };
    const now = latest.current;
    const next = { ...now.f }, filled = {};
    for (const k of AI_FIELDS) {
      if (!values[k] || !free(k, now.f[k])) continue;
      // A sub-category or a gender only makes sense in the category it was proposed for
      if ((k === "subcategory" || k === "gender") && next.category !== p.category) continue;
      next[k] = filled[k] = values[k];
    }
    const options = p.options.join(", ");
    if (options && free("options", now.optText)) { setOptText(options); filled.options = options; }
    untouched.current = { ...untouched.current, ...filled };
    setF((prev) => ({ ...prev, ...filled }));
    setAi({ ...p, filled: Object.keys(filled).length });
  };

  const analyze = async (images) => {
    setStep("Lecture des photos par l'IA…");
    applyProposal(await api("post", "/admin/products/analyze", { images }));
  };

  /** Photos taken or chosen for the AI: they are also added to the product's images. */
  const readPhotos = async (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    if (!files.length) return;
    setBusy(true); setAi(null); setStep("Envoi des photos…");
    try {
      const urls = await sendImages(files);
      await analyze([...ownImages, ...urls].slice(-MAX_PHOTOS));
    } catch (err) { toast.error(apiError(err, "L'analyse des photos a échoué")); }
    finally { setBusy(false); setStep(""); }
  };

  const readAgain = async () => {
    setBusy(true); setAi(null);
    try { await analyze(ownImages.slice(0, MAX_PHOTOS)); }
    catch (err) { toast.error(apiError(err, "L'analyse des photos a échoué")); }
    finally { setBusy(false); setStep(""); }
  };

  const moveImage = (i, to) => setF((prev) => {
    const images = [...prev.images];
    const [img] = images.splice(i, 1);
    images.splice(Math.max(0, Math.min(to, images.length)), 0, img);
    return { ...prev, images };
  });

  const save = async (e) => {
    e.preventDefault();
    if (!f.images.length && f.status === "active") return toast.error("Ajoute au moins une image, ou passe le produit en « Inactif »");
    if (promo?.error) return toast.error(promo.error);
    setBusy(true);
    const hasPromo = f.promo_price !== "" && Number(f.promo_price) > 0;
    const body = {
      sku: f.sku.trim(), name: f.name, name_ar: f.name_ar, brand: f.brand, category: f.category, subcategory: f.subcategory,
      description: f.description, description_ar: f.description_ar, details: f.details, images: f.images, featured: f.featured, condition: f.condition || "neuf",
      gender: gendered ? f.gender || "" : "",
      price: Number(f.price), promo_price: hasPromo ? Number(f.promo_price) : null,
      promo_start: hasPromo ? f.promo_start || null : null, promo_end: hasPromo ? f.promo_end || null : null,
      stock: Number(f.stock), stock_seen: product.id ? product.stock : null, low_stock_threshold: Number(f.low_stock_threshold || 0), status: f.status, loyalty_eligible: f.loyalty_eligible !== false,
      purchase_price: f.purchase_price === "" ? null : Number(f.purchase_price), purchase_order_id: f.purchase_order_id || null,
      purchase_qty: f.purchase_order_id && f.purchase_qty !== "" ? Number(f.purchase_qty) : null,
      purchase_sold: Number(f.purchase_sold || 0), purchase_sold_price: Number(f.purchase_sold) > 0 && f.purchase_sold_price !== "" ? Number(f.purchase_sold_price) : null,
      options: optText.split(",").map((s) => s.trim()).filter(Boolean),
    };
    try {
      const saved = await (product.id ? api("put", `/admin/products/${product.id}`, body) : api("post", "/admin/products", body));
      toast.success("Produit enregistré");
      if (announce && f.status === "active") {
        try {
          const r = await api("post", `/admin/products/${saved.id}/announce`);
          toast.success(r.sent ? `Notification envoyée à ${r.sent} client(s)` : "Tous les clients avaient déjà été prévenus de ce produit");
        } catch (err) { toast.error(`Produit enregistré, mais la notification n'est pas partie : ${apiError(err)}`); }
      }
      onSaved();
    } catch (err) { toast.error(apiError(err)); }
    finally { setBusy(false); }
  };

  return (
    <div className="modal" data-testid="product-form-modal">
      <form className="modal-box modal-wide" onSubmit={save}>
        <div className="modal-head">
          <h3>{product.id ? "Modifier le produit" : product.duplicateOf ? "Dupliquer le produit" : "Nouveau produit"}</h3>
          <button type="button" onClick={onClose} data-testid="product-form-close"><X size={20} /></button>
        </div>
        <div style={{ padding: 22 }}>
          <div className="form-section">Remplir avec une photo</div>
          <fieldset className="ai-photo" disabled={busy} data-testid="product-form-ai">
            <div className="flex gap-2 flex-wrap">
              <label className={`btn btn-primary btn-sm ${busy ? "disabled" : ""}`}><Camera size={14} /> Prendre une photo
                <input type="file" accept="image/*" capture="environment" hidden onChange={readPhotos} data-testid="product-form-ai-camera" />
              </label>
              <label className={`btn btn-ghost btn-sm ${busy ? "disabled" : ""}`}><Images size={14} /> Choisir des photos
                <input type="file" accept="image/*" multiple hidden onChange={readPhotos} data-testid="product-form-ai-files" />
              </label>
              {ownImages.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={readAgain} data-testid="product-form-ai-again"><Sparkles size={14} /> Analyser les images de la fiche</button>}
            </div>
            <div className="form-hint" role="status" data-testid="product-form-ai-status">
              {step ? <><Sparkles size={13} className="inline spin" /> {step}</>
                : ai ? <><b>{CONFIDENCE[ai.confidence]}</b> : {ai.filled ? `${ai.filled} champ(s) rempli(s)` : "aucun champ à compléter"}. {ai.to_check && <>À vérifier : {ai.to_check} </>}Relis la fiche, puis saisis {f.price ? "" : "le prix et "}la quantité en stock.</>
                : "L'IA reconnaît le produit et propose le nom, la marque, la catégorie et les descriptions en français et en arabe. Cadre bien la marque ou l'étiquette. Ce que tu as déjà saisi n'est pas remplacé."}
            </div>
          </fieldset>

          <div className="form-section">Identification</div>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Référence / SKU</label>
              <input className="input mono" value={f.sku} onChange={set("sku")} maxLength={64} placeholder={product.id ? "" : "Automatique si vide (P-XXXXXXXX)"} data-testid="product-form-sku" />
            </div>
            <div className="field"><label>Statut</label>
              <select className="input" value={f.status} onChange={set("status")} data-testid="product-form-status">
                <option value="active">Actif : en vente sur la boutique</option>
                <option value="inactive">Inactif : masqué de la boutique</option>
              </select>
            </div>
            <div className="field"><label>Nom (français)</label><input className="input" required maxLength={200} value={f.name} onChange={set("name")} data-testid="product-form-name" /></div>
            <div className="field"><label>Nom (arabe)</label><input className="input" dir="rtl" lang="ar" maxLength={200} value={f.name_ar} onChange={set("name_ar")} data-testid="product-form-name-ar" /></div>
            <div className="field"><label>Marque (facultative)</label><input className="input" maxLength={100} value={f.brand} onChange={set("brand")} data-testid="product-form-brand" /></div>
          </div>

          <div className="form-section">Classement</div>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Catégorie</label>
              <select className="input" value={f.category} onChange={set("category")} data-testid="product-form-category">
                {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Sous-catégorie</label>
              <input className="input" list="product-form-subcategories" maxLength={80} value={f.subcategory} onChange={set("subcategory")} placeholder={subs.length ? `Ex. ${subs.slice(0, 2).join(", ")}` : "Ex. Montres, Casques…"} data-testid="product-form-subcategory" />
              <datalist id="product-form-subcategories">{subs.map((s) => <option key={s} value={s} />)}</datalist>
            </div>
          </div>
          {gendered && (
            <div className="grid sm:grid-cols-2 gap-x-4">
              <div className="field"><label>Genre</label>
                <select className="input" value={f.gender || ""} onChange={set("gender")} data-testid="product-form-gender">
                  <option value="">Non précisé</option>
                  {GENDERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              </div>
              {f.category === "chaussures" && (
                <div className="field"><label>État</label>
                  <select className="input" value={f.condition || "neuf"} onChange={set("condition")} data-testid="product-form-condition">
                    <option value="neuf">Jamais porté</option><option value="occasion">Occasion — bon état</option>
                  </select>
                </div>
              )}
            </div>
          )}

          <div className="form-section">Prix et promotion</div>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Prix de vente (DT)</label><input className="input" type="number" step="0.001" min="0.001" required value={f.price} onChange={set("price")} data-testid="product-form-price" /></div>
            <div className="field"><label>Prix promotionnel (DT, facultatif)</label>
              <input className="input" type="number" step="0.001" min="0.001" value={f.promo_price} onChange={set("promo_price")} data-testid="product-form-promo-price" />
            </div>
          </div>
          {f.promo_price !== "" && (
            <div className="grid sm:grid-cols-2 gap-x-4">
              <div className="field"><label>Début de la promotion</label><input className="input" type="date" value={f.promo_start} onChange={set("promo_start")} data-testid="product-form-promo-start" /></div>
              <div className="field"><label>Fin de la promotion</label><input className="input" type="date" min={f.promo_start || undefined} value={f.promo_end} onChange={set("promo_end")} data-testid="product-form-promo-end" /></div>
            </div>
          )}
          {promo && (
            <div className={`form-hint ${promo.error ? "error" : ""}`} data-testid="product-form-promo-info">
              {promo.error || <>−{promo.off} % : {tnd(f.promo_price)} au lieu de {tnd(f.price)} · promotion {promo.state}. Laisse les dates vides pour une promotion sans limite.</>}
            </div>
          )}

          <div className="form-section">Achat fournisseur (jamais affiché aux clients)</div>
          <div className="grid sm:grid-cols-3 gap-x-4">
            <div className="field"><label>Prix d'achat (DT)</label><input className="input" type="number" step="0.001" min="0" value={f.purchase_price} onChange={set("purchase_price")} data-testid="product-form-purchase-price" /></div>
            <div className="field"><label>Bon de commande</label>
              <select className="input" value={f.purchase_order_id} onChange={set("purchase_order_id")} data-testid="product-form-purchase-order">
                <option value="">Aucun</option>
                {purchaseOrders.map((o) => <option key={o.id} value={o.id}>{o.reference}{o.supplier && ` · ${o.supplier}`}</option>)}
              </select>
            </div>
            {f.purchase_order_id && <div className="field"><label>Quantité achetée</label><input className="input" type="number" step="1" min="0" placeholder="Stock + vendus si vide" value={f.purchase_qty} onChange={set("purchase_qty")} data-testid="product-form-purchase-qty" /></div>}
            <div className="field"><label>Vendu hors site (quantité)</label><input className="input" type="number" step="1" min="0" placeholder="0" value={f.purchase_sold} onChange={set("purchase_sold")} title="Pièces vendues sans commande sur le site" data-testid="product-form-sold" /></div>
            {Number(f.purchase_sold) > 0 && <div className="field"><label>Prix vendu (DT, par pièce)</label><input className="input" type="number" step="0.001" min="0" placeholder="Inconnu si vide" value={f.purchase_sold_price} onChange={set("purchase_sold_price")} data-testid="product-form-sold-price" /></div>}
          </div>
          {margin !== null && <div className={`form-hint ${margin < 0 ? "error" : ""}`} data-testid="product-form-margin">Bénéfice par pièce : {tnd(margin)}{promo && !promo.error && " (au prix promotionnel)"}</div>}

          <div className="form-section">Stock</div>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Quantité en stock</label><input className="input" type="number" min="0" step="1" required value={f.stock} onChange={set("stock")} data-testid="product-form-stock" /></div>
            <div className="field"><label>Seuil d'alerte de stock</label><input className="input" type="number" min="0" step="1" required value={f.low_stock_threshold} onChange={set("low_stock_threshold")} title="Le produit est signalé « stock faible » quand il en reste ce nombre ou moins" data-testid="product-form-low-stock" /></div>
          </div>
          <div className="field"><label>{f.category === "chaussures" ? "Pointures (séparées par des virgules)" : "Options (séparées par des virgules)"}</label><input className="input" placeholder="S, M, L ou Noir, Blanc" value={optText} onChange={(e) => setOptText(e.target.value)} data-testid="product-form-options" /></div>

          <div className="form-section">Descriptions</div>
          <div className="field"><label>Description (français)</label><textarea className="input" rows={4} value={f.description} onChange={set("description")} data-testid="product-form-description" /></div>
          <div className="field"><label>Description (arabe)</label><textarea className="input" rows={3} dir="rtl" lang="ar" value={f.description_ar} onChange={set("description_ar")} data-testid="product-form-description-ar" /></div>
          <div className="field">
            <label>Détail produit</label>
            <textarea className="input" rows={5} maxLength={5000} dir="auto" placeholder={"Matière : cuir\nSemelle : gomme\nFermeture : lacets"} value={f.details} onChange={set("details")} data-testid="product-form-details" />
            <p className="meta mt-1">Affiché dans la fiche produit sous « Détail produit », un menu que le client ouvre et ferme. Vide = menu masqué.</p>
          </div>

          <div className="form-section">Images</div>
          <div className="field">
            <label>La première image est l'image principale</label>
            <div className="flex flex-wrap gap-2">
              {f.images.map((src, i) => (
                <div key={src} className={`img-tile ${i === 0 ? "main" : ""}`} data-testid={`product-form-image-${i}`}>
                  <img src={imgUrl(src)} alt="" />
                  {i === 0 && <span className="img-main-tag">Principale</span>}
                  <button type="button" className="img-btn img-remove" onClick={() => setF((prev) => ({ ...prev, images: prev.images.filter((_, k) => k !== i) }))} title="Retirer" data-testid={`product-form-remove-image-${i}`}><X size={12} /></button>
                  <div className="img-tools">
                    <button type="button" className="img-btn" disabled={i === 0} onClick={() => moveImage(i, i - 1)} title="Déplacer à gauche"><ChevronLeft size={12} /></button>
                    {i > 0 && <button type="button" className="img-btn" onClick={() => moveImage(i, 0)} title="Définir comme image principale" data-testid={`product-form-main-image-${i}`}><Star size={12} /></button>}
                    <button type="button" className="img-btn" disabled={i === f.images.length - 1} onClick={() => moveImage(i, i + 1)} title="Déplacer à droite"><ChevronRight size={12} /></button>
                  </div>
                </div>
              ))}
              <label className="img-tile img-add y text-xs mono">
                <Upload size={16} />{busy ? "…" : "Ajouter"}
                <input type="file" accept="image/*" multiple hidden onChange={upload} data-testid="product-form-upload-input" />
              </label>
            </div>
          </div>
          <div className="flex gap-6 flex-wrap mb-5">
            <label className="flex items-center gap-2 meta"><input type="checkbox" checked={f.featured} onChange={set("featured")} data-testid="product-form-featured" /> Mettre en avant</label>
            <label className="flex items-center gap-2 meta"><input type="checkbox" checked={f.loyalty_eligible !== false} onChange={set("loyalty_eligible")} data-testid="product-form-loyalty" /> Rapporte des points fidélité (1 DT = 1 point)</label>
          </div>
          <div className="form-section">Annonce aux clients</div>
          <div className="mb-5" data-testid="product-form-announce-section">
            <label className="flex items-center gap-2 meta">
              <input type="checkbox" checked={announce && f.status === "active"} disabled={f.status !== "active"} onChange={(e) => setAnnounce(e.target.checked)} data-testid="product-form-announce" />
              <Bell size={14} /> {product.announced_at ? "Prévenir aussi les clients inscrits depuis la dernière annonce" : "Notifier tous les clients de ce nouveau produit"}
            </label>
            <div className="form-hint">
              {f.status !== "active" ? "Seul un produit actif peut être annoncé : passe-le en « Actif » pour prévenir les clients."
                : "À l'enregistrement, chaque client reçoit une notification sur le site (cloche en haut de page) qui ouvre la fiche du produit. Un client n'est prévenu qu'une fois par produit."}
              {product.announced_at && <> Déjà annoncé le {fmtDateTime(product.announced_at)} à {product.announced_count || 0} client(s).</>}
            </div>
          </div>
          {product.id && (
            <div className="meta mb-4" data-testid="product-form-dates">
              Créé le {fmtDateTime(product.created_at)} · modifié le {fmtDateTime(product.updated_at || product.created_at)}
              {product.order_count > 0 && <> · présent dans {product.order_count} commande(s)</>}
            </div>
          )}
          <button className="btn btn-primary w-full" disabled={busy} data-testid="product-form-submit">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}
