import { trackLinkClick } from "@/lib/analytics";

const API = `${process.env.REACT_APP_BACKEND_URL || ""}/api/links`;
const REFERRERS = { instagram: "instagram", facebook: "facebook", tiktok: "tiktok", whatsapp: "whatsapp", google: "google", wmarket: "direct" };

/** Where the visit comes from: the QR code (/links?qr), a campaign (?utm_source=flyer), the site that led here, or nothing known. */
export function sourceOf(search, referrer = "") {
  const q = new URLSearchParams(search);
  if (q.has("qr")) return "qr";
  const campaign = q.get("utm_source") || q.get("src");
  if (campaign) return campaign.slice(0, 100);
  let host = "";
  try { host = new URL(referrer).hostname; } catch { return "direct"; }
  const known = Object.keys(REFERRERS).find((k) => host.split(".").includes(k));
  return known ? REFERRERS[known] : "autre-site";
}

/** An address the page may open: never javascript: or data:, whatever the API answers. */
export const isSafeUrl = (url) => /^(https:\/\/|tel:|mailto:)/i.test(url || "");

const source = () => sourceOf(window.location.search, document.referrer);

// Statistics never get in the way of the visitor: every failure is ignored. sendBeacon goes on once the page is left.
function send(event) {
  try {
    const body = new Blob([JSON.stringify({ source: source(), touch: navigator.maxTouchPoints > 1, ...event })], { type: "application/json" });
    if (!navigator.sendBeacon?.(`${API}/event`, body)) {
      fetch(`${API}/event`, { method: "POST", body, keepalive: true }).catch(() => {});
    }
  } catch { /* not counted */ }
}

let opened = false;
export const countView = () => { if (!opened) { opened = true; send({ type: "view" }); } };
export const countClick = (link) => {
  send({ type: "click", link: link.id });
  trackLinkClick(link, source());
};

export async function fetchLinks(signal) {
  const res = await fetch(API, { signal });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const { items } = await res.json();
  if (!Array.isArray(items)) throw new Error("Unexpected answer");
  return items.filter((i) => isSafeUrl(i.url));
}
