import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import axios from "axios";
import { toast } from "sonner";
import { Plus, Minus, ShoppingCart, Truck, Banknote, ShieldCheck, ChevronLeft } from "lucide-react";
import { API, imgUrl, tnd, deliveryFor, GENDER_LABELS } from "@/lib/api";
import { useCart } from "@/context/CartContext";
import { Stamp } from "@/components/shop/ProductCard";

export default function ProductPage() {
  const { id } = useParams();
  const [p, setP] = useState(null);
  const [error, setError] = useState(false);
  const [img, setImg] = useState(0);
  const [option, setOption] = useState("");
  const [qty, setQty] = useState(1);
  const { add, setOpen } = useCart();

  useEffect(() => {
    setP(null); setImg(0); setQty(1);
    axios.get(`${API}/products/${id}`).then((r) => { setP(r.data); setOption(r.data.options?.[0] || ""); }).catch(() => setError(true));
    window.scrollTo(0, 0);
  }, [id]);

  if (error) return <div className="wrap empty" data-testid="product-not-found">Produit introuvable. <Link to="/" className="y">Retour</Link></div>;
  if (!p) return <div className="wrap empty">Chargement…</div>;
  const out = p.stock <= 0;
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
          <div className="mb-6">
            <span className="big-price" data-testid="product-price">{tnd(p.price)}</span>
            {p.old_price && <span className="old">{tnd(p.old_price)}</span>}
          </div>
          <p className="text-[#c9c9c7] leading-relaxed mb-6 whitespace-pre-line" data-testid="product-description">{p.description}</p>
          {p.options?.length > 0 && (
            <>
              <div className="filter-label">Option</div>
              <div className="size-row mb-5">
                {p.options.map((o) => (
                  <button key={o} className={`size-pill ${o === option ? "active" : ""}`} onClick={() => setOption(o)} data-testid={`product-option-${o}`}>{o}</button>
                ))}
              </div>
            </>
          )}
          <div className="flex items-center gap-4 mb-6">
            <div className="qty">
              <button onClick={() => setQty(Math.max(1, qty - 1))} data-testid="product-qty-minus"><Minus size={13} /></button>
              <span data-testid="product-qty">{qty}</span>
              <button onClick={() => setQty(Math.min(p.stock, qty + 1))} data-testid="product-qty-plus"><Plus size={13} /></button>
            </div>
            <span className="meta" data-testid="product-stock">{out ? "Épuisé" : `${p.stock} en stock`}</span>
          </div>
          <div className="panel mb-5" style={{ padding: 16 }}>
            <div className="line"><span>{p.name} × {qty}</span><span>{tnd(sub)}</span></div>
            <div className="line"><span>Livraison</span><span>{delivery === 0 ? "Gratuite" : tnd(delivery)}</span></div>
            <div className="line total"><span>Total</span><b>{tnd(sub + delivery)}</b></div>
          </div>
          <button className="btn btn-primary w-full" disabled={out} data-testid="product-add-to-cart"
            onClick={() => { add(p, option, qty); toast.success("Ajouté au panier"); setOpen(true); }}>
            <ShoppingCart size={15} /> {out ? "Épuisé" : "Ajouter au panier"}
          </button>
          <div className="grid gap-3 mt-6 meta">
            <div className="flex gap-2 items-center"><Truck size={14} className="y" /> Livraison 24–72h dans les 24 gouvernorats</div>
            <div className="flex gap-2 items-center"><Banknote size={14} className="y" /> Paiement en espèces à la livraison</div>
            <div className="flex gap-2 items-center"><ShieldCheck size={14} className="y" /> Produit neuf · retour sous 7 jours</div>
          </div>
        </div>
      </div>
    </div>
  );
}
