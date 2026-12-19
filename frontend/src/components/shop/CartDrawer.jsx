import { useNavigate } from "react-router-dom";
import { ShoppingCart, X, Minus, Plus, Trash2, ArrowRight } from "lucide-react";
import { useCart } from "@/context/CartContext";
import { imgUrl, tnd, deliveryFor } from "@/lib/api";

export default function CartDrawer() {
  const { items, open, setOpen, setQty, remove, subtotal } = useCart();
  const navigate = useNavigate();
  if (!open) return null;
  const delivery = deliveryFor(subtotal);

  return (
    <>
      <div className="overlay" onClick={() => setOpen(false)} />
      <aside className="drawer" data-testid="cart-drawer">
        <div className="drawer-head">
          <h3><ShoppingCart size={19} /> Ton panier</h3>
          <button onClick={() => setOpen(false)} data-testid="cart-close-button" aria-label="Fermer"><X size={20} /></button>
        </div>
        <div className="drawer-body">
          {items.length === 0 ? (
            <div className="empty" data-testid="cart-empty"><ShoppingCart size={26} className="mx-auto mb-3" />Ton panier est vide</div>
          ) : items.map((i) => (
            <div className="cart-item" key={`${i.id}-${i.option}`} data-testid={`cart-item-${i.id}`}>
              <img src={imgUrl(i.image)} alt={i.name} />
              <div>
                <div className="brand">{i.brand}</div>
                <div className="display" style={{ fontSize: 15, textTransform: "none" }}>{i.name}</div>
                {i.option && <div className="meta">{i.option}</div>}
                <div className="qty mt-2">
                  <button onClick={() => setQty(i.id, i.option, i.qty - 1)} data-testid={`cart-item-minus-${i.id}`}><Minus size={12} /></button>
                  <span data-testid={`cart-item-qty-${i.id}`}>{i.qty}</span>
                  <button onClick={() => setQty(i.id, i.option, i.qty + 1)} data-testid={`cart-item-plus-${i.id}`}><Plus size={12} /></button>
                </div>
              </div>
              <div className="text-right">
                <div className="mono y" style={{ fontWeight: 700 }}>{tnd(i.price * i.qty)}</div>
                <button className="mt-3 text-[color:var(--texte-3)] hover:text-[color:var(--blanc)]" onClick={() => remove(i.id, i.option)} data-testid={`cart-item-remove-${i.id}`}><Trash2 size={15} /></button>
              </div>
            </div>
          ))}
        </div>
        <div className="drawer-foot">
          <div className="line"><span>Sous-total</span><span data-testid="cart-subtotal">{tnd(subtotal)}</span></div>
          <div className="line"><span>Livraison</span><span>{delivery === 0 && subtotal > 0 ? "Gratuite" : tnd(delivery)}</span></div>
          <div className="line total"><span>Total</span><b data-testid="cart-total">{tnd(subtotal + delivery)}</b></div>
          <button className="btn btn-primary w-full mt-4" disabled={!items.length} onClick={() => { setOpen(false); navigate("/commande"); }} data-testid="cart-checkout-button">
            <ArrowRight size={15} /> Commander
          </button>
        </div>
      </aside>
    </>
  );
}
