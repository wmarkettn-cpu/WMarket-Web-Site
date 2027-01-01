// Carts of other sites (backend/preorders.py): where a link comes from, and what a cart costs here
import { Link2, ShoppingBag, ShoppingCart } from "lucide-react";

export const SITES = { shein: "SHEIN", amazon: "Amazon", autre: "Autre site" };
export const SITE_ICONS = { shein: ShoppingBag, amazon: ShoppingCart, autre: Link2 };
export const MAX_CART = 50;
const HOSTS = { shein: /(^|\.)shein\.(com|co\.uk|tw|se|in|com\.[a-z]{2})$/, amazon: /(^|\.)amazon\.(com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$|^amzn\.(to|eu|asia)$|^a\.co$/ };

export const isLink = (url) => /^https?:\/\/[^\s/]+\S*$/i.test(url.trim());
/** The link in what the client pasted: the apps share a whole message around it. */
export const linkIn = (text) => text.match(/https?:\/\/[^\s<>"]+/i)?.[0] || text.trim();
export const siteOf = (url) => {
  try { const host = new URL(url).hostname.toLowerCase(); return Object.keys(HOSTS).find((k) => HOSTS[k].test(host)) || "autre"; } catch { return "autre"; }
};
/** A SHEIN link to a whole cart, not to an article. */
export const isCartLink = (url) => siteOf(url) === "shein" && /onelink\.|cart\/share|cart_share|sharejump\/appjump/i.test(url);

/** The photo of an article of SHEIN, or "": the server refuses any other address (PHOTO_RX in backend/preorders.py). */
export const photoOf = (url) => { const u = String(url || "").trim().replace(/^\/\//, "https://"); return u.length <= 500 && /^https:\/\/([a-z0-9-]+\.)*(ltwebstatic|shein)\.com\/[^\s"'<>\\]+$/.test(u) ? u : ""; };

export const siteMoney = (n, currency) => `${Number(n).toLocaleString("fr-TN", { maximumFractionDigits: 2 })} ${currency}`;
const round = (n, k) => Math.round((n + Number.EPSILON) * k) / k;
/** What one piece is worth in dinars at the exchange rate (team only), and what the shop asks for it; null without a rate. */
export const inDinars = (price, currency, rules) => { const r = currency === "TND" ? 1 : rules?.exchange?.[currency]; return r && Number(price) > 0 ? round(price * r, 1000) : null; };
export const shopPrice = (price, currency, rules) => { const r = currency === "TND" ? 1 : rules?.rates?.[currency]; return r && Number(price) > 0 ? Math.max(0.1, round(price * r * (1 + rules.service_percent / 100), 10)) : null; };
/** Same rules as `estimate` in backend/preorders.py: no total while a price or a rate is missing. */
export const estimateOf = (items, currency, rules) => {
  const rate = currency === "TND" ? 1 : rules?.rates?.[currency];
  const priced = items.filter((i) => Number(i.price) > 0);
  if (!priced.length || !rules) return null;
  const missing = items.length - priced.length;
  const subtotal = rate && !missing ? round(priced.reduce((s, i) => s + shopPrice(i.price, currency, rules) * i.qty, 0), 1000) : null;
  return { totals: { [currency]: round(priced.reduce((s, i) => s + i.price * i.qty, 0), 100) }, missing, service_percent: rules.service_percent, rate: !!rate, subtotal, delivery_fee: rules.delivery_fee, total: subtotal === null ? null : round(subtotal + rules.delivery_fee, 1000) };
};

let next = 1;
export const cartItem = (values = {}) => ({ key: next++, name: "", option: "", qty: 1, price: "", url: "", image: "", ...values });
export const emptyCart = () => ({ url: "", currency: "EUR", items: [] });
/** The cart of a request already sent, to be corrected by the shop. */
export const cartOf = (p) => ({ url: p.cart_url || "", currency: p.items.find((i) => i.site_currency)?.site_currency || "EUR",
  items: p.items.map((i) => cartItem({ name: i.name, option: i.option, qty: i.qty, price: i.site_price ?? "", url: i.url, image: i.image || "" })) });
/** What the server expects. Without any article, the link alone: the shop opens the cart itself. */
export const cartBody = (site, cart) => ({
  site, cart_url: cart.url.trim(),
  items: cart.items.length ? cart.items.map((i) => ({ name: i.name.trim(), option: i.option.trim(), qty: Number(i.qty), url: i.url.trim(), image: photoOf(i.image),
    ...(Number(i.price) > 0 ? { site_price: Number(i.price), site_currency: cart.currency } : {}) })) : [{ name: `Panier ${SITES[site]} partagé`, qty: 1 }],
});
/** What is wrong with a cart before it is sent, or "". `shop`: entered by the team, a link is then not required. */
export const cartProblem = (site, cart, shop) => {
  const url = cart.url.trim();
  if (url && (!isLink(url) || (site !== "autre" && siteOf(url) !== site))) return `Ce lien n'est pas un lien ${SITES[site]}`;
  if (site === "shein" && !url && !shop && !(cart.items.length && cart.items.every((i) => isLink(i.url)))) return "Colle le lien de ton panier SHEIN";
  if (!url && !cart.items.length) return "Ajoute les articles du panier";
  const bad = cart.items.findIndex((i) => i.name.trim().length < 2 || (i.url.trim() && !isLink(i.url)));
  return bad >= 0 ? `Article ${bad + 1} : vérifie le nom et le lien` : "";
};
