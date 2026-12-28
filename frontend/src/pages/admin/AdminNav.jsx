import { useState } from "react";
import { BarChart3, ChevronDown, ClipboardList, CreditCard, Gift, LayoutDashboard, Link2, MessageCircle, Package, PanelLeftClose, PanelLeftOpen, Settings, Star, TicketPercent, Truck, Users } from "lucide-react";

const ICONS = { dashboard: LayoutDashboard, products: Package, orders: ClipboardList, preorders: Link2, messages: MessageCircle, shipping: Truck, credits: CreditCard,
  finance: BarChart3, promos: TicketPercent, loyalty: Gift, reviews: Star, users: Users, settings: Settings };
const KEY = "wm-admin-nav-collapsed"; // the choice is kept on this device

const readCollapsed = () => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } };

// Back-office menu: a column on the left that can be reduced to its icons; on a phone, a button that unfolds the list.
// counts: { tab key: { n, testId } }, the items waiting in a tab
export default function AdminNav({ tabs, active, onSelect, counts = {} }) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [open, setOpen] = useState(false); // phone only
  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    try { localStorage.setItem(KEY, next ? "1" : "0"); } catch { /* storage blocked: the choice lasts until the page is left */ }
  };
  const select = (k) => { setOpen(false); onSelect(k); };
  const Current = ICONS[active];
  const waiting = tabs.reduce((sum, [k]) => sum + (k === active ? 0 : counts[k]?.n || 0), 0);
  const toggleLabel = collapsed ? "Agrandir le menu" : "Réduire le menu";
  return (
    <aside className={`admin-nav ${collapsed ? "collapsed" : ""} ${open ? "open" : ""}`} data-testid="admin-nav">
      <button type="button" className="admin-nav-current" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls="admin-nav-list" data-testid="admin-nav-mobile-toggle">
        <Current size={18} aria-hidden="true" />
        <span className="admin-nav-label">{tabs.find(([k]) => k === active)?.[1]}</span>
        {!open && waiting > 0 && <span className="admin-nav-count">{waiting}</span>}
        <ChevronDown size={18} className="chevron" aria-hidden="true" />
      </button>
      <button type="button" className="admin-nav-item admin-nav-toggle" onClick={toggle} aria-expanded={!collapsed} aria-controls="admin-nav-list" aria-label={toggleLabel} title={toggleLabel} data-testid="admin-nav-toggle">
        {collapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}
        <span className="admin-nav-label">Réduire</span>
      </button>
      <nav id="admin-nav-list" className="admin-nav-list" aria-label="Administration">
        {tabs.map(([k, label]) => {
          const Icon = ICONS[k];
          const count = counts[k];
          return (
            <button key={k} type="button" className={`admin-nav-item ${active === k ? "active" : ""}`} onClick={() => select(k)}
              aria-current={active === k ? "page" : undefined} title={collapsed ? label : undefined} data-testid={`admin-tab-${k}`}>
              <Icon size={18} aria-hidden="true" />
              <span className="admin-nav-label">{label}</span>
              {count?.n > 0 && <span className="admin-nav-count" data-testid={count.testId}>{count.n}</span>}
            </button>
          );
        })}
      </nav>
    </aside>
  );
}
