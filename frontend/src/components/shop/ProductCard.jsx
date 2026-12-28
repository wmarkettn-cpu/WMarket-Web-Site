import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Plus, Images, Clock } from "lucide-react";
import { toast } from "sonner";
import { useCart } from "@/context/CartContext";
import { imgUrl, tnd } from "@/lib/api";
import { sizesOf } from "@/lib/variants";
import WishlistButton from "@/components/shop/WishlistButton";

export const Stamp = ({ product }) => (
  <div className="stamp">{product.category === "chaussures" ? (product.condition === "occasion" ? <>Occasion<br />فريب</> : <>Jamais<br />porté</>) : product.old_price ? <>Promo<br />تخفيض</> : <>Neuf<br />جديد</>}</div>
);

// `variants`: the same model in other sizes (see lib/variants). `size`: the size to select first.
export default function ProductCard({ product: base, variants, size: wanted = "", index = 0 }) {
  const { add, setOpen } = useCart();
  const all = useMemo(() => (variants?.length ? variants : [base]), [variants, base]);
  const sizes = useMemo(() => sizesOf(all), [all]);
  const pick = () => (sizes.find((s) => s.size === wanted && s.available) || sizes.find((s) => s.available) || sizes[0])?.size || "";
  const [option, setOption] = useState(pick);
  useEffect(() => { setOption(pick()); }, [sizes, wanted]); // eslint-disable-line react-hooks/exhaustive-deps

  const chosen = sizes.find((s) => s.size === option);
  const product = chosen?.product || all.find((p) => p.stock > 0) || all[0];
  const out = chosen ? !chosen.available : product.stock <= 0;
  const soldOut = all.every((p) => p.stock <= 0);

  const onAdd = () => {
    add(product, option);
    toast.success("Ajouté au panier", { action: { label: "Voir", onClick: () => setOpen(true) } });
  };

  return (
    <div className="card" style={{ animationDelay: `${Math.min(index, 12) * 40}ms` }} data-testid={`product-card-${base.id}`}>
      <Link to={`/produit/${product.id}${option ? `?taille=${encodeURIComponent(option)}` : ""}`} className="card-img" data-testid={`product-card-link-${base.id}`}>
        <img src={imgUrl(product.images?.[0])} alt={product.name} loading="lazy" />
        <Stamp product={product} />
        <div className="price-tag" data-testid={`product-card-price-${base.id}`}>
          {product.old_price && <s>{product.old_price}</s>}{tnd(product.price)}
        </div>
        {product.images?.length > 1 && <div className="photo-count"><Images size={11} /> {product.images.length}</div>}
        {soldOut && <div className="out-tag">ÉPUISÉ</div>}
      </Link>
      <WishlistButton product={base} className="on-card" />
      <div className="card-body">
        <div className="brand">{product.brand}</div>
        <h4>{product.name}</h4>
        <div className="size-row">
          {sizes.map(({ size: o, available }) => (
            <button key={o} className={`size-pill ${o === option ? "active" : ""} ${available ? "" : "sold-out"}`}
              onClick={() => setOption(o)} title={available ? undefined : "Taille épuisée : à précommander"}
              aria-label={available ? o : `${o} (épuisée)`} data-testid={`product-card-option-${base.id}-${o}`}>{o}</button>
          ))}
        </div>
        {out ? (
          <Link className="add-btn" to={`/produit/${product.id}?${option ? `taille=${encodeURIComponent(option)}&` : ""}precommande=1`} data-testid={`product-card-preorder-${base.id}`}>
            <Clock size={14} /> Précommander
          </Link>
        ) : (
          <button className="add-btn" onClick={onAdd} data-testid={`product-card-add-${base.id}`}>
            <Plus size={14} /> Ajouter<span className="hide-sm"> au panier</span>
          </button>
        )}
      </div>
    </div>
  );
}
