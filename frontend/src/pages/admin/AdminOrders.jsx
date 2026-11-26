import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuthedApi, tnd, STATUS_LABELS } from "@/lib/api";

export default function AdminOrders({ compact = false }) {
  const api = useAuthedApi();
  const [orders, setOrders] = useState([]);
  const [filter, setFilter] = useState("");

  const load = useCallback(() => api("get", "/admin/orders", null, { params: { status: filter || undefined } }).then(setOrders), [api, filter]);
  useEffect(() => { load(); }, [load]);

  const change = async (o, status) => {
    await api("patch", `/admin/orders/${o.id}/status`, { status });
    toast.success(`Commande ${o.number} : ${STATUS_LABELS[status]}`);
    load();
  };

  const shown = compact ? orders.slice(0, 5) : orders;
  return (
    <div data-testid="admin-orders">
      {compact ? <h3 className="display mb-4" style={{ fontSize: 22 }}>Dernières commandes</h3> : (
        <div className="pills mb-4">
          {["", ...Object.keys(STATUS_LABELS)].map((s) => (
            <button key={s} className={`pill ${filter === s ? "active" : ""}`} onClick={() => setFilter(s)} data-testid={`admin-orders-filter-${s || "all"}`}>{s ? STATUS_LABELS[s] : "Toutes"}</button>
          ))}
        </div>
      )}
      {shown.length === 0 && <div className="empty">Aucune commande.</div>}
      <div className="grid gap-3">
        {shown.map((o) => (
          <div className="panel" key={o.id} style={{ padding: 18 }} data-testid={`admin-order-${o.number}`}>
            <div className="flex justify-between flex-wrap gap-3">
              <div>
                <div className="mono y" style={{ fontWeight: 700 }}>{o.number} <span className={`status ${o.status} ml-2`}>{STATUS_LABELS[o.status]}</span></div>
                <div className="meta mt-1">{new Date(o.created_at).toLocaleString("fr-TN")} · {o.email}</div>
                <div className="text-sm mt-2">{o.customer.full_name} · <b>{o.customer.phone}</b></div>
                <div className="meta">{o.customer.address}, {o.customer.city}</div>
                {o.customer.note && <div className="meta mt-1">Note : {o.customer.note}</div>}
              </div>
              <div className="text-right">
                <div className="display y" style={{ fontSize: 24 }}>{tnd(o.total)}</div>
                <select className="input mt-2" style={{ width: 170, padding: "8px 10px", fontSize: 13 }} value={o.status} onChange={(e) => change(o, e.target.value)} data-testid={`admin-order-status-select-${o.number}`}>
                  {Object.entries(STATUS_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              </div>
            </div>
            <div className="mt-3 border-t border-[var(--ligne)] pt-2">
              {o.items.map((i, k) => <div key={k} className="line"><span>{i.name}{i.option && ` · ${i.option}`} × {i.qty}</span><span>{tnd(i.price * i.qty)}</span></div>)}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
