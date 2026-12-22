import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { trackAddToCart } from "@/lib/analytics";

const CartContext = createContext(null);
const KEY = "wmarket_cart";

export function CartProvider({ children }) {
  const [items, setItems] = useState(() => {
    try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
  });
  const [open, setOpen] = useState(false);

  useEffect(() => { localStorage.setItem(KEY, JSON.stringify(items)); }, [items]);

  const value = useMemo(() => {
    const keyOf = (id, option) => `${id}::${option || ""}`;
    const add = (product, option = "", qty = 1) => {
      trackAddToCart(product, option, qty);
      setItems((prev) => {
        const k = keyOf(product.id, option);
        const found = prev.find((i) => keyOf(i.id, i.option) === k);
        if (found) return prev.map((i) => (keyOf(i.id, i.option) === k ? { ...i, qty: Math.min(i.qty + qty, product.stock) } : i));
        return [...prev, { id: product.id, name: product.name, brand: product.brand, price: product.price, image: product.images?.[0], option, qty, stock: product.stock }];
      });
    };
    const setQty = (id, option, qty) =>
      setItems((prev) => prev.map((i) => (keyOf(i.id, i.option) === keyOf(id, option) ? { ...i, qty: Math.max(1, Math.min(qty, i.stock || 50)) } : i)));
    const remove = (id, option) => setItems((prev) => prev.filter((i) => keyOf(i.id, i.option) !== keyOf(id, option)));
    const clear = () => setItems([]);
    const count = items.reduce((s, i) => s + i.qty, 0);
    const subtotal = items.reduce((s, i) => s + i.qty * i.price, 0);
    return { items, add, setQty, remove, clear, count, subtotal, open, setOpen };
  }, [items, open]);

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export const useCart = () => useContext(CartContext);
