import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Check, Minus, Plus, Search, Trash2, Undo2 } from "lucide-react";
import { useAuthedApi, apiError, imgUrl, pts, tnd, PRODUCT_STATUS_LABELS } from "@/lib/api";
import { notifFailures } from "@/pages/admin/orderUtils";

const AMOUNTS = [["subtotal", "Sous-total", 1], ["delivery_fee", "Livraison", 1], ["loyalty_discount", "Réduction fidélité", -1], ["promo_discount", "Code promo", -1], ["admin_discount", "Remise", -1]];

// « sold »: already out of the stock, the units left are not touched
const stockText = (p) => (p.stock > 0 ? `${p.stock} en stock` : p.outside > 0 ? `Vendu hors site (${p.outside})` : "Plus en stock");

/** Changes the articles of an order (backend/order_edit.py). Every amount shown comes from the server, which works it out as it will be saved. */
export default function EditItems({ order: o, onClose, onUpdated }) {
  const api = useAuthedApi();
  const url = `/admin/orders/${o.id}/items`;
  const [lines, setLines] = useState(() => o.items.map((i, index) => ({ ...i, key: `o${index}`, index, option: i.option || "", was: i })));
  const [products, setProducts] = useState({}); // id: as it is today, for its sizes and its stock
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);
  const [plan, setPlan] = useState(null); // the new amounts, or { error }
  const [reason, setReason] = useState("");
  const [tell, setTell] = useState(false);
  const [busy, setBusy] = useState(false);
  const count = useRef(0);

  const waiting = o.status === "en_attente"; // holds no stock yet
  useEffect(() => { // a deleted one keeps its size as it is
    const ids = new URLSearchParams([...new Set(o.items.map((i) => i.product_id))].map((id) => ["ids", id]));
    api("get", `/admin/orders/products?${ids}`).then((l) => setProducts((s) => ({ ...Object.fromEntries(l.map((p) => [p.id, p])), ...s }))).catch(() => {});
  }, [api, o.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (q.trim().length < 2) { setFound(null); return undefined; }
    let on = true;
    const t = setTimeout(() => api("get", "/admin/orders/products", null, { params: { q: q.trim() } }).then((l) => on && setFound(l)).catch((e) => on && toast.error(apiError(e))), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, q]);

  const kept = lines.filter((l) => !l.gone);
  const body = { seen: o.total, seen_units: o.items.reduce((n, i) => n + i.qty, 0), items: kept.map((l) => (l.index === undefined ? { product_id: l.product_id, qty: l.qty, option: l.option, sold: !!l.sold } : { index: l.index, qty: l.qty, option: l.option })) };
  const key = JSON.stringify(body);
  useEffect(() => {
    let on = true;
    setPlan(null);
    if (!JSON.parse(key).items.length) { setPlan({ error: "Une commande garde au moins un article : pour tout retirer, annule-la." }); return undefined; }
    const t = setTimeout(() => api("put", url, { ...JSON.parse(key), dry_run: true }).then((r) => on && setPlan(r)).catch((e) => on && setPlan({ error: apiError(e, "Modification impossible") })), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, url, key]);

  const change = (k, x) => setLines((all) => all.map((l) => (l.key === k ? { ...l, ...x } : l)));
  const add = (p) => {
    const option = p.options?.[0] || "";
    const sold = p.stock <= 0;
    const same = lines.find((l) => !l.gone && !!l.sold === sold && l.product_id === p.id && l.option === option && l.price === p.price);
    setProducts((s) => ({ ...s, [p.id]: p }));
    if (same) change(same.key, { qty: Math.min(50, same.qty + 1) });
    else { count.current += 1; setLines((all) => [...all, { key: `n${count.current}`, product_id: p.id, name: p.name, image: p.images?.[0], price: p.price, qty: 1, option, sold }]); }
    setQ("");
  };
  const remove = (l) => (l.index === undefined ? setLines((all) => all.filter((x) => x.key !== l.key)) : change(l.key, { gone: true }));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const n = await api("put", url, { ...body, reason, notify: tell });
      if (tell) notifFailures((n.notifications || []).slice((o.notifications || []).length)).forEach((m) => toast.error(m));
      toast.success(`Commande modifiée · nouveau total ${tnd(n.total)}`);
      onUpdated({ credit_request: o.credit_request, ...n });
      onClose();
    } catch (err) { toast.error(apiError(err, "Modification impossible")); setBusy(false); }
  };
  const ready = plan && !plan.error;
  const gap = ready ? Math.round((plan.total - o.total) * 1000) / 1000 : 0;

  return (
    <form className="od-box" onSubmit={save} data-testid="order-edit-items">
      {lines.map((l) => {
        const p = products[l.product_id];
        const options = [...new Set([...(p?.options || []), l.was?.option, l.option])].filter(Boolean);
        const low = Math.max(1, l.was?.returned_qty || 0);
        return (
          <div key={l.key} className="flex gap-3 items-center flex-wrap py-2 border-b border-[var(--ligne)]" style={l.gone ? { opacity: 0.5 } : undefined} data-testid={`order-edit-line-${l.key}`}>
            <img src={imgUrl(l.image)} alt="" className="w-10 h-10 object-cover rounded-sm" />
            <div className="min-w-0 text-sm" style={{ flex: "1 1 130px" }}><span style={l.gone ? { textDecoration: "line-through" } : undefined}>{l.name}</span>{l.index === undefined && <> <span className="status livree">Ajouté</span></>}
              <div className="meta">{tnd(l.price)}{p && ` · ${stockText(p)}`}{p && p.status !== "active" && ` · ${PRODUCT_STATUS_LABELS[p.status]}`}{l.was?.returned_qty > 0 && ` · ${l.was.returned_qty} retourné(s)`}</div>
              {l.index === undefined && !waiting && <label className="check mt-1"><input type="checkbox" checked={!!l.sold} onChange={(e) => change(l.key, { sold: e.target.checked })} data-testid={`order-edit-sold-${l.key}`} /> Déjà vendu (ne pas retirer du stock)</label>}</div>
            {l.gone ? <button type="button" className="btn btn-ghost btn-sm" onClick={() => change(l.key, { gone: false })}><Undo2 size={12} /> Remettre</button> : <>
              {options.length > 0 && <select className="input" style={{ width: 90, padding: "6px 8px" }} value={l.option} onChange={(e) => change(l.key, { option: e.target.value })} aria-label={`Option de ${l.name}`} data-testid={`order-edit-option-${l.key}`}>
                {!l.option && <option value="">—</option>}{options.map((x) => <option key={x}>{x}</option>)}</select>}
              <div className="flex items-center gap-1">
                <button type="button" className="icon-btn sm" disabled={l.qty <= low} onClick={() => change(l.key, { qty: l.qty - 1 })} title="Moins"><Minus size={12} /></button>
                <span className="mono" style={{ minWidth: 24, textAlign: "center" }}>{l.qty}</span>
                <button type="button" className="icon-btn sm" disabled={l.qty >= 50} onClick={() => change(l.key, { qty: l.qty + 1 })} title="Plus" data-testid={`order-edit-more-${l.key}`}><Plus size={12} /></button>
              </div>
              <span className="mono text-sm text-right" style={{ minWidth: 76 }}>{tnd(Math.round(l.price * l.qty * 1000) / 1000)}</span>
              <button type="button" className="icon-btn sm" disabled={l.index !== undefined && o.returns?.length > 0} onClick={() => remove(l)} title={l.index !== undefined && o.returns?.length > 0 ? "Commande avec un retour : passe par « Retour d'articles »" : "Retirer"} data-testid={`order-edit-remove-${l.key}`}><Trash2 size={12} /></button>
            </>}
          </div>
        );
      })}
      <div className="search mt-3" style={{ maxWidth: "none" }}><Search size={15} /><input placeholder="Ajouter un article : nom, marque, référence…" aria-label="Ajouter un article" maxLength={80} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} data-testid="order-edit-search" /></div>
      {found?.map((p) => (
        <button type="button" key={p.id} className="address-pick flex items-center gap-3 mt-1 w-full" disabled={p.stock <= 0 && waiting} onClick={() => add(p)} data-testid={`order-edit-add-${p.id}`}>
          <img src={imgUrl(p.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm" />
          <span className="flex-1 min-w-0 text-left"><b>{p.name}</b> <span className="meta">· {[p.brand, p.sku].filter(Boolean).join(" · ")}</span><div className="meta">{stockText(p)}{p.status !== "active" && ` · ${PRODUCT_STATUS_LABELS[p.status]}`}{p.stock <= 0 && (waiting ? " · confirme d'abord la commande pour l'ajouter" : " · sera ajouté comme déjà vendu")}</div></span><span className="mono">{tnd(p.price)}</span>
        </button>
      ))}
      {found?.length === 0 && <div className="meta mt-2">Aucun produit trouvé pour « {q} ».</div>}

      <div className="mt-3" data-testid="order-edit-plan">
        {!plan ? <div className="meta">Calcul…</div> : plan.error ? <div className="od-note">{plan.error}</div> : <>
          {AMOUNTS.filter(([k]) => plan[k] || plan.before[k] || k === "delivery_fee").map(([k, l, way]) => (
            <div className="line" key={k}><span>{l}</span><span>{Math.abs((plan[k] || 0) - plan.before[k]) > 0.0005 && <s className="meta mr-2">{tnd(plan.before[k])}</s>}{way < 0 && "−"}{k === "delivery_fee" && !plan[k] ? "Offerte" : tnd(plan[k] || 0)}</span></div>
          ))}
          <div className="line total"><span>Nouveau total{gap !== 0 && <span className="meta"> ({gap > 0 ? "+" : "−"}{tnd(Math.abs(gap))})</span>}</span><b data-testid="order-edit-total">{tnd(plan.total)}</b></div>
          {o.credit && <div className="line"><span>Payé à crédit · {o.credit.number}</span><span>−{tnd(o.credit.amount)}</span></div>}
          {o.credit && <div className="line"><span>À encaisser hors crédit</span><b data-testid="order-edit-due">{tnd(plan.cash_due)}</b></div>}
          {plan.points > 0 && <div className="meta mt-1">{pts(plan.points)} {o.status === "livree" ? "au total pour cette commande" : "à la livraison"}.</div>}
          {plan.warnings?.map((w) => <div className="od-note mt-2" key={w} data-testid="order-edit-warning">{w}</div>)}
          {plan.changes.length > 0 && <ul className="meta mt-2" data-testid="order-edit-changes">{plan.changes.map((c) => <li key={c}>{c}</li>)}</ul>}
        </>}
      </div>
      <div className="field mt-3"><label htmlFor="order-edit-reason">Motif (interne, facultatif)</label><input id="order-edit-reason" className="input" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Ex. : article oublié à la saisie" /></div>
      <div className="mb-3"><label className="check"><input type="checkbox" checked={tell} onChange={(e) => setTell(e.target.checked)} data-testid="order-edit-notify" /> Renvoyer la commande à jour au client</label></div>
      <button className="btn btn-primary btn-sm mr-2" disabled={busy || !ready || !plan.changes.length} data-testid="order-edit-save"><Check size={13} /> Enregistrer</button>
      <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onClose}>Fermer</button>
    </form>
  );
}
