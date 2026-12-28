import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ShoppingCart, Trash2 } from "lucide-react";
import { useWishlist } from "@/context/WishlistContext";
import { useCart } from "@/context/CartContext";
import { imgUrl, tnd } from "@/lib/api";

export default function WishlistList() {
  const { entries, toggle } = useWishlist();
  const { add, setOpen } = useCart();

  if (!entries) return <div className="meta">Chargement…</div>;
  if (!entries.length) return (
    <div className="empty" data-testid="wishlist-empty">Aucun favori pour l'instant. Touche le ♡ d'un produit pour l'enregistrer. <Link to="/#catalogue" className="y">Voir le catalogue</Link></div>
  );

  return (
    <div className="grid gap-3" data-testid="wishlist-list">
      {entries.map((w) => {
        const p = w.product; // null when the product was deactivated or removed: never shown as available
        const sizes = p?.options || [];
        return (
          <div key={w.product_id} className={`panel wish-card flex gap-4 items-center flex-wrap ${w.available ? "" : "unavailable-item"}`} style={{ padding: 14 }} data-testid={`wishlist-item-${w.product_id}`}>
            {w.available ? (
              <Link to={`/produit/${w.product_id}`}><img src={imgUrl(w.image)} alt="" className="w-16 h-16 object-cover rounded-sm bg-white" /></Link>
            ) : (
              <img src={imgUrl(w.image)} alt="" className="w-16 h-16 object-cover rounded-sm bg-white" />
            )}
            <div className="flex-1 min-w-[160px]">
              {p?.brand && <div className="brand">{p.brand}</div>}
              {w.available ? <Link to={`/produit/${w.product_id}`} className="hover:text-[var(--jaune)]">{w.name}</Link> : <span>{w.name}</span>}
              <div className="meta mt-1" data-testid={`wishlist-item-state-${w.product_id}`}>
                {!w.available ? "Plus disponible" : !w.in_stock ? "Épuisé" : <>{p.old_price && <s className="mr-2">{tnd(p.old_price)}</s>}<b className="y">{tnd(p.price)}</b></>}
              </div>
            </div>
            <div className="flex gap-2">
              {w.in_stock && (sizes.length > 1 ? (
                <Link to={`/produit/${w.product_id}`} className="btn btn-primary btn-sm">Choisir</Link>
              ) : (
                <button className="btn btn-primary btn-sm" onClick={() => { add(p, sizes[0] || ""); toast.success("Ajouté au panier"); setOpen(true); }}
                  data-testid={`wishlist-add-cart-${w.product_id}`}><ShoppingCart size={13} /> Panier</button>
              ))}
              {w.available && !w.in_stock && <Link to={`/produit/${w.product_id}?precommande=1`} className="btn btn-primary btn-sm" data-testid={`wishlist-preorder-${w.product_id}`}>Précommander</Link>}
              <button className="btn btn-ghost btn-sm" onClick={() => toggle({ id: w.product_id })} data-testid={`wishlist-remove-${w.product_id}`}><Trash2 size={13} /> Retirer</button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
