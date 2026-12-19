import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useUser } from "@clerk/react";
import { useAuthedApi, tnd, imgUrl, STATUS_LABELS } from "@/lib/api";

export default function Account() {
  const api = useAuthedApi();
  const { user } = useUser();
  const [orders, setOrders] = useState(null);
  useEffect(() => { api("get", "/orders/me").then(setOrders).catch(() => setOrders([])); }, [api]);

  return (
    <div className="wrap" style={{ paddingTop: 56 }} data-testid="account-page">
      <span className="eyebrow">Mon compte · {user?.primaryEmailAddress?.emailAddress}</span>
      <h1 className="section-title">Mes commandes</h1>
      {orders && orders.length === 0 && <div className="empty" data-testid="account-no-orders">Aucune commande pour l'instant. <Link to="/#catalogue" className="y">Commencer</Link></div>}
      <div className="grid gap-4">
        {orders?.map((o) => (
          <div className="panel" key={o.id} data-testid={`account-order-${o.number}`}>
            <div className="flex justify-between items-start flex-wrap gap-3 mb-3">
              <div>
                <div className="mono y" style={{ fontWeight: 700 }}>{o.number}</div>
                <div className="meta">{new Date(o.created_at).toLocaleString("fr-TN")}</div>
              </div>
              <span className={`status ${o.status}`} data-testid={`account-order-status-${o.number}`}>{STATUS_LABELS[o.status]}</span>
            </div>
            {o.items.map((i, k) => (
              <div key={k} className="line items-center gap-3">
                <span className="flex items-center gap-3 min-w-0">
                  {i.image && <Link to={`/produit/${i.product_id}`}><img src={imgUrl(i.image)} alt="" className="w-11 h-11 object-cover rounded-sm bg-white shrink-0" /></Link>}
                  <span>{i.name}{i.option && ` · ${i.option}`} × {i.qty}</span>
                </span>
                <span className="whitespace-nowrap">{tnd(i.price * i.qty)}</span>
              </div>
            ))}
            <div className="line"><span>Livraison</span><span>{tnd(o.delivery_fee)}</span></div>
            <div className="line total"><span>Total · à payer à la livraison</span><b>{tnd(o.total)}</b></div>
          </div>
        ))}
      </div>
    </div>
  );
}
