import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "@clerk/react";
import { toast } from "sonner";
import { useAuthedApi, apiError } from "@/lib/api";

// The wishlist is stored by the API under the signed-in Clerk user, so it follows the client on every device.
const WishlistContext = createContext(null);

export function WishlistProvider({ children }) {
  const { isSignedIn } = useAuth();
  const api = useAuthedApi();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const [entries, setEntries] = useState(null); // null = not loaded
  const [ids, setIds] = useState(() => new Set());

  const reload = useCallback(async () => {
    if (!isSignedIn) { setEntries(null); setIds(new Set()); return; }
    try {
      const list = await api("get", "/wishlist");
      setEntries(list);
      setIds(new Set(list.map((w) => w.product_id)));
    } catch { setEntries([]); }
  }, [isSignedIn, api]);

  useEffect(() => { reload(); }, [reload]);

  const toggle = useCallback(async (product) => {
    if (!isSignedIn) {
      toast("Connecte-toi pour enregistrer tes favoris");
      navigate(`/sign-in?redirect_url=${encodeURIComponent(pathname + search)}`);
      return;
    }
    const had = ids.has(product.id);
    const flip = (on) => setIds((prev) => { const n = new Set(prev); on ? n.add(product.id) : n.delete(product.id); return n; });
    flip(!had); // optimistic
    try {
      await api(had ? "delete" : "post", `/wishlist/${product.id}`);
      if (had) setEntries((prev) => prev?.filter((w) => w.product_id !== product.id) ?? prev);
      else { toast.success("Ajouté aux favoris"); reload(); }
    } catch (err) {
      flip(had);
      toast.error(apiError(err, "Favoris indisponibles, réessaie"));
    }
  }, [isSignedIn, ids, api, navigate, pathname, search, reload]);

  const value = useMemo(() => ({ entries, ids, has: (id) => ids.has(id), toggle, reload, count: ids.size }),
    [entries, ids, toggle, reload]);
  return <WishlistContext.Provider value={value}>{children}</WishlistContext.Provider>;
}

export const useWishlist = () => useContext(WishlistContext);
