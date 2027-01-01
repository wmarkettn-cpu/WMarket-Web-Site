import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Search } from "lucide-react";
import { useAuthedApi, apiError, fmtDate, tnd, CREDIT_STATUS_LABELS, STATUS_LABELS } from "@/lib/api";

const URL = "/admin/credits";

/** The list read again a moment after each key. null while it is loading. */
function useFound(path, params) {
  const api = useAuthedApi();
  const [list, setList] = useState(null);
  const key = JSON.stringify(params);
  useEffect(() => {
    let on = true;
    const t = setTimeout(() => api("get", path, undefined, { params: JSON.parse(key) }).then((r) => on && setList(r)).catch((e) => on && toast.error(apiError(e))), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, path, key]);
  return list;
}

const Box = ({ q, setQ, placeholder, help, list, empty, testid, children }) => (
  <div className="od-box mt-3 mb-3" data-testid={testid}>
    <p className="meta mb-3">{help}</p>
    <div className="search mb-3" style={{ maxWidth: "none" }}><Search size={15} /><input autoFocus placeholder={placeholder} aria-label={placeholder} maxLength={80} value={q} onChange={(e) => setQ(e.target.value)} data-testid={`${testid}-search`} /></div>
    {!list ? <div className="meta">Chargement…</div> : list.length ? children : <div className="meta">{empty}</div>}
  </div>
);

const confirmed = (same, orderName, creditName) => same || window.confirm(`La commande est au nom de ${orderName}, le crédit au nom de ${creditName}. Rattacher quand même ?`);

/** From a credit made without order: the order it belongs to. `onPick(order, other_client)`. */
export function OrderPicker({ c, onPick }) {
  const [q, setQ] = useState("");
  const list = useFound(`${URL}/orders`, { q, client_id: c.client_id });
  return (
    <Box q={q} setQ={setQ} list={list} testid="credit-attach-order" placeholder="N° de commande, nom ou téléphone…"
      help={`Commandes de ${c.client.name}. Les ${tnd(c.amount)} du crédit ne seront plus à encaisser avec la commande ; les paiements et les dates ne changent pas.`}
      empty={q ? "Aucune commande possible. Une commande annulée, déjà encaissée ou déjà à crédit n'apparaît pas." : "Aucune commande possible pour ce client : cherche par numéro ou par nom."}>
      {list?.map((o) => (
        <div key={o.id} className="line items-center gap-3">
          <span className="min-w-0"><b className="mono">{o.number}</b> · {o.client} <span className="meta">{o.phone} · {fmtDate(o.created_at)} · {STATUS_LABELS[o.status]}</span>
            {c.amount > o.total && <div className="meta">Total inférieur au crédit</div>}</span>
          <span className="whitespace-nowrap"><span className="mono mr-2">{tnd(o.total)}</span>
            <button type="button" className="btn btn-primary btn-sm" disabled={c.amount > o.total} onClick={() => confirmed(o.same_client, o.client, c.client.name) && onPick(o, !o.same_client)} data-testid={`credit-attach-${o.number}`}>Rattacher</button></span>
        </div>
      ))}
    </Box>
  );
}

/** From an order: the credit made without order, or taken from the Excel file, that pays it. `onAttached(order.credit)`. */
export function CreditPicker({ order: o, onAttached }) {
  const api = useAuthedApi();
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const list = useFound(`${URL}/attachable`, { q, order_id: o.id });
  const attach = async (c) => {
    if (!confirmed(c.same_client, o.customer.full_name, c.client_name)) return;
    setBusy(true);
    try {
      const n = await api("post", `${URL}/${c.id}/order`, { rev: c.rev, order_id: o.id, other_client: !c.same_client });
      toast.success(`Crédit ${c.number} rattaché à ${o.number}`);
      onAttached(n.order.credit);
    } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };
  return (
    <Box q={q} setQ={setQ} list={list} testid="order-attach-credit" placeholder="N° de crédit, article, nom ou téléphone…"
      help="Crédits de ce client qui n'ont pas encore de commande. Le montant du crédit ne sera plus à encaisser avec la commande ; ses paiements et ses dates ne changent pas."
      empty={q ? "Aucun crédit sans commande ne correspond." : "Aucun crédit sans commande pour ce client : cherche par numéro, article ou nom."}>
      {list?.map((c) => (
        <div key={c.id} className="line items-center gap-3">
          <span className="min-w-0"><b className="mono">{c.number}</b> · {c.article} <span className="meta">{c.client_name} · {fmtDate(c.created_at)} · {CREDIT_STATUS_LABELS[c.status]} · reste {tnd(c.balance)}</span>
            {c.amount > o.total && <div className="meta">Dépasse le total de la commande</div>}</span>
          <span className="whitespace-nowrap"><span className="mono mr-2">{tnd(c.amount)}</span>
            <button type="button" className="btn btn-primary btn-sm" disabled={busy || c.amount > o.total} onClick={() => attach(c)} data-testid={`order-attach-${c.number}`}>Rattacher</button></span>
        </div>
      ))}
    </Box>
  );
}
