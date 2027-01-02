import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { API } from "@/lib/api";
import { syncCart, cartNotice } from "@/lib/cartStock";
import { trackAddToCart } from "@/lib/analytics";

const CartContext = createContext(null);
const KEY = "wmarket_cart";
const CHECK_EVERY = 60000; // while the page is on screen

export function CartProvider({ children }) {
  const [items, setItems] = useState(() => {
    try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
  });
  const [open, setOpen] = useState(false);

  useEffect(() => { localStorage.setItem(KEY, JSON.stringify(items)); }, [items]);

  const latest = useRef(items);
  latest.current = items;
  // An article may have been sold to somebody else since it was put in the cart: sold out, it leaves the cart
  const refresh = useCallback(async () => {
    const asked = [...new Set(latest.current.map((i) => i.id))].slice(0, 60);
    if (!asked.length) return;
    let live;
    try { ({ data: live } = await axios.get(`${API}/cart?${asked.map((id) => `id=${encodeURIComponent(id)}`).join("&")}`)); } catch { return; } // the server checks again when ordering
    if (!live || typeof live !== "object") return;
    const notice = cartNotice(syncCart(latest.current, asked, live));
    setItems((prev) => syncCart(prev, asked, live).items);
    if (notice) toast.warning(notice, { id: "cart-stock", duration: 8000 });
  }, []);

  const filled = items.length > 0;
  useEffect(() => {
    if (!filled) return undefined;
    const check = () => { if (document.visibilityState === "visible") refresh(); };
    check();
    const timer = setInterval(check, CHECK_EVERY);
    document.addEventListener("visibilitychange", check);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", check); };
  }, [filled, refresh]);
  useEffect(() => { if (open) refresh(); }, [open, refresh]);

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
    return { items, add, setQty, remove, clear, count, subtotal, open, setOpen, refresh };
  }, [items, open, refresh]);

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export const useCart = () => useContext(CartContext);
