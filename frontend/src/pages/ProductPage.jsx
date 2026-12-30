import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import axios from "axios";
import { toast } from "sonner";
import { Plus, Minus, ShoppingCart, Truck, Banknote, ShieldCheck, ChevronLeft, Clock } from "lucide-react";
import { API, imgUrl, tnd, fmtDate, deliveryFor, GENDER_LABELS } from "@/lib/api";
import { useCart } from "@/context/CartContext";
import { trackViewItem } from "@/lib/analytics";
import { Stamp } from "@/components/shop/ProductCard";
import { groupKey, sizesOf } from "@/lib/variants";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import WishlistButton from "@/components/shop/WishlistButton";
import PreorderDialog from "@/components/preorder/PreorderDialog";

export default function ProductPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [p, setP] = useState(null);
  const [variants, setVariants] = useState([]);
  const [error, setError] = useState(false);
  const [img, setImg] = useState(0);
  const [option, setOption] = useState("");
  const [qty, setQty] = useState(1);
  const [preorder, setPreorder] = useState(params.get("precommande") === "1"); // link of a sold-out card
  const closePreorder = useCallback(() => setPreorder(false), []);
  const { add, setOpen } = useCart();

  useEffect(() => {
    setP(null); setImg(0); setQty(1);
    axios.get(`${API}/products/${id}`).then((r) => {
      const prod = r.data;
      setP(prod); setVariants([prod]);
      trackViewItem(prod);
      const wanted = params.get("taille");
      setOption(prod.options?.includes(wanted) ? wanted : prod.options?.[0] || "");
      // The same model in other sizes (separate products, each with its own stock)
      axios.get(`${API}/products`, { params: { category: prod.category, brand: prod.brand || undefined, q: prod.name.trim(), limit: 50 } })
        .then((s) => {
          const same = s.data.filter((v) => groupKey(v) === groupKey(prod));
          setVariants(same.some((v) => v.id === prod.id) ? same : [prod, ...same]);
        })
        .catch(() => {});
    }).catch(() => setError(true));
    window.scrollTo(0, 0);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const sizes = useMemo(() => sizesOf(variants), [variants]);
  const pickSize = (s) => {
    if (s.product.id === id) setOption(s.size);
    else navigate(`/produit/${s.product.id}?taille=${encodeURIComponent(s.size)}`, { replace: true });
  };

  if (error) return <div className="wrap empty" data-testid="product-not-found">Produit introuvable. <Link to="/" className="y">Retour</Link></div>;
  if (!p) return <div className="wrap empty">Chargement…</div>;
  const unavailable = p.available === false;
  const out = unavailable || p.stock <= 0;
  const sub = p.price * qty;
  const delivery = deliveryFor(sub);

  return (
    <div className="wrap" data-testid="product-page">
      <Link to="/#catalogue" className="meta inline-flex items-center gap-1 mt-8 hover:text-[var(--jaune)]" data-testid="product-back-link"><ChevronLeft size={14} /> Retour au catalogue</Link>
      <div className="pdp" style={{ paddingTop: 20 }}>
        <div>
          <div className="pdp-main">
            <img src={imgUrl(p.images?.[img])} alt={p.name} data-testid="product-main-image" />
            <Stamp product={p} />
          </div>
          {p.images?.length > 1 && (
            <div className="thumbs">
              {p.images.map((src, i) => (
                <button key={src} className={i === img ? "active" : ""} onClick={() => setImg(i)} data-testid={`product-thumb-${i}`}><img src={imgUrl(src)} alt="" /></button>
              ))}
            </div>
          )}
        </div>
        <div>
          <div className="brand">{p.brand}{GENDER_LABELS[p.gender] && <> · {GENDER_LABELS[p.gender]}</>}</div>
          <h1 data-testid="product-name">{p.name}</h1>
          {p.name_ar && <div className="pdp-ar" dir="rtl" lang="ar" data-testid="product-name-ar">{p.name_ar}</div>}
          <div className="mb-6">
            <span className="big-price" data-testid="product-price">{tnd(p.price)}</span>
            {p.old_price && <span className="old">{tnd(p.old_price)}</span>}
            {p.old_price && p.promo_end && <div className="meta mt-2" data-testid="product-promo-end">Promotion valable jusqu'au {fmtDate(p.promo_end)}</div>}
          </div>
          {unavailable && <div className="unavailable" data-testid="product-unavailable">Ce produit n'est plus disponible à la vente pour le moment.</div>}
          <p className="text-[color:var(--texte-2)] leading-relaxed mb-6 whitespace-pre-line" data-testid="product-description">{p.description}</p>
          {p.description_ar && <p className="text-[color:var(--texte-2)] leading-relaxed mb-6 whitespace-pre-line" dir="rtl" lang="ar" data-testid="product-description-ar">{p.description_ar}</p>}
          {sizes.length > 0 && (
            <>
              <div className="filter-label">{p.category === "chaussures" ? "Pointure" : "Option"}</div>
              <div className="size-row mb-5">
                {sizes.map((s) => (
                  <button key={s.size} className={`size-pill ${s.size === option && s.product.id === id ? "active" : ""} ${s.available ? "" : "sold-out"}`}
                    onClick={() => pickSize(s)} title={s.available ? undefined : "Taille épuisée : à précommander"}
                    aria-label={s.available ? s.size : `${s.size} (épuisée)`} data-testid={`product-option-${s.size}`}>{s.size}</button>
                ))}
              </div>
            </>
          )}
          <div className="flex items-center gap-4 mb-6">
            {!out && <div className="qty">
              <button onClick={() => setQty(Math.max(1, qty - 1))} data-testid="product-qty-minus"><Minus size={13} /></button>
              <span data-testid="product-qty">{qty}</span>
              <button onClick={() => setQty(Math.min(p.stock, qty + 1))} data-testid="product-qty-plus"><Plus size={13} /></button>
            </div>}
            <span className="meta" data-testid="product-stock">{unavailable ? "Indisponible" : out ? "Épuisé" : `${p.stock} en stock`}</span>
          </div>
          <div className="panel mb-5" style={{ padding: 16 }}>
            <div className="line"><span>{p.name} × {qty}</span><span>{tnd(sub)}</span></div>
            <div className="line"><span>Livraison</span><span>{delivery === 0 ? "Gratuite" : tnd(delivery)}</span></div>
            <div className="line total"><span>Total</span><b>{tnd(sub + delivery)}</b></div>
          </div>
          {out && !unavailable ? (
            <button className="btn btn-primary w-full" onClick={() => setPreorder(true)} data-testid="product-preorder"><Clock size={15} /> Précommander</button>
          ) : (
            <button className="btn btn-primary w-full" disabled={out} data-testid="product-add-to-cart"
              onClick={() => { add(p, option, qty); toast.success("Ajouté au panier"); setOpen(true); }}>
              <ShoppingCart size={15} /> {unavailable ? "Indisponible" : "Ajouter au panier"}
            </button>
          )}
          <WishlistButton product={p} withLabel className="btn btn-ghost w-full mt-3" />
          <div className="grid gap-3 mt-6 meta">
            <div className="flex gap-2 items-center"><Truck size={14} className="y" /> Livraison 24–72h dans les 24 gouvernorats</div>
            <div className="flex gap-2 items-center"><Banknote size={14} className="y" /> Paiement en espèces à la livraison</div>
            <div className="flex gap-2 items-center"><ShieldCheck size={14} className="y" /> Produit neuf · retour sous 7 jours</div>
          </div>
          {p.details && (
            <Accordion key={p.id} type="single" collapsible className="pdp-fold" data-testid="product-details">
              <AccordionItem value="details">
                <AccordionTrigger className="pdp-fold-btn" data-testid="product-details-toggle"><span>Détail produit<i aria-hidden="true" /></span></AccordionTrigger>
                <AccordionContent className="pdp-fold-text" dir="auto" data-testid="product-details-text">{p.details}</AccordionContent>
              </AccordionItem>
            </Accordion>
          )}
        </div>
      </div>
      {preorder && out && !unavailable && <PreorderDialog product={p} option={option} onClose={closePreorder} />}
    </div>
  );
}
