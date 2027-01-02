import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { get } from './api';
import type { Product } from './types';

export type CartItem = { id: string; name: string; brand: string; price: number; image: string; option: string; qty: number; stock: number };
type Live = Record<string, { price: number; stock: number }>;
type Cart = {
  ready: boolean; items: CartItem[]; count: number; subtotal: number; blocked: boolean;
  add: (p: Product, option: string) => boolean; setQty: (i: CartItem, qty: number) => void; remove: (i: CartItem) => void; clear: () => void;
  refresh: () => Promise<void>;
};

const KEY = 'wm-cart';
const Context = createContext<Cart>(null as unknown as Cart);
const same = (a: CartItem, id: string, option: string) => a.id === id && a.option === option;

export function CartProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<CartItem[]>([]);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    AsyncStorage.getItem(KEY).then((s) => { if (s) setItems(JSON.parse(s)); }).catch(() => {}).finally(() => setReady(true));
  }, []);
  useEffect(() => { if (ready) AsyncStorage.setItem(KEY, JSON.stringify(items)).catch(() => {}); }, [items, ready]);

  const add = (p: Product, option: string) => {
    const found = items.find((i) => same(i, p.id, option));
    if ((found?.qty || 0) >= p.stock) return false;
    const line = { id: p.id, name: p.name, brand: p.brand, price: p.price, image: p.images?.[0] || '', option, stock: p.stock };
    setItems(found ? items.map((i) => (i === found ? { ...line, qty: i.qty + 1 } : i)) : [...items, { ...line, qty: 1 }]);
    return true;
  };
  const setQty = (item: CartItem, qty: number) =>
    setItems((all) => all.map((i) => (same(i, item.id, item.option) ? { ...i, qty: Math.max(1, Math.min(qty, i.stock)) } : i)));
  const remove = (item: CartItem) => setItems((all) => all.filter((i) => !same(i, item.id, item.option)));
  const clear = useCallback(() => setItems([]), []);

  const ids = [...new Set(items.map((i) => i.id))].join(',');
  // Prices and stock as they are now: the cart may have been filled days ago
  const refresh = useCallback(async () => {
    if (!ids) return;
    const live = await get<Live>(`/cart?${ids.split(',').map((id) => `id=${encodeURIComponent(id)}`).join('&')}`);
    setItems((all) => all.map((i) => (live[i.id]
      ? { ...i, price: live[i.id].price, stock: live[i.id].stock, qty: Math.max(1, Math.min(i.qty, live[i.id].stock || i.qty)) } : ids.split(',').includes(i.id) ? { ...i, stock: 0 } : i)));
  }, [ids]);

  const value = {
    ready, items, add, setQty, remove, clear, refresh,
    count: items.reduce((n, i) => n + i.qty, 0),
    subtotal: Math.round(items.reduce((n, i) => n + i.qty * i.price, 0) * 1000) / 1000,
    blocked: items.some((i) => i.stock < i.qty),
  };
  return <Context.Provider value={useMemo(() => value, [items, ready, refresh])}>{children}</Context.Provider>; // eslint-disable-line react-hooks/exhaustive-deps
}
export const useCart = () => useContext(Context);
