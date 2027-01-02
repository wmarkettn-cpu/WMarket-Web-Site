/** Public settings, written into the app when it is built (see .env). None of them is a secret. */
export const API = (process.env.EXPO_PUBLIC_API_URL || '').replace(/\/+$/, '');
export const SITE = (process.env.EXPO_PUBLIC_SITE_URL || 'https://www.wmarket.tn').replace(/\/+$/, '');
export const CLERK_KEY = process.env.EXPO_PUBLIC_CLERK_PUBLISHABLE_KEY || '';
export const EMAIL = 'wmarket.tn@gmail.com';

// Same amounts as the site (backend/server.py): the site works out the final total of every order
export const DELIVERY_FEE = 8;
export const FREE_DELIVERY_FROM = 500;

export const GOUVERNORATS = [
  'Tunis', 'Ariana', 'Ben Arous', 'Manouba', 'Nabeul', 'Zaghouan', 'Bizerte', 'Béja', 'Jendouba', 'Le Kef', 'Siliana', 'Sousse',
  'Monastir', 'Mahdia', 'Sfax', 'Kairouan', 'Kasserine', 'Sidi Bouzid', 'Gabès', 'Médenine', 'Tataouine', 'Gafsa', 'Tozeur', 'Kébili',
];
