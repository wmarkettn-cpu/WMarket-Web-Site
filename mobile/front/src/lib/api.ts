import { useAuth } from '@clerk/expo';
import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { API } from './config';

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export const messageOf = (e: unknown, fallback = 'Une erreur est survenue, réessaie.') => (e instanceof ApiError && e.message ? e.message : fallback);

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE';
const TIMEOUT = 35_000;

async function request<T>(method: Method, path: string, body?: unknown, token?: string | null): Promise<T> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), TIMEOUT);
  let res: Response, data: any = null;
  try {
    res = await fetch(API + path, {
      method, signal: stop.signal, body: body === undefined ? undefined : JSON.stringify(body),
      headers: { Accept: 'application/json', ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    });
    data = await res.json().catch(() => null);
  } catch {
    // The request may have reached the shop: never invite to send an order a second time without checking
    throw new ApiError(0, method === 'GET' ? 'Pas de connexion internet. Vérifie ton réseau et réessaie.'
      : 'La connexion a été coupée. Vérifie dans ton compte si ta demande est bien passée avant de recommencer.');
  } finally { clearTimeout(timer); }
  if (res.ok) return data as T;
  const d = data?.detail;
  throw new ApiError(res.status, Array.isArray(d) ? 'Certaines informations sont incorrectes ou manquantes.' : typeof d === 'string' ? d : 'WMARKET est momentanément indisponible.');
}

export const get = <T,>(path: string) => request<T>('GET', path);

/** Calls made in the client's name. */
export function useApi() {
  const { getToken } = useAuth();
  const latest = useRef(getToken);
  useEffect(() => { latest.current = getToken; });
  return useCallback(async <T,>(method: Method, path: string, body?: unknown): Promise<T> => {
    try {
      return await request<T>(method, path, body, await latest.current());
    } catch (e) {
      // The session had just ended: the request was refused before doing anything, so it can be sent again
      if (e instanceof ApiError && e.status === 401) return request<T>(method, path, body, await latest.current({ skipCache: true }));
      throw e;
    }
  }, []);
}

/** Loads what a screen shows, again each time it comes back to the front. `load` must be stable (useCallback). */
export function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const run = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++run.current;
    try {
      const d = await load();
      if (mine === run.current) { setData(d); setError(''); }
    } catch (e) {
      if (mine === run.current) setError(messageOf(e));
    }
  }, [load]);
  useFocusEffect(useCallback(() => { reload(); return () => { run.current++; }; }, [reload]));
  const refresh = useCallback(async () => { setRefreshing(true); await reload(); setRefreshing(false); }, [reload]);
  return { data, setData, error, reload, refreshing, refresh };
}
