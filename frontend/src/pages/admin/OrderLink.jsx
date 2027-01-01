import { useState } from "react";
import { createPortal } from "react-dom";
import { toast } from "sonner";
import OrderDetail from "@/pages/admin/OrderDetail";
import { useOrderActions } from "@/pages/admin/AdminOrders";
import { useAuthedApi, apiError, can } from "@/lib/api";

function OrderWindow({ first, me, onClose, onChanged }) {
  const api = useAuthedApi();
  const [order, setOrder] = useState(first);
  const onUpdated = (u) => {
    setOrder((o) => ({ risk: o.risk, credit_request: u.credit || u.status === "annulee" ? undefined : o.credit_request, ...u }));
    onChanged?.();
  };
  const changeStatus = useOrderActions(api, onUpdated);
  return <OrderDetail order={order} me={me} notifyDefault onClose={onClose} onUpdated={onUpdated} changeStatus={changeStatus}
    canDelete={can(me, "orders.delete")} onDeleted={() => { onClose(); onChanged?.(); }} />;
}

/** The number of an order, which opens it over the page. `onChanged`: read the page again after a change. Plain text without `id` or permission. */
export default function OrderLink({ id, number, me, onChanged }) {
  const api = useAuthedApi();
  const [order, setOrder] = useState(null);
  const [busy, setBusy] = useState(false);
  if (!id || !can(me, "orders.manage")) return <b className="mono">{number}</b>;
  const open = async () => {
    setBusy(true);
    try { setOrder(await api("get", `/admin/orders/${id}`)); } catch (e) { toast.error(apiError(e)); }
    setBusy(false);
  };
  return (
    <>
      <button type="button" className="mono y underline" disabled={busy} onClick={(e) => { e.stopPropagation(); open(); }} title="Ouvrir la commande" data-testid={`order-link-${number}`}>{number}</button>
      {order && createPortal(
        // over a dialog too (70 at most); a click inside is not one on the row the link is in
        <div style={{ position: "relative", zIndex: 75 }} onClick={(e) => e.stopPropagation()}><OrderWindow first={order} me={me} onClose={() => setOrder(null)} onChanged={onChanged} /></div>, document.body)}
    </>
  );
}
