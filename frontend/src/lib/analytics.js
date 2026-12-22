// Google Analytics 4 (gtag.js). Disabled unless REACT_APP_GA_MEASUREMENT_ID is set (e.g. G-XXXXXXXXXX).
// Page views are sent by hand on each route change (single-page app); the admin area is never tracked.
const ID = process.env.REACT_APP_GA_MEASUREMENT_ID;
const CURRENCY = "TND";
let ready = false;

const excluded = (path) => path.startsWith("/admin");

export function initAnalytics() {
  if (!ID || ready || typeof window === "undefined") return;
  ready = true;
  window.dataLayer = window.dataLayer || [];
  window.gtag = function gtag() { window.dataLayer.push(arguments); }; // eslint-disable-line prefer-rest-params
  window.gtag("js", new Date());
  window.gtag("config", ID, { send_page_view: false });
  const s = document.createElement("script");
  s.async = true;
  s.src = `https://www.googletagmanager.com/gtag/js?id=${ID}`;
  document.head.appendChild(s);
}

const send = (name, params) => {
  if (!ready || excluded(window.location.pathname)) return;
  window.gtag("event", name, params);
};

export const trackPageView = (path) => {
  if (excluded(path)) return;
  send("page_view", { page_path: path, page_location: window.location.href, page_title: document.title });
};

const toItem = (p, option = "", qty = 1) => ({
  item_id: p.id, item_name: p.name, item_brand: p.brand || undefined, item_category: p.category || undefined,
  item_variant: option || undefined, price: p.price, quantity: qty,
});

export const trackViewItem = (p) => send("view_item", { currency: CURRENCY, value: p.price, items: [toItem(p)] });

export const trackAddToCart = (p, option, qty) =>
  send("add_to_cart", { currency: CURRENCY, value: p.price * qty, items: [toItem(p, option, qty)] });

// Cart lines (CartContext items) → GA items
const cartItems = (items) => items.map((i) => toItem(i, i.option, i.qty));

export const trackBeginCheckout = (items, value) => send("begin_checkout", { currency: CURRENCY, value, items: cartItems(items) });

export const trackPurchase = (order, items) => send("purchase", {
  transaction_id: order.number || order.id, currency: CURRENCY, value: order.total,
  shipping: order.delivery_fee, items: cartItems(items),
});
