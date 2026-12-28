import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Bell, Star, Sparkles, CheckCheck, CreditCard, Tag } from "lucide-react";
import { useAuthedApi, fmtDateTime } from "@/lib/api";

const POLL_MS = 60_000;
const TOASTED_KEY = "wm-notif-toasted";
// Other components (e.g. the review form) ask the bell to reload with this event
export const refreshNotifications = () => window.dispatchEvent(new Event("wm-notifications"));

const toasted = () => { try { return new Set(JSON.parse(sessionStorage.getItem(TOASTED_KEY) || "[]")); } catch { return new Set(); } };

// Client notifications: « rate your order » once an order is delivered (one per order), and the new products
// the shop announces from the product form, and the offers answering their quote requests
export default function NotificationBell() {
  const api = useAuthedApi();
  const navigate = useNavigate();
  const [data, setData] = useState({ items: [], unread: 0 });
  const [open, setOpen] = useState(false);
  const box = useRef(null);

  const go = useCallback(async (n) => {
    setOpen(false);
    if (!n.read_at) api("post", `/v1/notifications/${n.id}/read`).then(setData).catch(() => {});
    navigate(n.link);
  }, [api, navigate]);

  const load = useCallback(() => {
    api("get", "/v1/notifications").then((d) => {
      setData(d);
      // An unanswered review request pops up once per visit (browser session), until the review is posted
      const seen = toasted();
      d.items.filter((n) => n.type === "review_request" && n.open && !seen.has(n.id)).slice(0, 1).forEach((n) => {
        seen.add(n.id);
        toast(n.title, { description: "Note ta commande en 1 minute ★", duration: 10000, action: { label: "Noter", onClick: () => go(n) } });
      });
      sessionStorage.setItem(TOASTED_KEY, JSON.stringify([...seen]));
    }).catch(() => {});
  }, [api, go]);

  useEffect(() => {
    load();
    const t = setInterval(() => { if (document.visibilityState === "visible") load(); }, POLL_MS);
    window.addEventListener("wm-notifications", load);
    window.addEventListener("focus", load);
    return () => { clearInterval(t); window.removeEventListener("wm-notifications", load); window.removeEventListener("focus", load); };
  }, [load]);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const readAll = () => api("post", "/v1/notifications/read").then(setData).catch(() => {});

  return (
    <div className="notif-wrap" ref={box}>
      <button className="icon-btn" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="true"
        title="Notifications" aria-label={`Notifications${data.unread ? ` (${data.unread} non lues)` : ""}`} data-testid="header-notifications-button">
        <Bell size={17} />
        {data.unread > 0 && <span className="badge-count" data-testid="header-notifications-count">{data.unread}</span>}
      </button>
      {open && (
        <div className="notif-panel" role="menu" data-testid="header-notifications-panel">
          <div className="notif-head">
            <span>Notifications</span>
            {data.items.some((n) => !n.read_at && n.type !== "review_request") && (
              <button className="meta notif-readall" onClick={readAll}><CheckCheck size={13} /> Tout marquer comme lu</button>
            )}
          </div>
          {data.items.length === 0 && <div className="meta notif-empty">Aucune notification pour l'instant.</div>}
          {data.items.map((n) => (
            <button key={n.id} role="menuitem" className={`notif-item ${n.open ? "unread" : ""}`} onClick={() => go(n)} data-testid={`notification-${n.order_number || n.product_id}`}>
              {n.type === "new_product" ? <Sparkles size={16} className="notif-ico" /> : n.type === "offer" ? <Tag size={16} className="notif-ico" /> : n.type === "credit" ? <CreditCard size={16} className="notif-ico" /> : <Star size={16} className="notif-ico" />}
              <span className="min-w-0">
                <b>{n.title}</b>
                <span className="notif-msg">{n.done_at ? "Merci, ton avis a bien été envoyé." : n.message}</span>
                <span className="meta">{fmtDateTime(n.created_at)}</span>
              </span>
              {n.open && n.type === "review_request" && <span className="notif-cta">Noter</span>}
              {n.open && n.type !== "review_request" && <span className="notif-cta">Voir</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
