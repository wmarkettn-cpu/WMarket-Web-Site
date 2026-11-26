import { useState } from "react";
import { Link } from "react-router-dom";
import { Plus, Images } from "lucide-react";
import { toast } from "sonner";
import { useCart } from "@/context/CartContext";
import { imgUrl, tnd } from "@/lib/api";

export const Stamp = ({ product }) => (
  <div className="stamp">{product.category === "chaussures" ? (product.condition === "occasion" ? <>Occasion<br />فريب</> : <>Jamais<br />porté</>) : product.old_price ? <>Promo<br />تخفيض</> : <>Neuf<br />جديد</>}</div>
);

export default function ProductCard({ product, index = 0 }) {
  const { add, setOpen } = useCart();
  const [option, setOption] = useState(product.options?.[0] || "");
  const out = product.stock <= 0;

  const onAdd = () => {
    add(product, option);
    toast.success("Ajouté au panier", { action: { label: "Voir", onClick: () => setOpen(true) } });
  };

  return (
    <div className="card" style={{ animationDelay: `${Math.min(index, 12) * 40}ms` }} data-testid={`product-card-${product.id}`}>
      <Link to={`/produit/${product.id}`} className="card-img" data-testid={`product-card-link-${product.id}`}>
        <img src={imgUrl(product.images?.[0])} alt={product.name} loading="lazy" />
        <Stamp product={product} />
        <div className="price-tag" data-testid={`product-card-price-${product.id}`}>
          {product.old_price && <s>{product.old_price}</s>}{tnd(product.price)}
        </div>
        {product.images?.length > 1 && <div className="photo-count"><Images size={11} /> {product.images.length}</div>}
        {out && <div className="out-tag">ÉPUISÉ</div>}
      </Link>
      <div className="card-body">
        <div className="brand">{product.brand}</div>
        <h4>{product.name}</h4>
        <div className="size-row">
          {product.options?.map((o) => (
            <button key={o} className={`size-pill ${o === option ? "active" : ""}`} onClick={() => setOption(o)} data-testid={`product-card-option-${product.id}-${o}`}>{o}</button>
          ))}
        </div>
        <button className="add-btn" onClick={onAdd} disabled={out} data-testid={`product-card-add-${product.id}`}>
          <Plus size={14} /> {out ? "Épuisé" : <>Ajouter<span className="hide-sm"> au panier</span></>}
        </button>
      </div>
    </div>
  );
}
