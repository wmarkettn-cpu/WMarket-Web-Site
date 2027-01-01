import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Search, RefreshCw, X, Phone, MessageCircle, Send, ShoppingBag, Ban, RotateCcw, Check, Plus, ListChecks, Coins, Trash2 } from "lucide-react";
import { useAuthedApi, apiError, can, tnd, fmtDate, fmtDateTime, todayTn, PREORDER_STATUS_LABELS, PREORDER_KIND_LABELS } from "@/lib/api";
import { PreorderStatus, PreorderItems, CartSummary, OfferTotals } from "@/components/preorder/PreorderParts";
import CartEditor from "@/components/preorder/CartEditor";
import { SITES, cartBody, cartOf, cartProblem, inDinars, linkIn, siteMoney } from "@/lib/webCarts";
import PreorderPricing from "@/pages/admin/PreorderPricing";
import NewOrder from "@/pages/admin/NewOrder";
import NewPreorder from "@/pages/admin/NewPreorder";
import { timeAgo, waPhone } from "@/pages/admin/orderUtils";
import ProductLink from "@/pages/admin/ProductLink";

const REFRESH_MS = 60000;
const OPEN = ["en_attente", "en_cours"];

const StockNow = ({ p }) => {
  if (p.kind !== "stock" || !OPEN.includes(p.status)) return null;
  if (p.stock_now == null) return <span className="tag-note">Produit retiré de la vente</span>;
  return p.stock_now > 0 ? <span className="tag-note admin" data-testid={`preorder-back-${p.number}`}>En stock : {p.stock_now}</span> : <span className="tag-note">Épuisé</span>;
};

function OfferForm({ preorder: p, rules, onSent }) {
  const api = useAuthedApi();
  const o = p.offer;
  const [prices, setPrices] = useState(p.items.map((_, k) => (o ? o.prices[k] : p.estimate?.prices[k]) ?? ""));
  const [missing, setMissing] = useState(p.items.map((_, k) => !!o && o.prices[k] == null));
  const [fee, setFee] = useState(o?.delivery_fee ?? p.estimate?.delivery_fee ?? 8);
  const [eta, setEta] = useState(o?.eta || "");
  const [message, setMessage] = useState(o?.message || "");
  const [busy, setBusy] = useState(false);
  const at = (list, k, v) => list.map((x, j) => (j === k ? v : x));
  const total = p.items.reduce((s, i, k) => s + (missing[k] ? 0 : Number(prices[k] || 0) * i.qty), Number(fee || 0));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const doc = await api("post", `/admin/preorders/${p.id}/offer`, { prices: prices.map((v, k) => (missing[k] ? null : Number(v))), delivery_fee: Number(fee || 0), eta, message });
      if (p.user_id || doc.email) toast.success("Offre envoyée au client");
      else toast.success("Offre enregistrée : transmets-la au client avec le bouton WhatsApp");
      if (doc.email === false) toast.error(p.user_id ? "L'e-mail n'est pas parti : le client verra l'offre dans son espace client" : "L'e-mail n'est pas parti : préviens le client toi-même");
      onSent(doc);
    } catch (err) { toast.error(apiError(err, "Envoi de l'offre impossible")); }
    finally { setBusy(false); }
  };

  return (
    <form className="od-box" onSubmit={submit} data-testid="preorder-offer-form">
      {!o && p.estimate?.prices.some((x) => x != null) && <p className="od-note mb-3" data-testid="preorder-offer-prefilled">Prix remplis avec tes tarifs ({Object.entries(p.estimate.rates).map(([c, r]) => `1 ${c} = ${r} DT`).join(", ")}{p.estimate.service_percent ? `, service ${p.estimate.service_percent} %` : ""}). Vérifie-les sur le site avant d'envoyer.</p>}
      {p.items.map((i, k) => (
        <div key={k} className="flex gap-3 items-center flex-wrap mb-3">
          <span className="flex-1 min-w-[160px] text-sm">{i.name}{i.option && ` · ${i.option}`} × {i.qty}{i.site_price && <span className="meta"> · {siteMoney(i.site_price, i.site_currency)} sur le site{inDinars(i.site_price, i.site_currency, rules) != null && ` = ${tnd(inDinars(i.site_price, i.site_currency, rules))} au change`}</span>}</span>
          <input className="input" style={{ width: 130 }} type="number" step="0.001" min="0.001" required={!missing[k]} disabled={missing[k]} placeholder="Prix WMARKET" title="Prix proposé par WMARKET pour une pièce" aria-label={`Prix WMARKET d'une pièce de ${i.name}`}
            value={missing[k] ? "" : prices[k]} onChange={(e) => setPrices(at(prices, k, e.target.value))} data-testid={`preorder-offer-price-${k}`} />
          <label className="check"><input type="checkbox" checked={missing[k]} onChange={(e) => setMissing(at(missing, k, e.target.checked))} data-testid={`preorder-offer-missing-${k}`} /> Indisponible</label>
        </div>
      ))}
      <div className="grid sm:grid-cols-2 gap-x-4">
        <div className="field"><label htmlFor="offer-fee">Livraison (DT)</label><input id="offer-fee" className="input" type="number" step="0.001" min="0" value={fee} onChange={(e) => setFee(e.target.value)} data-testid="preorder-offer-fee" /></div>
        <div className="field"><label htmlFor="offer-eta">Réception estimée</label><input id="offer-eta" className="input" type="date" required min={todayTn()} value={eta} onChange={(e) => setEta(e.target.value)} data-testid="preorder-offer-eta" /></div>
      </div>
      <div className="field"><label htmlFor="offer-message">Message au client (facultatif)</label><textarea id="offer-message" className="input" maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)} /></div>
      <button className="btn btn-primary btn-sm" disabled={busy || missing.every(Boolean)} data-testid="preorder-offer-send"><Send size={13} /> {busy ? "Envoi…" : `${p.status === "offre" ? "Remplacer l'offre" : p.user_id || p.email ? "Envoyer l'offre" : "Enregistrer l'offre"} · ${tnd(total)}`}</button>
    </form>
  );
}

const offerText = ({ offer: o, items }) => ` Notre offre :\n${items.map((i, k) => `- ${i.name}${i.option ? ` (${i.option})` : ""} x${i.qty} : ${o.prices[k] == null ? "indisponible" : tnd(o.prices[k] * i.qty)}`).join("\n")}\nLivraison : ${o.delivery_fee ? tnd(o.delivery_fee) : "gratuite"}\nTotal : ${tnd(o.total)}\nRéception estimée : ${fmtDate(o.eta)}${o.message ? `\n${o.message}` : ""}\nEst-ce que tu l'acceptes ?`;

/** The articles as the shop finds them in the cart of the client, before its offer. */
function ItemsForm({ preorder: p, onSaved, onClose }) {
  const api = useAuthedApi();
  const [cart, setCart] = useState(() => { const c = cartOf(p); return p.items.length === 1 && p.cart_url && !p.items[0].site_price && /^Panier .* partagé$/.test(p.items[0].name) ? { ...c, items: [] } : c; });
  const [busy, setBusy] = useState(false);
  const site = p.site || "autre";
  const save = async () => {
    const body = { ...cart, url: linkIn(cart.url) };
    const problem = cart.items.length ? cartProblem(site, body, true) : "Ajoute les articles du panier";
    if (problem) return toast.error(problem);
    setBusy(true);
    try { onSaved(await api("put", `/admin/preorders/${p.id}/items`, cartBody(site, body))); toast.success("Articles enregistrés"); }
    catch (err) { toast.error(apiError(err, "Enregistrement impossible")); setBusy(false); }
    return undefined;
  };
  return (
    <div className="od-box" data-testid="preorder-items-form">
      <CartEditor site={site} cart={cart} onChange={setCart} shop />
      <div className="flex gap-2 mt-4"><button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={save} data-testid="preorder-items-save"><Check size={13} /> {busy ? "Patiente…" : "Enregistrer les articles"}</button><button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Fermer</button></div>
    </div>
  );
}

function Detail({ preorder: p, onClose, onUpdated, onOrder, onDelete }) {
  const api = useAuthedApi();
  const [note, setNote] = useState(p.admin_note || "");
  const [busy, setBusy] = useState(false);
  const [detailing, setDetailing] = useState(false);
  const [rules, setRules] = useState(null);
  useEffect(() => { if (p.kind === "web") api("get", "/admin/preorders/pricing").then(setRules).catch(() => {}); }, [api, p.kind]);
  const c = p.customer;
  const web = p.kind === "web";
  const ready = web ? p.status === "acceptee" : OPEN.includes(p.status);
  const short = !web && (p.stock_now ?? 0) < p.items[0].qty;

  const toAnswer = p.status === "offre" && !p.user_id; // no account: the client answers the shop

  const patch = async (path, body, message, method = "patch") => {
    setBusy(true);
    try { onUpdated(await api(method, `/admin/preorders/${p.id}/${path}`, body)); toast.success(message); }
    catch (err) { toast.error(apiError(err, "Action impossible")); }
    finally { setBusy(false); }
  };
  const status = (s) => {
    if (s === "annulee" && !window.confirm(`Annuler la précommande ${p.number} ?`)) return;
    patch("status", { status: s }, `${p.number} : ${PREORDER_STATUS_LABELS[s]}`);
  };

  const answer = (accept) => patch("answer", { offer_id: p.offer.id, accept }, accept ? "Offre acceptée" : "Offre refusée", "post");

  return (
    <div className="modal" onClick={onClose}>
      <div className="modal-box modal-wide" role="dialog" aria-modal="true" aria-label={`Précommande ${p.number}`} onClick={(e) => e.stopPropagation()} data-testid="admin-preorder-detail">
        <div className="modal-head">
          <div><h3>Précommande {p.number}</h3><div className="meta mt-1">{PREORDER_KIND_LABELS[p.kind]} · {fmtDateTime(p.created_at)}</div></div>
          <button className="icon-btn" onClick={onClose} title="Fermer" aria-label="Fermer" data-testid="admin-preorder-close"><X size={16} /></button>
        </div>
        <div style={{ padding: "18px 22px" }}>
          <div className="flex gap-2 items-center flex-wrap">
            <PreorderStatus status={p.status} testid="admin-preorder-status" />
            <StockNow p={p} />
            {["en_attente", "annulee", "refusee"].includes(p.status) && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => status("en_cours")} data-testid="admin-preorder-take">{p.status === "en_attente" ? <><Check size={13} /> Prendre en charge</> : <><RotateCcw size={13} /> Rouvrir</>}</button>}
            {ready && <button className="btn btn-primary btn-sm" disabled={busy || short} title={short ? "Stock insuffisant pour créer la commande" : undefined} onClick={() => onOrder(p)} data-testid="admin-preorder-order"><ShoppingBag size={13} /> Créer la commande</button>}
            {ready && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => status("terminee")} title="Traitée sans créer de commande" data-testid="admin-preorder-done">Marquer terminée</button>}
            {!["annulee", "convertie", "terminee"].includes(p.status) && <button className="btn btn-ghost btn-sm danger" disabled={busy} onClick={() => status("annulee")} data-testid="admin-preorder-cancel"><Ban size={13} /> Annuler</button>}
            {onDelete && <button className="btn btn-ghost btn-sm danger" disabled={busy} onClick={() => onDelete(p)} title="Supprimer définitivement (super admin)" data-testid="admin-preorder-delete"><Trash2 size={13} /> Supprimer</button>}
          </div>
          {toAnswer && (
            <div className="od-note mt-3">Ce client n'a pas de compte : envoie-lui l'offre, puis note ici sa réponse.
              <div className="flex gap-2 mt-2 flex-wrap">
                <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => answer(true)} data-testid="admin-preorder-accept"><Check size={13} /> Le client accepte</button>
                <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => answer(false)} data-testid="admin-preorder-refuse"><X size={13} /> Le client refuse</button>
              </div>
            </div>
          )}
          {p.order && <div className="od-note mt-3">Commande créée : <b className="mono">{p.order.number}</b> (onglet Commandes)</div>}
          {web && ready && <div className="od-note mt-3">Pour la livrer comme une commande, ajoute d'abord les articles reçus au catalogue, au prix de l'offre.</div>}

          <h4 className="od-title">Client</h4>
          <div className="od-box">
            <b>{c.full_name}</b> · <span className="mono">{c.phone}</span> · {c.city}
            <div className="meta mt-1">{[p.email, !p.user_id && "Sans compte"].filter(Boolean).join(" · ")}</div>
            {p.note && <div className="od-note mt-2 whitespace-pre-line">{p.note}</div>}
            <div className="flex gap-2 mt-3">
              <a className="btn btn-ghost btn-sm" href={`tel:${c.phone}`}><Phone size={13} /> Appeler</a>
              <a className="btn btn-ghost btn-sm" href={`https://wa.me/${waPhone(c.phone)}?text=${encodeURIComponent(`Bonjour ${c.full_name}, ici WMARKET, au sujet de ta précommande ${p.number}.${toAnswer ? offerText(p) : ""}`)}`} target="_blank" rel="noreferrer"><MessageCircle size={13} /> WhatsApp</a>
            </div>
          </div>

          <h4 className="od-title">{web ? "Articles demandés" : "Article précommandé"}</h4>
          <div className="od-box">
            {!web && <div className="mb-2"><ProductLink id={p.items[0].product_id} className="meta">Ouvrir la fiche produit</ProductLink></div>}
            {web && <CartSummary preorder={p} offer={p.offer} shop rules={rules} />}
            <PreorderItems preorder={p} offer={p.offer} />
            {p.offer ? <OfferTotals offer={p.offer} /> : !web && <div className="meta mt-2">Réf. {p.items[0].ref} · prix au moment de la demande</div>}
          </div>

          {web && OPEN.includes(p.status) && (detailing ? <ItemsForm preorder={p} onClose={() => setDetailing(false)} onSaved={(doc) => { setDetailing(false); onUpdated(doc); }} />
            : <button type="button" className="btn btn-ghost btn-sm mt-3" onClick={() => setDetailing(true)} data-testid="preorder-items-edit"><ListChecks size={13} /> Détailler ou corriger les articles</button>)}

          {web && !detailing && ["en_attente", "en_cours", "offre", "refusee"].includes(p.status) && (
            <><h4 className="od-title">{p.offer ? "Modifier l'offre" : "Répondre par une offre"}</h4><OfferForm key={p.offer?.id || p.updated_at} preorder={p} rules={rules} onSent={onUpdated} /></>
          )}

          <h4 className="od-title">Note interne <span className="meta">(invisible pour le client)</span></h4>
          <textarea className="input" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} data-testid="admin-preorder-note" />
          <button className="btn btn-ghost btn-sm mt-2" disabled={busy || note === (p.admin_note || "")} onClick={() => patch("note", { note }, "Note enregistrée")}>Enregistrer la note</button>

          <h4 className="od-title">Historique</h4>
          <ol className="timeline">
            {[...p.history].reverse().map((h, k) => <li key={k}><PreorderStatus status={h.status} /> <span className="meta">{fmtDateTime(h.at)} · {h.by === "client" ? "client" : h.by}</span></li>)}
          </ol>
        </div>
      </div>
    </div>
  );
}

/** Pre-orders, apart from the orders: out-of-stock products, and quotes on articles of other sites. */
export default function AdminPreorders({ me, onTodo }) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("");
  const [kind, setKind] = useState(""); // "stock", "web", or "web:<site>"
  const [pricing, setPricing] = useState(false);
  const closePricing = useCallback(() => setPricing(false), []);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(null);
  const [ordering, setOrdering] = useState(null);
  const [adding, setAdding] = useState(false);

  useEffect(() => { const t = setTimeout(() => setQuery(q), 300); return () => clearTimeout(t); }, [q]);
  const refreshTodo = useCallback(() => { api("get", "/admin/preorders/todo").then((r) => onTodo(r.todo)).catch(() => {}); }, [api, onTodo]);
  const load = useCallback((silent = false) => {
    refreshTodo();
    return api("get", "/admin/preorders", null, { params: { status, kind: kind.split(":")[0], site: kind.split(":")[1] || "", q: query } })
      .then(setData).catch((e) => { if (!silent) toast.error(apiError(e, "Chargement des précommandes impossible")); });
  }, [api, status, kind, query, refreshTodo]);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(true); }, REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  const updated = (doc) => { setOpen(doc); load(true); };
  const remove = async (p) => {
    const sure = [`Supprimer définitivement la précommande ${p.number} de ${p.customer.full_name} ?`, "Elle disparaît aussi de l'espace du client, et ne peut pas être récupérée.",
      p.status === "acceptee" && "Attention : le client a accepté l'offre, et aucune commande n'a été créée.", p.order && `La commande ${p.order.number} n'est pas supprimée.`].filter(Boolean).join("\n\n");
    if (!window.confirm(sure)) return;
    try { await api("delete", `/admin/preorders/${p.id}`, undefined, { params: { status: p.status } }); toast.success(`Précommande ${p.number} supprimée`); setOpen(null); }
    catch (e) { toast.error(apiError(e, "Suppression impossible")); }
    load(true);
  };
  const canDelete = can(me, "orders.delete");
  const total = data ? Object.values(data.counts).reduce((a, b) => a + b, 0) : 0;

  return (
    <div data-testid="admin-preorders">
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="N°, client, téléphone, article, réf, lien…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="admin-preorders-search" /></div>
        <select className="input orders-select" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Type de précommande" data-testid="admin-preorders-kind">
          <option value="">Tous les types</option>
          {Object.entries(PREORDER_KIND_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          {Object.entries(SITES).map(([k, l]) => <option key={k} value={`web:${k}`}>Devis · {l}</option>)}
        </select>
        <button className="icon-btn" onClick={() => load()} title="Actualiser" aria-label="Actualiser"><RefreshCw size={15} /></button>
        {can(me, "finance.view") && <button className="btn btn-ghost btn-sm" onClick={() => setPricing(true)} data-testid="admin-preorder-pricing"><Coins size={14} /> Tarifs des paniers</button>}
        <button className="btn btn-primary btn-sm" onClick={() => setAdding(true)} data-testid="admin-preorder-new"><Plus size={14} /> Nouvelle précommande</button>
      </div>
      <div className="pills mb-4">
        {["", ...Object.keys(PREORDER_STATUS_LABELS)].map((s) => (
          <button key={s} className={`pill ${status === s ? "active" : ""}`} onClick={() => setStatus(s)} data-testid={`admin-preorders-filter-${s || "all"}`}>
            {s ? PREORDER_STATUS_LABELS[s] : "Toutes"}{data && <span className="pill-count">{s ? data.counts[s] : total}</span>}
          </button>
        ))}
      </div>
      {!data && <div className="empty">Chargement…</div>}
      {data?.items.length === 0 && <div className="empty">Aucune précommande.</div>}
      <div className="grid gap-2">
        {data?.items.map((p) => (
          <div key={p.id} className="relative grid">
          <button className="panel text-left" style={{ padding: canDelete ? "14px 62px 14px 16px" : "14px 16px" }} onClick={() => setOpen(p)} data-testid={`admin-preorder-${p.number}`}>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="mono y" style={{ fontWeight: 700 }}>{p.number}</span>
              <PreorderStatus status={p.status} />
              <span className="tag-note admin">{p.kind === "web" && p.site && p.site !== "autre" ? `Panier ${SITES[p.site]}` : PREORDER_KIND_LABELS[p.kind]}</span>
              <StockNow p={p} />
              <span className="meta">{timeAgo(p.created_at)}</span>
              {p.offer && !OPEN.includes(p.status) && <span className="meta">{tnd(p.offer.total)} · réception le {fmtDate(p.offer.eta)}</span>}
              {OPEN.includes(p.status) && p.estimate?.total != null && <span className="meta">estimé {tnd(p.estimate.total)}</span>}
              {p.order && <span className="meta">Commande {p.order.number}</span>}
            </div>
            <div className="text-sm mt-1"><b>{p.customer.full_name}</b> · <span className="mono">{p.customer.phone}</span> · <span className="meta">{p.customer.city}</span></div>
            <div className="text-sm mt-1">{p.items.slice(0, 5).map((i) => `${i.name}${i.option ? ` · ${i.option}` : ""} × ${i.qty}`).join(", ")}{p.items.length > 5 && ` et ${p.items.length - 5} autre(s)`}</div>
          </button>
          {canDelete && <button type="button" className="icon-btn sm" style={{ position: "absolute", right: 14, top: 14 }} onClick={() => remove(p)} title="Supprimer définitivement" aria-label={`Supprimer la précommande ${p.number}`} data-testid={`admin-preorder-delete-${p.number}`}><Trash2 size={14} /></button>}
          </div>
        ))}
      </div>
      {pricing && <PreorderPricing onClose={closePricing} />}
      {adding && <NewPreorder onClose={() => setAdding(false)} onCreated={(doc) => { setAdding(false); updated(doc); }} />}
      {open && !ordering && <Detail key={open.id} preorder={open} onClose={() => setOpen(null)} onUpdated={updated} onOrder={setOrdering} onDelete={canDelete ? remove : null} />}
      {ordering && <NewOrder me={me} preorder={ordering} onClose={() => setOrdering(null)} onCreated={() => { setOrdering(null); setOpen(null); load(true); }} />}
    </div>
  );
}
