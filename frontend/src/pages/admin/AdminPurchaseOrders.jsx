import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowLeft, Banknote, FileSpreadsheet, FileText, Pencil, Plus, RefreshCw, Search, Trash2, X } from "lucide-react";
import { useAuthedApi, apiError, imgUrl, tnd, fmtDate, todayTn, STATUS_LABELS, PURCHASE_STATUS_LABELS, SALE_STATE_LABELS, OUTSIDE_SALE } from "@/lib/api";
import ClosingForm, { CashTag, canCash } from "@/pages/admin/ClosingForm";
import ImportProducts from "@/pages/admin/ImportProducts";
import ProductLink from "@/pages/admin/ProductLink";
import SortTh, { sorted } from "@/pages/admin/SortTh";
import { saveBlob } from "@/pages/admin/CreditDetail";
import Multi, { ClearFilters, choices, passes, query } from "@/pages/admin/Multi";

const URL = "/admin/purchase-orders";
const NO_ORDER = "none"; // the products that are in no purchase order

// What was cashed in (Finances > Clôtures) leaves the figures: [key, label, hint]
const BOOKS = [["open", "Pas encore encaissé", "Sans ce qui est déjà encaissé"], ["cashed", "Encaissé", "Seulement ce qui est déjà encaissé"], ["all", "Tout", "Depuis le début"]];
/** The products with the figures of the chosen book. */
const inBook = (lines, book) => (book === "all" ? lines : lines.filter((p) => (book === "open" ? !p.finished : p.cashed)).map((p) => ({ ...p, ...p[book] })));
const Books = ({ book, setBook }) => (
  <div className="pills mb-3">{BOOKS.map(([k, l, hint]) => <button key={k} className={`pill pill-sm ${book === k ? "active" : ""}`} onClick={() => setBook(k)} title={hint} data-testid={`purchase-book-${k}`}>{l}</button>)}</div>
);

const Stat = ({ k, v, hint }) => (
  <div className="stat" title={hint}><div className="k">{k}</div><div className="v po-v">{v}</div>{hint && <div className="meta mt-1">{hint}</div>}</div>
);

const Totals = ({ t }) => {
  const missing = [t.missing_cost && `${t.missing_cost} article(s) sans prix d'achat`, t.missing_sale_price && `${t.missing_sale_price} sans prix vendu`].filter(Boolean).join(" et ");
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mb-4" data-testid="purchase-totals">
      <Stat k="Total achat" v={tnd(t.purchase_total)} hint={`${t.articles} article(s) · ${t.units} pièce(s)`} />
      <Stat k="Achat des produits vendus" v={tnd(t.sold_cost)} hint={`prix d'achat de ${t.sold_units} pièce(s) vendue(s)`} />
      <Stat k="Vente des produits vendus" v={tnd(t.revenue)} hint={`dont livré : ${tnd(t.delivered_revenue)}`} />
      <Stat k="Bénéfice" v={tnd(t.profit)} hint={missing ? `${missing} non comptés` : t.sold_cost > 0 ? `ventes − achat des vendus · ${Math.round((t.profit / t.sold_cost) * 100)} % du prix d'achat` : "ventes − achat des vendus"} />
      <Stat k="Pièces vendues" v={`${t.sold_units} / ${t.units}`} hint={`${t.stock_units} en stock${t.pending_units ? ` · ${t.pending_units} en attente` : ""}`} />
      <Stat k="Articles vendus" v={t.vendu} hint={`${t.partiel} en partie · ${t.non_vendu} non vendu(s)`} />
    </div>
  );
};

/** Name of what a filter keeps, for the exports. */
const namesOf = (values, options) => values.map((v) => Object.fromEntries(options)[v] || v).join(", ");
/** Filters on the products themselves: the same in the list and in a purchase order. `lines`: every product, whatever is ticked. */
const ProductFilters = ({ lines, cats, f, pick }) => (
  <>
    <Multi label="Catégories" options={categoriesOf(lines, cats)} values={f.category} onChange={pick("category")} testid="purchase-filter-category" />
    <Multi label="Marques" options={choices(lines.map((p) => p.brand), "Sans marque")} values={f.brand} onChange={pick("brand")} testid="purchase-filter-brand" />
  </>
);
const categoriesOf = (lines, cats) => cats.filter((c) => lines.some((p) => p.category === c.slug)).map((c) => [c.slug, c.name]);
const inFilters = (p, f) => passes(f.category, p.category) && passes(f.brand, p.brand);

/** State of the products, several at once: the same buttons in the list and in a purchase order. `lines`: before this filter. */
const States = ({ lines, state, setState }) => (
  <div className="pills mb-3">
    {[["", "Tous"], ...Object.entries(SALE_STATE_LABELS)].map(([k, l]) => (
      <button key={k} className={`pill ${(k ? state.includes(k) : !state.length) ? "active" : ""}`} aria-pressed={k ? state.includes(k) : !state.length} onClick={() => setState(!k ? [] : state.includes(k) ? state.filter((x) => x !== k) : [...state, k])} data-testid={`purchase-state-${k || "all"}`}>{l}<span className="pill-count">{k ? lines.filter((p) => p.sale_state === k).length : lines.length}</span></button>
    ))}
  </div>
);

const NO_PRODUCT_FILTERS = { category: [], brand: [] };
const matches = (p, text) => `${p.name} ${p.sku} ${p.brand}`.toLowerCase().includes(text);
const toggled = (set, ids, on) => { const n = new Set(set); ids.forEach((x) => (on ? n.add(x) : n.delete(x))); return n; };

/** PDF and Excel of the products shown, or of the ones ticked. */
function ReportButtons({ ids, book, filters, name }) {
  const api = useAuthedApi();
  const [busy, setBusy] = useState("");
  const save = async (format) => {
    setBusy(format);
    try { saveBlob(await api("post", `${URL}/report`, { product_ids: ids, book, format, filters: filters.filter(Boolean).join(" · ").slice(0, 300) }, { responseType: "blob" }), `${name}-${todayTn()}.${format}`); }
    catch { toast.error("Export impossible, réessaie"); }
    setBusy("");
  };
  return [["pdf", "PDF", FileText], ["xlsx", "Excel", FileSpreadsheet]].map(([k, l, Icon]) => (
    <button key={k} type="button" className="btn btn-ghost btn-sm" disabled={!!busy || !ids.length} onClick={() => save(k)} title="Prix d'achat, ventes, bénéfice et état des produits affichés ou cochés" data-testid={`purchase-report-${k}`}><Icon size={13} /> {busy === k ? "Patiente…" : l}</button>
  ));
}

function OrderForm({ order, suppliers, onClose, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState({
    number: order?.reference || "",
    supplier: order?.supplier || "", supplier_phone: order?.supplier_phone || "", status: order?.status || "brouillon", note: order?.note || "",
  });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }));

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const po = await (order ? api("put", `${URL}/${order.id}`, f) : api("post", URL, f));
      toast.success(order ? "Bon de commande enregistré" : `Bon ${po.reference} créé`);
      onSaved(po);
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };

  return (
    <div className="modal">
      <form className="modal-box" onSubmit={save} data-testid="purchase-form">
        <div className="modal-head">
          <h3>{order ? order.reference : "Nouveau bon de commande"}</h3>
          <button type="button" onClick={onClose} title="Fermer"><X size={20} /></button>
        </div>
        <div style={{ padding: 22 }}>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Référence du bon</label>
              <input className="input" maxLength={60} required={!!order} placeholder="Automatique si vide (BC-date-numéro)" value={f.number} onChange={set("number")} data-testid="purchase-form-number" />
            </div>
            <div className="field"><label>Fournisseur</label>
              <input className="input" list="purchase-suppliers" maxLength={120} value={f.supplier} onChange={set("supplier")} data-testid="purchase-form-supplier" />
              <datalist id="purchase-suppliers">{suppliers.map((s) => <option key={s} value={s} />)}</datalist>
            </div>
            <div className="field"><label>Téléphone du fournisseur</label><input className="input" maxLength={40} value={f.supplier_phone} onChange={set("supplier_phone")} /></div>
            <div className="field"><label>État du bon</label>
              <select className="input" value={f.status} onChange={set("status")} data-testid="purchase-form-status">
                {Object.entries(PURCHASE_STATUS_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
          </div>
          <div className="field"><label>Note interne (absente du PDF et de l'Excel envoyés au fournisseur)</label><textarea className="input" rows={3} maxLength={2000} value={f.note} onChange={set("note")} data-testid="purchase-form-note" /></div>
          <button className="btn btn-primary w-full" disabled={busy} data-testid="purchase-form-submit">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}

/** Picks products of the catalogue and puts them in the purchase order. */
function AddProducts({ order, cats, onClose, onSaved }) {
  const api = useAuthedApi();
  const [q, setQ] = useState("");
  const [onlyFree, setOnlyFree] = useState(true);
  const [f, setF] = useState(NO_PRODUCT_FILTERS);
  const [sort, setSort] = useState("");
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      api("get", "/admin/products", undefined, { params: query({ ...f, sort, q: q.trim(), purchase_order: onlyFree ? NO_ORDER : "", page_size: 100 }) })
        .then((r) => live && setData(r)).catch((e) => live && toast.error(apiError(e)));
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [api, q, onlyFree, f, sort]);
  const pick = (k) => (v) => setF((s) => ({ ...s, [k]: v }));
  const th = { sort, onSort: setSort };

  const items = (data?.items || []).filter((p) => p.purchase_order_id !== order.id);
  const all = items.length > 0 && items.every((p) => picked.has(p.id));
  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const toggleAll = () => setPicked((s) => { const n = new Set(s); items.forEach((p) => (all ? n.delete(p.id) : n.add(p.id))); return n; });

  const save = async () => {
    setBusy(true);
    try {
      const po = await api("post", `${URL}/${order.id}/products`, { ids: [...picked] });
      toast.success(`${po.assigned} produit(s) ajouté(s) au bon`);
      onSaved(po);
    } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };

  return (
    <div className="modal">
      <div className="modal-box modal-wide" data-testid="purchase-add-products">
        <div className="modal-head"><h3>Ajouter des produits</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <div className="orders-toolbar">
            <div className="search orders-search"><Search size={15} /><input autoFocus placeholder="Nom, référence, marque…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="purchase-add-search" /></div>
            <Multi label="Catégories" options={cats.map((c) => [c.slug, c.name])} values={f.category} onChange={pick("category")} testid="purchase-add-category" />
            <Multi label="Marques" options={choices(data?.choices?.brands || [])} values={f.brand} onChange={pick("brand")} testid="purchase-add-brand" />
            <ClearFilters on={q || sort || f.category.length || f.brand.length} onClear={() => { setQ(""); setSort(""); setF(NO_PRODUCT_FILTERS); }} testid="purchase-add-clear" />
            <label className="check"><input type="checkbox" checked={onlyFree} onChange={(e) => setOnlyFree(e.target.checked)} /> Seulement les produits sans bon</label>
          </div>
          <label className="check mb-2"><input type="checkbox" checked={all} onChange={toggleAll} /> {picked.size ? `${picked.size} sélectionné(s)` : "Tout sélectionner"}</label>
          <div className="panel overflow-auto mb-4" style={{ padding: 0, maxHeight: 380 }}>
            <table className="table"><thead><tr><th></th><th></th><SortTh k="name" {...th}>Produit</SortTh><SortTh k="price" number {...th}>Prix</SortTh><SortTh k="stock" number {...th}>Stock</SortTh></tr></thead><tbody>
              {items.map((p) => (
                <tr key={p.id} onClick={() => toggle(p.id)} style={{ cursor: "pointer" }}>
                  <td><input type="checkbox" className="order-check" checked={picked.has(p.id)} onChange={() => toggle(p.id)} onClick={(e) => e.stopPropagation()} aria-label={`Sélectionner ${p.name}`} /></td>
                  <td><img src={imgUrl(p.images?.[0])} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" /></td>
                  <td><ProductLink id={p.id}>{p.name}</ProductLink><div className="meta">{[p.sku, p.purchase_order_ref && `actuellement dans ${p.purchase_order_ref}`].filter(Boolean).join(" · ")}</div></td>
                  <td className="mono whitespace-nowrap">{tnd(p.price)}</td>
                  <td className="meta whitespace-nowrap">{p.stock} en stock</td>
                </tr>
              ))}
              {data && !items.length && <tr><td colSpan={5} className="meta text-center" style={{ padding: 24 }}>Aucun produit</td></tr>}
            </tbody></table>
          </div>
          {data?.total > data?.items.length && <div className="meta mb-3">{data.items.length} produits affichés sur {data.total} : précise la recherche pour trouver les autres.</div>}
          <button className="btn btn-primary w-full" disabled={busy || !picked.size} onClick={save} data-testid="purchase-add-submit">{busy ? "Patiente…" : `Ajouter ${picked.size} produit(s)`}</button>
        </div>
      </div>
    </div>
  );
}

/** Purchase price and quantity, saved when leaving the field. */
function CostCells({ line, onSave }) {
  const [cost, setCost] = useState(line.purchase_price ?? "");
  const [qty, setQty] = useState(line.purchase_qty);
  useEffect(() => { setCost(line.purchase_price ?? ""); setQty(line.purchase_qty); }, [line.purchase_price, line.purchase_qty]);
  const save = () => {
    if (qty === "") return setQty(line.purchase_qty);
    const body = { purchase_price: cost === "" ? null : Number(cost), purchase_qty: Number(qty) };
    if (body.purchase_price !== line.purchase_price || body.purchase_qty !== line.purchase_qty) onSave(line, body);
    return undefined;
  };
  const onKeyDown = (e) => { if (e.key === "Enter") e.target.blur(); };
  return (
    <>
      <td><input className="input po-input" type="number" min="0" step="0.001" placeholder="—" value={cost} onChange={(e) => setCost(e.target.value)} onBlur={save} onKeyDown={onKeyDown} aria-label={`Prix d'achat de ${line.name}`} data-testid={`purchase-cost-${line.id}`} /></td>
      <td><input className="input po-input po-qty" type="number" min="0" step="1" value={qty} onChange={(e) => setQty(e.target.value)} onBlur={save} onKeyDown={onKeyDown} aria-label={`Quantité achetée de ${line.name}`} data-testid={`purchase-qty-${line.id}`} /></td>
    </>
  );
}

/** Selling price on the shop. Unlike the purchase price it cannot be emptied. */
function PriceCell({ line, onSave }) {
  const [price, setPrice] = useState(line.price ?? "");
  useEffect(() => setPrice(line.price ?? ""), [line.price]);
  const save = async () => {
    const n = Number(price);
    if (!(n > 0)) return setPrice(line.price ?? "");
    if (n !== line.price && !(await onSave(line, { purchase_price: line.purchase_price, purchase_qty: line.purchase_qty, price: n }))) setPrice(line.price ?? "");
    return undefined;
  };
  return <td><input className="input po-input" type="number" min="0.001" step="0.001" value={price} onChange={(e) => setPrice(e.target.value)} onBlur={save} onKeyDown={(e) => { if (e.key === "Enter") e.target.blur(); }}
    title="Prix affiché sur la boutique. Les commandes déjà passées gardent leur prix." aria-label={`Prix de vente de ${line.name}`} data-testid={`purchase-price-${line.id}`} /></td>;
}

/** Turnover of a product. What the orders of the site brought in is what the clients paid; only the units sold outside the site can be corrected. */
function RevenueCell({ line, shown, onSave }) {
  const outside = line.sales.find((s) => s.status === OUTSIDE_SALE);
  const known = line.missing_sale_price ? "" : line.revenue;
  const [revenue, setRevenue] = useState(known);
  useEffect(() => setRevenue(known), [known]);
  if (!outside || line.cashed) {
    return <td className="mono whitespace-nowrap" title={line.cashed ? "Déjà encaissé en partie : annule la clôture pour corriger" : outside || !line.sold_qty ? undefined : "Montant payé par les clients. Pour le changer, fais une remise dans la commande."}>{tnd(shown)}</td>;
  }
  const save = async () => {
    if (revenue === "" || !(Number(revenue) >= 0)) return setRevenue(known);
    if (Number(revenue) !== known && !(await onSave(line, { purchase_price: line.purchase_price, purchase_qty: line.purchase_qty, revenue: Number(revenue) }))) setRevenue(known);
    return undefined;
  };
  return <td><input className="input po-input" type="number" min="0" step="0.001" placeholder="Inconnu" value={revenue} onChange={(e) => setRevenue(e.target.value)} onBlur={save} onKeyDown={(e) => { if (e.key === "Enter") e.target.blur(); }}
    title={`Total reçu, dont ${outside.qty} pièce(s) vendue(s) hors site`} aria-label={`Chiffre de ${line.name}`} data-testid={`purchase-revenue-${line.id}`} /></td>;
}

const Sales = ({ sales }) => (sales.length === 0 ? <span className="meta">Aucune vente</span> : sales.map((s, i) => (s.status === OUTSIDE_SALE ? (
  <div key={OUTSIDE_SALE} className="po-sale"><span className="mono">{s.qty} × {s.price == null ? "prix inconnu" : tnd(s.price)}</span> <span className="status livree">Hors site</span>{s.cashed > 0 && <span className="meta"> · {s.cashed} encaissé(s)</span>}</div>
) : (
  <div key={`${s.order_id}-${i}`} className="po-sale">
    <b>{s.client || "Client"}</b> <span className="meta">{[s.phone, s.number, fmtDate(s.date), s.option].filter(Boolean).join(" · ")}</span>
    <div><span className="mono">{s.qty} × {tnd(s.price)}</span> <span className={`status ${s.status}`}>{STATUS_LABELS[s.status]}</span>{s.returned > 0 && <span className="meta"> · {s.returned} retourné(s)</span>}{s.cashed > 0 && <span className="meta"> · {s.cashed} encaissé(s)</span>}</div>
  </div>
))));

/** The figures of these lines of a purchase order: same rules as `totals` in backend/purchases.py. */
const lineTotals = (lines) => {
  const add = (key) => Math.round(lines.reduce((n, p) => n + (p[key] || 0), 0) * 1000) / 1000;
  const count = (test) => lines.filter(test).length;
  return {
    articles: lines.length, units: add("purchase_qty"), purchase_total: add("purchase_total"), sold_units: add("sold_qty"), sold_cost: add("sold_cost"), pending_units: add("pending_qty"), stock_units: add("stock"),
    revenue: add("revenue"), delivered_revenue: add("delivered_revenue"), profit: add("profit"),
    missing_cost: count((p) => p.purchase_price == null), missing_sale_price: count((p) => p.missing_sale_price),
    ...Object.fromEntries(Object.keys(SALE_STATE_LABELS).map((k) => [k, count((p) => p.sale_state === k)])),
  };
};

function Detail({ id, suppliers, cats, onBack, book, setBook }) {
  const api = useAuthedApi();
  const [po, setPo] = useState(null);
  const [state, setState] = useState([]);
  const [f, setF] = useState(NO_PRODUCT_FILTERS);
  const [sort, setSort] = useState("");
  const [q, setQ] = useState("");
  const [modal, setModal] = useState("");
  const [exporting, setExporting] = useState("");
  const [picked, setPicked] = useState(new Set());
  const real = id !== NO_ORDER;

  const load = useCallback(async () => {
    try { setPo(await api("get", `${URL}/${id}`)); } catch (e) { toast.error(apiError(e)); onBack(); }
  }, [api, id, onBack]);
  useEffect(() => { load(); }, [load]);

  if (!po) return <div className="meta">Chargement…</div>;
  const done = (fresh) => { setModal(""); setPo(fresh); };

  const saveLine = async (line, body) => {
    try { setPo(await api("patch", `${URL}/${id}/products/${line.id}`, body)); toast.success(body.price ? "Prix de vente enregistré, visible sur la boutique" : body.revenue !== undefined ? "Chiffre enregistré" : "Achat enregistré"); return true; }
    catch (e) { toast.error(apiError(e)); load(); return false; }
  };
  const detach = async (line) => {
    if (!window.confirm(`Retirer « ${line.name} » de ce bon ? Le produit reste au catalogue.`)) return;
    try { setPo(await api("post", `${URL}/${id}/products/remove`, { ids: [line.id] })); } catch (e) { toast.error(apiError(e)); }
  };
  const remove = async () => {
    if (!window.confirm(`Supprimer le bon ${po.reference} ? Ses ${po.totals.articles} produit(s) restent au catalogue, sans bon de commande.`)) return;
    try { await api("delete", `${URL}/${id}`); toast.success("Bon de commande supprimé"); onBack(); } catch (e) { toast.error(apiError(e)); }
  };
  const exportFile = async (format) => {
    setExporting(format);
    try {
      const url = window.URL.createObjectURL(await api("get", `${URL}/${id}/export`, undefined, { params: { format }, responseType: "blob" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${po.reference}.${format}`;
      a.click();
      setTimeout(() => window.URL.revokeObjectURL(url), 60000);
    } catch { toast.error("Export impossible, réessaie"); }
    setExporting("");
  };
  const lines = inBook(po.products, book);
  const text = q.trim().toLowerCase();
  const found = lines.filter((p) => (!text || matches(p, text)) && inFilters(p, f));
  const pick = (k) => (v) => setF((s) => ({ ...s, [k]: v }));
  // The quantity shown is the one bought, even when a part of it was cashed in
  const bought = Object.fromEntries(po.products.map((p) => [p.id, p.purchase_qty]));
  const sortValue = (p, k) => (k === "purchase_qty" ? bought[p.id] : k === "state" ? Object.keys(SALE_STATE_LABELS).indexOf(p.sale_state) : k === "purchase_total" && p.purchase_price == null ? null : p[k]);
  const shown = sorted(found.filter((p) => passes(state, p.sale_state)), sort, sortValue);
  const th = { sort, onSort: setSort };
  const cashable = shown.filter(canCash);
  const chosen = sorted(lines.filter((p) => picked.has(p.id)), sort, sortValue); // kept when another state is chosen
  const counted = chosen.length ? chosen : shown; // what the figures and the exports are about
  const toCash = chosen.filter(canCash);
  const all = shown.length > 0 && shown.every((p) => picked.has(p.id));
  const toggle = (ids, on) => setPicked((s) => toggled(s, ids, on));
  const sum = (key) => toCash.reduce((n, p) => n + p.ready[key], 0);

  return (
    <div data-testid="purchase-detail">
      <div className="flex justify-between items-start mb-5 flex-wrap gap-3">
        <div>
          <button className="btn btn-ghost btn-sm mb-3" onClick={onBack} data-testid="purchase-back"><ArrowLeft size={14} /> Tous les bons</button>
          <div className="mono" style={{ fontSize: 20 }} data-testid="purchase-reference">{po.reference} {real && <span className={`status po-${po.status}`}>{PURCHASE_STATUS_LABELS[po.status]}</span>}
            {real && <button className="icon-btn sm" style={{ marginLeft: 8 }} onClick={() => setModal("edit")} title="Renommer le bon" data-testid="purchase-rename"><Pencil size={13} /></button>}</div>
          {real && <div className="meta mt-1">{[fmtDate(po.date), po.supplier || "Fournisseur non précisé", po.supplier_phone].filter(Boolean).join(" · ")}</div>}
          {po.note && <div className="meta mt-1" style={{ whiteSpace: "pre-line" }} data-testid="purchase-note">Note : {po.note}</div>}
          {real && !po.note && <button className="meta underline mt-1" onClick={() => setModal("edit")} data-testid="purchase-add-note">Ajouter une note</button>}
        </div>
        {real && (
          <div className="flex gap-2 flex-wrap">
            <button className="btn btn-primary btn-sm" onClick={() => setModal("add")} data-testid="purchase-add-button"><Plus size={14} /> Ajouter des produits</button>
            <button className="btn btn-ghost btn-sm" disabled={!!exporting} onClick={() => exportFile("pdf")} title="Bon à envoyer au fournisseur, sans les ventes ni le bénéfice" data-testid="purchase-export-pdf"><FileText size={13} /> {exporting === "pdf" ? "Patiente…" : "PDF fournisseur"}</button>
            <button className="btn btn-ghost btn-sm" disabled={!!exporting} onClick={() => exportFile("xlsx")} title="Bon à envoyer au fournisseur, sans les ventes ni le bénéfice" data-testid="purchase-export-xlsx"><FileSpreadsheet size={13} /> {exporting === "xlsx" ? "Patiente…" : "Excel fournisseur"}</button>
            <button className="btn btn-ghost btn-sm" onClick={() => setModal("edit")} data-testid="purchase-edit-button"><Pencil size={13} /> Modifier</button>
            <button className="btn btn-ghost btn-sm" onClick={remove} data-testid="purchase-delete-button"><Trash2 size={13} /> Supprimer</button>
          </div>
        )}
      </div>
      <Books book={book} setBook={setBook} />
      <Totals t={lineTotals(counted)} />
      {(chosen.length > 0 || shown.length < lines.length) && <p className="meta mb-3" data-testid="purchase-detail-filtered">Chiffres des {counted.length} produit(s) {chosen.length ? "coché(s)" : "affiché(s)"} sur {lines.length}.</p>}
      <States lines={found} state={state} setState={setState} />
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Un produit : nom, référence, marque…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="purchase-detail-search" /></div>
        <ProductFilters lines={po.products} cats={cats} f={f} pick={pick} />
        <ClearFilters on={q || sort || state.length || f.category.length || f.brand.length} onClear={() => { setQ(""); setSort(""); setState([]); setF(NO_PRODUCT_FILTERS); }} testid="purchase-detail-clear" />
        <ReportButtons ids={counted.map((p) => p.id)} book={book} name={po.reference} filters={[namesOf(state, Object.entries(SALE_STATE_LABELS)), namesOf(f.category, categoriesOf(po.products, cats)), namesOf(f.brand, [["", "Sans marque"]]), q.trim() && `« ${q.trim()} »`, chosen.length > 0 && `${chosen.length} produit(s) coché(s)`]} />
      </div>
      <div className="orders-bar" data-testid="purchase-cash-bar">
        <label className="check"><input type="checkbox" checked={all} disabled={!shown.length} onChange={() => toggle(shown.map((p) => p.id), !all)} data-testid="purchase-pick-all" />
          {!chosen.length ? "Tout cocher" : toCash.length ? `${chosen.length} coché(s) · à encaisser : ${sum("qty")} pièce(s) livrée(s) · ${tnd(sum("amount"))} · bénéfice ${tnd(sum("profit"))}` : `${chosen.length} coché(s) · rien à encaisser`}</label>
        <div className="flex gap-2 flex-wrap">
          {cashable.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPicked(new Set(cashable.map((p) => p.id)))} data-testid="purchase-cash-all">Cocher les vendus à encaisser ({cashable.length})</button>}
          {chosen.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPicked(new Set())}>Tout décocher</button>}
          {toCash.length > 0 && <button type="button" className="btn btn-primary btn-sm" onClick={() => setModal("cash")} data-testid="purchase-cash"><Banknote size={14} /> Encaisser</button>}
        </div>
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><th></th><SortTh k="name" {...th}>Produit</SortTh>{real && <><SortTh k="purchase_price" number {...th}>Prix d'achat (DT)</SortTh><SortTh k="purchase_qty" number {...th}>Qté achetée</SortTh><SortTh k="purchase_total" number {...th}>Total achat</SortTh></>}<SortTh k="price" number {...th}>Prix de vente (DT)</SortTh><SortTh k="state" {...th}>État</SortTh><SortTh k="sold_qty" number {...th}>Ventes et clients</SortTh><SortTh k="revenue" number {...th}>Chiffre (DT)</SortTh><SortTh k="profit" number {...th}>Bénéfice</SortTh>{real && <th></th>}</tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.id} data-testid={`purchase-line-${p.id}`}>
                <td><input type="checkbox" className="order-check" checked={picked.has(p.id)} onChange={(e) => toggle([p.id], e.target.checked)} aria-label={`Cocher ${p.name}`}
                  title={canCash(p) ? "À encaisser" : p.blocked && p.sold_qty ? `Impossible d'encaisser : ${p.blocked}` : p.ready.unpaid ? "Impossible d'encaisser : le client n'a pas tout payé" : "Rien à encaisser"} data-testid={`purchase-pick-${p.id}`} /></td>
                <td>{p.image && <ProductLink id={p.id} onSaved={load}><img src={imgUrl(p.image)} alt="" className="w-14 h-14 object-cover rounded-sm bg-white" /></ProductLink>}</td>
                <td><div className="brand">{p.brand}</div><ProductLink id={p.id} onSaved={load}>{p.name}</ProductLink><div className="meta">{p.sku}</div></td>
                {real && <><CostCells line={po.products.find((x) => x.id === p.id)} onSave={saveLine} /><td className="mono whitespace-nowrap">{p.purchase_price == null ? "—" : tnd(p.purchase_total)}</td></>}
                {real ? <PriceCell line={po.products.find((x) => x.id === p.id)} onSave={saveLine} /> : <td className="mono whitespace-nowrap">{tnd(p.price)}</td>}
                <td><span className={`status sale-${p.sale_state}`}>{SALE_STATE_LABELS[p.sale_state]}</span><div className="meta mt-1 whitespace-nowrap">{p.sold_qty} vendu(s) · {p.stock} en stock</div><CashTag p={p} /></td>
                <td style={{ minWidth: 230 }}><Sales sales={p.sales.filter((s) => book === "all" || (book === "cashed" ? s.cashed > 0 : !s.cashed || s.cashed < s.sold))} /></td>
                {real ? <RevenueCell line={po.products.find((x) => x.id === p.id)} shown={p.revenue} onSave={saveLine} /> : <td className="mono whitespace-nowrap">{tnd(p.revenue)}</td>}
                <td className="mono whitespace-nowrap">{p.profit == null ? <span title={p.purchase_price == null ? "Prix d'achat manquant" : "Prix vendu manquant"}>—</span> : tnd(p.profit)}</td>
                {real && <td><button className="icon-btn sm" onClick={() => detach(p)} title="Retirer du bon" data-testid={`purchase-detach-${p.id}`}><X size={14} /></button></td>}
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={12} className="meta text-center" style={{ padding: 24 }}>Aucun produit</td></tr>}
          </tbody>
        </table>
      </div>
      {modal === "edit" && <OrderForm order={po} suppliers={suppliers} onClose={() => setModal("")} onSaved={done} />}
      {modal === "cash" && <ClosingForm ids={toCash.map((p) => p.id)} onClose={() => setModal("")} onSaved={() => { setModal(""); setPicked(new Set()); load(); }} />}
      {modal === "add" && <AddProducts order={po} cats={cats} onClose={() => setModal("")} onSaved={done} />}
    </div>
  );
}

/** Supplier purchase orders: list with figures, then the detail of one (`openId`, kept by the parent). */
export default function AdminPurchaseOrders({ openId, setOpenId }) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [supplier, setSupplier] = useState([]);
  const [status, setStatus] = useState([]);
  const [f, setF] = useState(NO_PRODUCT_FILTERS);
  const [book, setBook] = useState("open");
  const [state, setState] = useState([]);
  const [sort, setSort] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [picked, setPicked] = useState(new Set()); // purchase orders
  const [cashing, setCashing] = useState(false);
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const [cats, setCats] = useState([]);
  const back = useCallback(() => setOpenId(null), [setOpenId]);

  const load = useCallback(async () => {
    try { setData(await api("get", URL)); } catch (e) { toast.error(apiError(e)); }
  }, [api]);
  useEffect(() => { if (!openId) load(); }, [load, openId]);
  useEffect(() => { api("get", "/categories").then(setCats).catch((e) => toast.error(apiError(e))); }, [api]);

  if (openId) return <Detail key={openId} id={openId} suppliers={data?.suppliers || []} cats={cats} onBack={back} book={book} setBook={setBook} />;
  if (!data) return <div className="meta">Chargement…</div>;
  const text = q.trim().toLowerCase();
  // Each purchase order with the products the filters keep: searching a product shows its orders, with this product alone
  const kept = data.items.filter((o) => passes(supplier, o.supplier) && passes(status, o.status) && (!from || o.date >= from) && (!to || o.date.slice(0, 10) <= to)).map((o) => {
    const lines = inBook(o.lines, book);
    const named = !text || `${o.reference} ${o.supplier} ${o.note}`.toLowerCase().includes(text);
    return { ...o, named, lines: lines.filter((p) => (named || matches(p, text)) && inFilters(p, f)) };
  }).filter((o) => o.lines.length || (o.named && !f.category.length && !f.brand.length && book !== "cashed" && !o.totals.articles)); // a new order has no product yet
  const shown = sorted((state.length ? kept.map((o) => ({ ...o, lines: o.lines.filter((p) => state.includes(p.sale_state)) })).filter((o) => o.lines.length) : kept).map((o) => ({ ...o, figures: lineTotals(o.lines) })), sort, (o, k) => (k === "date" ? `${o.date}${o.created_at}` : k === "status" ? Object.keys(PURCHASE_STATUS_LABELS).indexOf(o.status) : ["reference", "supplier"].includes(k) ? o[k] : o.figures[k]));
  const th = { sort, onSort: setSort };
  const chosen = shown.filter((o) => picked.has(o.id));
  const counted = (chosen.length ? chosen : shown).flatMap((o) => o.lines);
  const toCash = chosen.flatMap((o) => o.lines).filter(canCash);
  const all = shown.length > 0 && chosen.length === shown.length;
  const filtered = text || supplier.length || status.length || state.length || f.category.length || f.brand.length || from || to;
  const clear = () => { setQ(""); setSupplier([]); setStatus([]); setState([]); setF(NO_PRODUCT_FILTERS); setFrom(""); setTo(""); setSort(""); };
  const pick = (k) => (v) => setF((s) => ({ ...s, [k]: v }));
  const everyLine = data.items.flatMap((o) => o.lines);
  const sum = (key) => toCash.reduce((n, p) => n + p.ready[key], 0);

  return (
    <div data-testid="admin-purchase-orders">
      <Books book={book} setBook={setBook} />
      <Totals t={lineTotals(counted)} />
      {(chosen.length > 0 || shown.length < data.items.length || filtered) && <p className="meta mb-3" data-testid="purchase-filtered">Chiffres de {counted.length} produit(s), dans {chosen.length || shown.length} bon(s) {chosen.length ? "coché(s)" : "affiché(s)"} sur {data.items.length}.</p>}
      <States lines={kept.flatMap((o) => o.lines)} state={state} setState={setState} />
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Référence, fournisseur, note, produit…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="purchase-search" /></div>
        <Multi label="Fournisseurs" options={choices(data.items.map((o) => o.supplier), "Non précisé")} values={supplier} onChange={setSupplier} testid="purchase-filter-supplier" />
        <Multi label="États du bon" options={Object.entries(PURCHASE_STATUS_LABELS)} values={status} onChange={setStatus} testid="purchase-filter-status" />
        <ProductFilters lines={everyLine} cats={cats} f={f} pick={pick} />
        <input className="input orders-select" type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} aria-label="Bons du" title="Bons du" data-testid="purchase-from" />
        <input className="input orders-select" type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} aria-label="Bons au" title="Bons au" data-testid="purchase-to" />
        <ClearFilters on={filtered || sort} onClear={clear} testid="purchase-clear" />
        <button className="icon-btn" onClick={load} title="Actualiser"><RefreshCw size={15} /></button>
        <button className="btn btn-primary btn-sm" onClick={() => setCreating(true)} data-testid="purchase-new"><Plus size={14} /> Nouveau bon</button>
        <button className="btn btn-ghost btn-sm" onClick={() => setImporting(true)} title="Créer un nouveau bon avec les produits d'un fichier Excel" data-testid="purchase-import"><FileSpreadsheet size={14} /> Importer Excel</button>
      </div>
      <div className="orders-bar" data-testid="purchase-list-bar">
        <label className="check"><input type="checkbox" checked={all} disabled={!shown.length} onChange={() => setPicked(all ? new Set() : new Set(shown.map((o) => o.id)))} data-testid="purchase-list-all" />
          {!chosen.length ? "Tout cocher" : toCash.length ? `${chosen.length} bon(s) · à encaisser : ${sum("qty")} pièce(s) livrée(s) · ${tnd(sum("amount"))} · bénéfice ${tnd(sum("profit"))}` : `${chosen.length} bon(s) · rien à encaisser`}</label>
        <div className="flex gap-2 flex-wrap">
          <ReportButtons ids={counted.map((p) => p.id)} book={book} name="bons-de-commande" filters={[namesOf(supplier, [["", "Fournisseur non précisé"]]), namesOf(status, Object.entries(PURCHASE_STATUS_LABELS)), namesOf(state, Object.entries(SALE_STATE_LABELS)), namesOf(f.category, categoriesOf(everyLine, cats)), namesOf(f.brand, [["", "Sans marque"]]), from && `du ${fmtDate(from)}`, to && `au ${fmtDate(to)}`, q.trim() && `« ${q.trim()} »`, chosen.length > 0 && `${chosen.length} bon(s) coché(s)`]} />
          {toCash.length > 0 && <button type="button" className="btn btn-primary btn-sm" onClick={() => setCashing(true)} data-testid="purchase-list-cash"><Banknote size={14} /> Encaisser</button>}
        </div>
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><SortTh k="reference" {...th}>Référence</SortTh><SortTh k="date" number {...th}>Date</SortTh><SortTh k="supplier" {...th}>Fournisseur</SortTh><SortTh k="status" {...th}>État</SortTh><SortTh k="articles" number {...th}>Articles</SortTh><SortTh k="purchase_total" number {...th}>Total achat</SortTh><SortTh k="sold_units" number {...th}>Vendu</SortTh><SortTh k="sold_cost" number {...th}>Achat des vendus</SortTh><SortTh k="revenue" number {...th}>Vente des vendus</SortTh><SortTh k="profit" number {...th}>Bénéfice</SortTh></tr></thead>
          <tbody>
            {shown.map((o) => (
              <tr key={o.id} data-testid={`purchase-row-${o.id}`}>
                <td><input type="checkbox" className="order-check" checked={picked.has(o.id)} onChange={(e) => setPicked((x) => toggled(x, [o.id], e.target.checked))} aria-label={`Cocher ${o.reference}`} data-testid={`purchase-tick-${o.id}`} /></td>
                <td className="whitespace-nowrap"><button className="mono y underline" onClick={() => setOpenId(o.id)}>{o.reference}</button>{o.source === "import" && <div className="meta">import Excel</div>}
                  {o.note && <div className="meta" style={{ maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis" }} title={o.note}>{o.note}</div>}</td>
                <td className="mono whitespace-nowrap">{fmtDate(o.date)}</td>
                <td>{o.supplier || <span className="meta">Non précisé</span>}{o.supplier_phone && <div className="meta">{o.supplier_phone}</div>}</td>
                <td><span className={`status po-${o.status}`}>{PURCHASE_STATUS_LABELS[o.status]}</span>{o.lines.some((p) => p.ready.count > 0 && !p.blocked) && <div className="mt-1"><span className="status sale-partiel">À encaisser</span></div>}</td>
                <td className="mono">{o.figures.articles}<div className="meta">{o.figures.units} pièce(s)</div></td>
                <td className="mono whitespace-nowrap">{tnd(o.figures.purchase_total)}{o.figures.missing_cost > 0 && <div className="meta">{o.figures.missing_cost} prix manquant(s)</div>}</td>
                <td className="mono whitespace-nowrap">{o.figures.sold_units} / {o.figures.units}</td>
                <td className="mono whitespace-nowrap">{tnd(o.figures.sold_cost)}</td>
                <td className="mono whitespace-nowrap">{tnd(o.figures.revenue)}</td>
                <td className="mono whitespace-nowrap">{tnd(o.figures.profit)}</td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={11} className="meta text-center" style={{ padding: 24 }}>{data.items.length ? "Aucun bon ne correspond aux filtres" : "Aucun bon de commande : crées-en un, ou importe un fichier Excel."}</td></tr>}
          </tbody>
        </table>
      </div>
      {data.unassigned > 0 && (
        <button className="btn btn-ghost btn-sm mt-4" style={{ whiteSpace: "normal" }} onClick={() => setOpenId(NO_ORDER)} data-testid="purchase-unassigned">{data.unassigned} produit(s) sans bon de commande : voir leurs ventes</button>
      )}
      {cashing && <ClosingForm ids={toCash.map((p) => p.id)} onClose={() => setCashing(false)} onSaved={() => { setCashing(false); setPicked(new Set()); load(); }} />}
      {creating && <OrderForm suppliers={data.suppliers} onClose={() => setCreating(false)} onSaved={(po) => { setCreating(false); setOpenId(po.id); }} />}
      {importing && <ImportProducts newOrderOnly cats={cats} onClose={() => setImporting(false)} onSaved={(res) => { setImporting(false); if (res.purchase_order) setOpenId(res.purchase_order.id); else load(); }} />}
    </div>
  );
}
