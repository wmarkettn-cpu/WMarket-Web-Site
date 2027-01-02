import { API, DELIVERY_FEE, FREE_DELIVERY_FROM, SITE } from './config';
import type { Credits, Customer, Order } from './types';

const round3 = (n: number) => Math.round(n * 1000) / 1000;
const group = (n: string) => n.replace(/\B(?=(\d{3})+(?!\d))/g, '\u202f');

/** 1850 -> « 1 850 DT », 12.5 -> « 12,5 DT » */
export const tnd = (n?: number | null) => {
  const [whole, part] = String(round3(Math.abs(Number(n) || 0))).split('.');
  return `${Number(n) < 0 ? '−' : ''}${group(whole)}${part ? `,${part}` : ''} DT`;
};
export const pts = (n: number) => `${group(String(Math.round(n || 0)))} pt${Math.abs(n) > 1 ? 's' : ''}`;

const two = (n: number) => String(n).padStart(2, '0');
export const day = (iso?: string | null) => {
  if (!iso) return '';
  const d = new Date(iso.length === 10 ? `${iso}T12:00:00` : iso);
  return `${two(d.getDate())}/${two(d.getMonth() + 1)}/${d.getFullYear()}`;
};
export const dayTime = (iso?: string | null) => {
  if (!iso) return '';
  const d = new Date(iso);
  return `${day(iso)} à ${two(d.getHours())}:${two(d.getMinutes())}`;
};

/** Pictures are given by the site as paths (« /api/files/… ») and resized by our server (WIDTHS in back/main.py). */
export const img = (src?: string, width: 200 | 500 | 1100 = 500) => (src ? (src.startsWith('/') ? `${API}/img/${width}${src}` : src) : undefined);

export const addressLine = (c: Partial<Customer> & { gouvernorat?: string }) =>
  [c.address, [c.postal_code, c.locality].filter(Boolean).join(' '), c.delegation, c.city ?? c.gouvernorat].filter(Boolean).join(', ');

export const validPhone = (s: string) => /^\+?[0-9\s]{8,20}$/.test(s.trim()) && s.replace(/\D/g, '').length >= 8;

/** `fee`: that of the place where the order is collected; none = delivered at home. */
export const deliveryFor = (subtotal: number, fee = DELIVERY_FEE) => (subtotal === 0 || subtotal >= FREE_DELIVERY_FROM ? 0 : fee);

/** What is paid at delivery: the total, less the part paid later. */
export const cashDue = (o: Order) => round3(o.total - (o.credit?.amount || 0));

const words = (s?: string) => ` ${(String(s || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().match(/[a-z0-9\u0600-\u06ff]+/g) || []).join(' ')} `;
/** Can this client ask to pay later? Same rule as the site (frontend/src/lib/api.js), which has the last word. */
export const mayAskCredit = (access: Pick<Credits, 'open' | 'areas'>, c: Partial<Customer>, place?: string) =>
  access.open || (place === 'boutique' && access.areas.length > 0)
  || access.areas.some((a) => words(a).trim() && [c.locality, c.delegation, c.city].some((w) => words(w).includes(words(a))));

export const ORDER_FLOW = ['en_attente', 'confirmee', 'en_preparation', 'expediee', 'livree'];
export const ORDER_LABELS: Record<string, string> = {
  en_attente: 'En attente', confirmee: 'Confirmée', en_preparation: 'En préparation', expediee: 'Expédiée', livree: 'Livrée', annulee: 'Annulée',
};
export const PREORDER_LABELS: Record<string, string> = {
  en_attente: 'À traiter', en_cours: 'En cours', offre: 'Offre reçue', acceptee: 'Offre acceptée', refusee: 'Offre refusée',
  convertie: 'Commande créée', terminee: 'Terminée', annulee: 'Annulée',
};
export const CREDIT_LABELS: Record<string, string> = { demande: 'En attente', active: 'En cours', soldee: 'Soldé', refusee: 'Refusé', annulee: 'Annulé' };
export const CREDIT_ROW_LABELS: Record<string, string> = { payee: 'Payée', partielle: 'Payée en partie', retard: 'En retard', a_venir: 'À venir' };
export const GENDER_LABELS: Record<string, string> = { homme: 'Homme', femme: 'Femme', enfant: 'Enfant', unisexe: 'Unisexe' };

/** The app's own screen for a link of the site's notifications. */
export const screenOf = (link: string) => {
  const url = new URL(link, SITE);
  const product = url.pathname.match(/^\/produit\/([\w-]+)$/);
  if (product) return `/produit/${product[1]}`;
  const review = url.searchParams.get('avis');
  if (review && /^[\w-]+$/.test(review)) return `/commandes/${review}`;
  const tab = url.searchParams.get('tab') || '';
  return ({ commandes: '/commandes', precommandes: '/precommandes', credits: '/credits', fidelite: '/fidelite', adresses: '/adresses' } as Record<string, string>)[tab] || '/compte';
};
