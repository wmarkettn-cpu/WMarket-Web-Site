import { useAuth } from '@clerk/expo';
import { router } from 'expo-router';
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { useToast } from '@/ui/Toast';
import { messageOf, useApi } from './api';
import type { Wish } from './types';

type Value = { entries: Wish[] | null; error: string; has: (ids: string[]) => boolean; toggle: (ids: string[]) => void; reload: () => Promise<void> };
const Context = createContext<Value>(null as unknown as Value);

/** Favourites are kept by the site under the client's account: the same ones on the site and in the app. */
export function WishlistProvider({ children }: { children: ReactNode }) {
  const { isSignedIn } = useAuth();
  const api = useApi();
  const toast = useToast();
  const [entries, setEntries] = useState<Wish[] | null>(null);
  const [liked, setLiked] = useState<Set<string>>(new Set());
  const [error, setError] = useState('');

  const reload = useCallback(async () => {
    if (!isSignedIn) { setEntries(null); setLiked(new Set()); return; }
    try {
      const list = await api<Wish[]>('GET', '/wishlist');
      setEntries(list); setLiked(new Set(list.map((w) => w.product_id))); setError('');
    } catch (e) { setError(messageOf(e)); }
  }, [isSignedIn, api]);
  useEffect(() => { reload(); }, [reload]);

  /** `ids`: every size of the model; the first one is the one kept. */
  const toggle = async (ids: string[]) => {
    if (!isSignedIn) { toast('Connecte-toi pour garder tes favoris'); router.push('/connexion'); return; }
    const old = ids.filter((id) => liked.has(id));
    const next = new Set(liked);
    if (old.length) old.forEach((id) => next.delete(id)); else next.add(ids[0]);
    setLiked(next);
    try {
      if (old.length) await Promise.all(old.map((id) => api('DELETE', `/wishlist/${id}`)));
      else await api('POST', `/wishlist/${ids[0]}`);
    } catch (e) { toast(messageOf(e), true); }
    reload();
  };
  return <Context.Provider value={{ entries, error, has: (ids) => ids.some((id) => liked.has(id)), toggle, reload }}>{children}</Context.Provider>;
}
export const useWishlist = () => useContext(Context);
