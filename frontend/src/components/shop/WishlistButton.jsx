import { Heart } from "lucide-react";
import { useWishlist } from "@/context/WishlistContext";

export default function WishlistButton({ product, className = "", withLabel = false }) {
  const { has, toggle } = useWishlist();
  const on = has(product.id);
  const label = on ? "Retirer des favoris" : "Ajouter aux favoris";
  return (
    <button type="button" className={`wish-btn ${on ? "on" : ""} ${className}`} aria-pressed={on} aria-label={label} title={label}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggle(product); }} data-testid={`wishlist-toggle-${product.id}`}>
      <Heart size={withLabel ? 15 : 16} fill={on ? "currentColor" : "none"} />
      {withLabel && <span>{on ? "Dans mes favoris" : "Ajouter aux favoris"}</span>}
    </button>
  );
}
