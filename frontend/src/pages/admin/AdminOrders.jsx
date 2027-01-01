import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Search, RefreshCw, Download, Printer, Mail, MessageCircle, Phone, Bell, BellOff, Check, Plus } from "lucide-react";
import { useAuthedApi, tnd, imgUrl, STATUS_LABELS, apiError, fdTone, can } from "@/lib/api";
import OrderDetail from "@/pages/admin/OrderDetail";
import RiskBadge from "@/pages/admin/RiskBadge";
import NewOrder from "@/pages/admin/NewOrder";
import { NEXT_STEP, nextLabel, itemRef, waLink, timeAgo, exportCsv, printSlips, notifFailures, notifSentVia } from "@/pages/admin/orderUtils";

const REFRESH_MS = 60000;
const errMsg = (e) => e?.response?.data?.detail || "Action impossible";

export function useOrderActions(api, onUpdated) {
  return useCallback(async (o, status, notifyClient = true) => {
    const holdsStock = o.stock_taken ?? o.status !== "annulee";
    if (status === "annulee" && !window.confirm(`Annuler la commande ${o.number} ?${holdsStock ? " Le stock sera remis en vente." : ""}`)) return null;
    try {
      const updated = await api("patch", `/admin/orders/${o.id}/status`, { status, notify: notifyClient });
      const fresh = (updated.notifications || []).slice((o.notifications || []).length);
      notifFailures(fresh).forEach((m) => toast.error(m));
      const via = notifSentVia(fresh);
      toast.success(`Commande ${o.number} : ${STATUS_LABELS[status]}${via ? ` · client prévenu par ${via}` : ""}`);
      onUpdated(updated);
      return updated;
    } catch (e) {
      toast.error(errMsg(e));
      return null;
    }
  }, [api, onUpdated]);
}

const Thumbs = ({ items }) => (
  <div className="order-thumbs">
    {items.slice(0, 4).map((i, k) => (
      <div key={k} className="order-thumb" title={`${i.name}${i.option ? ` · ${i.option}` : ""} × ${i.qty} — réf. ${itemRef(i)}`}>
        <img src={imgUrl(i.image)} alt={i.name} loading="lazy" />
        {i.qty > 1 && <span>×{i.qty}</span>}
      </div>
    ))}
    {items.length > 4 && <div className="order-thumb more">+{items.length - 4}</div>}
  </div>
);

export default function AdminOrders({ compact = false, me, onChat, onCredit }) {
  const api = useAuthedApi();
  const [orders, setOrders] = useState(null);
  const [summary, setSummary] = useState(null);
  const [filter, setFilter] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("new");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [notifyClient, setNotifyClient] = useState(true);
  const [selected, setSelected] = useState(new Set());
  const [openId, setOpenId] = useState(null);
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(false);
  const known = useRef(null);

  useEffect(() => { const t = setTimeout(() => setQuery(q), 300); return () => clearTimeout(t); }, [q]);

  const chosen = useMemo(() => ({ q: query || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined }), [query, dateFrom, dateTo]);
  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const [list, sum] = await Promise.all([
        api("get", "/admin/orders", null, { params: { ...chosen, status: filter || undefined, sort } }),
        // Optional: the list must still show if the summary endpoint fails (e.g. older backend)
        api("get", "/admin/orders/summary", null, { params: chosen }).catch(() => null),
      ]);
      setOrders(list);
      setSummary(sum);
      if (!sum) return;
      // Alert on orders that arrived since the last refresh
      if (known.current !== null && sum.counts.en_attente > known.current) {
        const n = sum.counts.en_attente - known.current;
        toast.info(`${n} nouvelle${n > 1 ? "s" : ""} commande${n > 1 ? "s" : ""} en attente`);
      }
      known.current = sum.counts.en_attente;
    } catch (e) {
      if (!silent) toast.error(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [api, filter, sort, chosen]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const t = setInterval(() => { if (document.visibilityState === "visible") load(true); }, REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);
  useEffect(() => { setSelected(new Set()); }, [filter, query, sort, dateFrom, dateTo]);

  const onUpdated = useCallback((u) => {
    // The order stays visible (even if it no longer matches the filter) until the next refresh
    setOrders((list) => (list || []).map((o) => (o.id === u.id ? { risk: o.risk, credit_request: u.credit || u.status === "annulee" ? undefined : o.credit_request, ...u } : o)));
    api("get", "/admin/orders/summary", null, { params: chosen }).then((s) => { known.current = s.counts.en_attente; setSummary(s); }).catch(() => {});
  }, [api, chosen]);
  const changeStatus = useOrderActions(api, onUpdated);

  const shown = useMemo(() => (compact ? (orders || []).slice(0, 5) : orders || []), [orders, compact]);
  const open = shown.find((o) => o.id === openId) || (orders || []).find((o) => o.id === openId);
  const selectedOrders = shown.filter((o) => selected.has(o.id));
  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const allSelected = shown.length > 0 && selectedOrders.length === shown.length;

  const bulk = async (status) => {
    const targets = selectedOrders.filter((o) => o.status !== status);
    if (!targets.length) return;
    if (!window.confirm(`Passer ${targets.length} commande(s) en « ${STATUS_LABELS[status]} » ?${status === "annulee" ? " Le stock des commandes confirmées sera remis en vente." : ""}`)) return;
    let ok = 0;
    for (const o of targets) {
      try { onUpdated(await api("patch", `/admin/orders/${o.id}/status`, { status, notify: notifyClient })); ok++; }
      catch (e) { toast.error(`${o.number} : ${errMsg(e)}`); }
    }
    toast.success(`${ok} commande(s) : ${STATUS_LABELS[status]}`);
    setSelected(new Set());
  };

  // FD-04: one First Delivery batch (100 max) for the selected confirmed orders
  const bulkShip = async () => {
    const targets = selectedOrders.filter((o) => ["confirmee", "en_preparation"].includes(o.status) && !["sent", "sending"].includes(o.shipment?.status));
    if (!targets.length) return toast.error("Sélectionne des commandes confirmées pas encore expédiées");
    if (targets.length > 100) return toast.error("100 commandes maximum par lot First Delivery");
    if (!window.confirm(`Créer ${targets.length} expédition(s) First Delivery ?`)) return;
    try {
      const r = await api("post", "/admin/shipments/bulk-create", { order_ids: targets.map((o) => o.id) });
      r.results.filter((x) => !x.ok).forEach((x) => toast.error(`${x.number || x.order_id} : ${x.error}`));
      toast.success(`${r.ok} expédition(s) créée(s)${r.failed ? ` · ${r.failed} en échec` : ""}`);
      load(true);
    } catch (e) { toast.error(apiError(e, "Création en masse impossible")); }
  };

  // Counted by the server: the list stops at 500 orders. Cancelled ones are left out of the amount.
  const kept = Object.entries(summary?.shown || {}).filter(([k]) => !filter || k === filter);
  const number = summary?.shown ? kept.reduce((n, [, x]) => n + x.n, 0) : shown.length;
  const pageTotal = summary?.shown ? kept.reduce((n, [k, x]) => n + (k === "annulee" ? 0 : x.amount), 0) : shown.filter((o) => o.status !== "annulee").reduce((s, o) => s + o.total, 0);
  const notif = summary?.notifications;

  return (
    <div data-testid="admin-orders">
      {compact ? (
        <div className="flex justify-between items-center mb-4">
          <h3 className="display" style={{ fontSize: 22 }}>Dernières commandes</h3>
          {summary?.counts.en_attente > 0 && <span className="status en_attente">{summary.counts.en_attente} en attente</span>}
        </div>
      ) : (
        <>
          <div className="orders-toolbar">
            <div className="search orders-search">
              <Search size={15} />
              <input placeholder="N°, client, téléphone, ville, produit, réf…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="admin-orders-search" />
            </div>
            <select className="input orders-select" value={sort} onChange={(e) => setSort(e.target.value)} data-testid="admin-orders-sort">
              <option value="new">Plus récentes</option>
              <option value="old">Plus anciennes</option>
              <option value="total_desc">Montant ↓</option>
              <option value="total_asc">Montant ↑</option>
            </select>
            <input type="date" className="input orders-select" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} title="Du" aria-label="Du" />
            <input type="date" className="input orders-select" value={dateTo} onChange={(e) => setDateTo(e.target.value)} title="Au" aria-label="Au" />
            <button className="icon-btn" onClick={() => load()} title="Actualiser" data-testid="admin-orders-refresh"><RefreshCw size={15} className={loading ? "spin" : ""} /></button>
            <button className="icon-btn" onClick={() => exportCsv(shown)} title="Exporter en CSV (Excel)" disabled={!shown.length}><Download size={15} /></button>
            <button className="btn btn-primary btn-sm" onClick={() => setCreating(true)} title="Saisir une commande pour un client sans compte" data-testid="admin-orders-new"><Plus size={14} /> Nouvelle commande</button>
          </div>

          <div className="pills mb-3">
            {["", ...Object.keys(STATUS_LABELS)].map((s) => (
              <button key={s} className={`pill ${filter === s ? "active" : ""}`} onClick={() => setFilter(s)} data-testid={`admin-orders-filter-${s || "all"}`}>
                {s ? STATUS_LABELS[s] : "Toutes"}
                {summary?.shown && <span className="pill-count">{s ? summary.shown[s].n : Object.values(summary.shown).reduce((n, x) => n + x.n, 0)}</span>}
              </button>
            ))}
          </div>

          <div className="orders-bar">
            <label className="check">
              <input type="checkbox" checked={allSelected} onChange={() => setSelected(allSelected ? new Set() : new Set(shown.map((o) => o.id)))} />
              {selectedOrders.length ? `${selectedOrders.length} sélectionnée(s)` : `${number} commande(s) · ${tnd(pageTotal)}`}
            </label>
            {selectedOrders.length > 0 && (
              <div className="flex gap-2 flex-wrap">
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("confirmee")}>Confirmer</button>
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("en_preparation")}>Préparer</button>
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("expediee")}>Expédier</button>
                {can(me, "shipping.manage") && <button className="btn btn-ghost btn-sm" onClick={bulkShip} data-testid="admin-orders-bulk-ship">Créer expéditions First Delivery</button>}
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("livree")}>Livrer</button>
                <button className="btn btn-ghost btn-sm" onClick={() => { if (!printSlips(selectedOrders)) toast.error("Autorise les fenêtres pop-up pour imprimer"); }}><Printer size={13} /> Bons de livraison</button>
                <button className="btn btn-ghost btn-sm" onClick={() => exportCsv(selectedOrders)}><Download size={13} /> CSV</button>
              </div>
            )}
            <div className="notif-state">
              <label className="check" title="Prévenir le client par e-mail et WhatsApp à chaque changement de statut">
                <input type="checkbox" checked={notifyClient} onChange={(e) => setNotifyClient(e.target.checked)} data-testid="admin-orders-notify-toggle" />
                {notifyClient ? <Bell size={13} /> : <BellOff size={13} />} Prévenir le client
              </label>
              {notif && (
                <span className="meta" title={notif.email ? `Alertes envoyées à ${notif.admin_emails.join(", ")}` : "Configure SMTP_HOST, SMTP_USER, SMTP_PASSWORD"}>
                  <Mail size={12} className={notif.email ? "ok" : "off"} /> e-mail {notif.email ? "actif" : "inactif"} ·{" "}
                  <MessageCircle size={12} className={notif.whatsapp_admin ? "ok" : "off"} /> alerte WhatsApp {notif.whatsapp_admin ? "active" : "inactive"} ·{" "}
                  <MessageCircle size={12} className={notif.whatsapp_client ? "ok" : "off"} /> WhatsApp client {notif.whatsapp_client ? "actif" : "inactif"}
                </span>
              )}
            </div>
          </div>
        </>
      )}

      {orders === null && <div className="empty">Chargement…</div>}
      {orders && shown.length === 0 && <div className="empty">Aucune commande{filter ? ` « ${STATUS_LABELS[filter]} »` : ""}{query ? ` pour « ${query} »` : ""}.</div>}

      <div className="grid gap-2">
        {shown.map((o) => (
          <div className={`panel order-row ${selected.has(o.id) ? "selected" : ""} ${o.status}`} key={o.id} data-testid={`admin-order-${o.number}`} onClick={() => setOpenId(o.id)}>
            {!compact && (
              <input type="checkbox" className="order-check" checked={selected.has(o.id)} onClick={(e) => e.stopPropagation()} onChange={() => toggle(o.id)} aria-label={`Sélectionner ${o.number}`} />
            )}
            <div className="order-main">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="mono y" style={{ fontWeight: 700 }}>{o.number}</span>
                <span className={`status ${o.status}`}>{STATUS_LABELS[o.status]}</span>
                <span className="meta" title={new Date(o.created_at).toLocaleString("fr-TN")}>{timeAgo(o.created_at)}</span>
                <RiskBadge risk={o.risk} />
                {o.credit && <span className="tag-note" title={`${tnd(o.credit.amount)} payés plus tard`}>Crédit {o.credit.number}</span>}
                {o.credit_request && <span className="tag-note" title={`Demande ${o.credit_request.number}, à accepter ou refuser dans Crédits`}>{o.credit_request.split ? `En ${o.credit_request.split} fois` : "Crédit"} : en attente</span>}
                {o.admin_discount > 0 && <span className="tag-note admin">Remise {tnd(o.admin_discount)}</span>}
                {o.preorder && <span className="tag-note" title="Commande créée à partir d'une précommande">Précommande {o.preorder.number}</span>}
                {o.source === "admin" && !o.preorder && <span className="tag-note admin" title={`Saisie par ${o.created_by || "l'admin"} · client sans compte`}>Saisie admin</span>}
                {o.client_action && <span className="tag-note">{o.client_action === "annulee" ? "Annulée par le client" : "Modifiée par le client"}</span>}
                {o.customer.note && <span className="tag-note" title={o.customer.note}>Note client</span>}
                {o.admin_note && <span className="tag-note admin" title={o.admin_note}>Note interne</span>}
                {o.shipment?.status === "sent" && <span className={`status ${fdTone(o.shipment.state_code)}`} title={`First Delivery · ${o.shipment.barcode}`}>FD · {o.shipment.state_label}</span>}
                {["failed", "unknown"].includes(o.shipment?.status) && <span className="tag-note" title="Expédition First Delivery en échec">Expédition en échec</span>}
              </div>
              <div className="text-sm mt-1"><b>{o.customer.full_name}</b> · <span className="mono">{o.customer.phone}</span> · <span className="meta">{o.pickup_point ? (o.pickup_point.type === "boutique" ? "Retrait en boutique" : `Point relais ${o.pickup_point.name}, ${o.customer.city}`) : o.customer.city}</span></div>
            </div>
            <Thumbs items={o.items} />
            <div className="order-side" onClick={(e) => e.stopPropagation()}>
              <div className="display y" style={{ fontSize: 22 }}>{tnd(o.total)}</div>
              <div className="flex gap-2 items-center justify-end mt-2">
                <a className="icon-btn sm" href={`tel:${o.customer.phone}`} title="Appeler"><Phone size={14} /></a>
                <a className="icon-btn sm wa" href={waLink(o)} target="_blank" rel="noreferrer" title="Écrire sur WhatsApp"><MessageCircle size={14} /></a>
                {NEXT_STEP[o.status] && (
                  <button className="btn btn-primary btn-sm" onClick={() => changeStatus(o, NEXT_STEP[o.status], notifyClient)} data-testid={`admin-order-next-${o.number}`}>
                    <Check size={13} /> {nextLabel(o)}
                  </button>
                )}
              </div>
              {!compact && (
                <select className="input mt-2 orders-select" value={o.status} onChange={(e) => changeStatus(o, e.target.value, notifyClient)} data-testid={`admin-order-status-select-${o.number}`}>
                  {Object.entries(STATUS_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              )}
            </div>
          </div>
        ))}
      </div>

      {creating && <NewOrder me={me} onClose={() => setCreating(false)} onCreated={(o) => { setCreating(false); setOrders((list) => [o, ...(list || [])]); setOpenId(o.id);
        api("get", "/admin/orders/summary", null, { params: chosen }).then((sm) => { known.current = sm.counts.en_attente; setSummary(sm); }).catch(() => {}); }} />}
      {open && <OrderDetail order={open} me={me} onChat={onChat} onCredit={onCredit} notifyDefault={notifyClient} onClose={() => setOpenId(null)} onUpdated={onUpdated} changeStatus={changeStatus}
        canDelete={can(me, "orders.delete")} onDeleted={(id) => { setOpenId(null); setOrders((list) => (list || []).filter((x) => x.id !== id)); load(true); }} />}
    </div>
  );
}
