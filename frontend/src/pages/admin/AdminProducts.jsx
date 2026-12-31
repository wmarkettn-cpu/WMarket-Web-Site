import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import {
  Plus, Pencil, Trash2, FileSpreadsheet, Copy, Search, X, Eye, EyeOff, Archive, ArchiveRestore,
  ChevronLeft, ChevronRight, RefreshCw, AlertTriangle,
} from "lucide-react";
import { API, useAuthedApi, apiError, imgUrl, tnd, fmtDate, fmtDateTime, todayTn, PRODUCT_STATUS_LABELS, SALE_STATE_LABELS } from "@/lib/api";
import ProductForm from "@/pages/admin/ProductForm";
import ImportProducts from "@/pages/admin/ImportProducts";
import { productRef } from "@/pages/admin/orderUtils";
import ProductLink from "@/pages/admin/ProductLink";

const NO_FILTERS = { q: "", category: "", subcategory: "", status: "", stock: "", promo: "", purchase_order: "", sort: "new" };
const STATUS_TABS = [["", "Catalogue"], ["active", "Actifs"], ["inactive", "Inactifs"], ["archived", "Archivés"]];
const PAGE_SIZES = [25, 50, 100];
const errMsg = (e) => apiError(e);

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

const PriceCell = ({ p }) => {
  if (p.promo_active) {
    return (
      <>
        <div className="mono y">{tnd(p.promo_price)}</div>
        <div className="meta"><s>{tnd(p.price)}</s> <span className="promo-tag" title={p.promo_end ? `Jusqu'au ${fmtDate(p.promo_end)}` : "Sans date de fin"}>Promo{p.promo_end ? ` → ${fmtDate(p.promo_end).slice(0, 5)}` : ""}</span></div>
      </>
    );
  }
  return (
    <>
      <div className="mono">{tnd(p.price)}</div>
      {p.promo_price != null && (
        <div className="meta" title={`Promo à ${tnd(p.promo_price)}`}>
          {p.promo_start && p.promo_start > todayTn() ? `Promo le ${fmtDate(p.promo_start).slice(0, 5)}` : "Promo terminée"}
        </div>
      )}
    </>
  );
};

const StockCell = ({ p }) => (
  <div title={`Seuil d'alerte : ${p.low_stock_threshold}`}>
    <span className="mono">{p.stock}</span>
    {p.out_of_stock && <span className="stock-tag out">Épuisé</span>}
    {p.low_stock && <span className="stock-tag low">Faible</span>}
  </div>
);

/** Every product the filters keep, not only those of the page; the money leaves out what was cashed in. Money made needs finance.view: `revenue` is then missing. */
const Figures = ({ s }) => (
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4" data-testid="admin-products-stats">
    {[["Pièces en stock", s.stock_units, `${s.articles} produit(s) · ${tnd(s.sale_value)} au prix de vente`],
      ["Total vendu", `${s.sold_units} pièce(s)`, `${s.vendu} produit(s) vendu(s) · ${s.partiel} en partie · ${s.non_vendu} non vendu(s)`],
      ...(s.revenue === undefined ? [] : [["Chiffre d'affaires", tnd(s.revenue), s.cashed.sold_units ? `sans les ${s.cashed.sold_units} pièce(s) déjà encaissée(s) : ${tnd(s.cashed.revenue)}` : `dont livré : ${tnd(s.delivered_revenue)}`],
        ["Bénéfice", tnd(s.profit), s.missing_cost ? `${s.missing_cost} produit(s) sans prix d'achat non compté(s)` : `stock : ${tnd(s.cost_value)} au prix d'achat`]])].map(([k, v, hint]) => (
      <div className="stat" key={k}><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{hint}</div></div>
    ))}
  </div>
);

function Pager({ data, page, setPage, pageSize, setPageSize }) {
  if (!data) return null;
  const from = data.total ? (page - 1) * pageSize + 1 : 0;
  const to = Math.min(page * pageSize, data.total);
  return (
    <div className="pager" data-testid="admin-products-pager">
      <span className="meta">{from}–{to} sur {data.total}</span>
      <div className="flex items-center gap-2">
        <select className="input orders-select" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} aria-label="Produits par page">
          {PAGE_SIZES.map((n) => <option key={n} value={n}>{n} / page</option>)}
        </select>
        <button className="icon-btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)} title="Page précédente" data-testid="admin-products-prev"><ChevronLeft size={15} /></button>
        <span className="mono text-sm">{page} / {data.pages}</span>
        <button className="icon-btn sm" disabled={page >= data.pages} onClick={() => setPage(page + 1)} title="Page suivante" data-testid="admin-products-next"><ChevronRight size={15} /></button>
      </div>
    </div>
  );
}

/** The photos of a product in large, one at a time. */
function PhotoZoom({ product: p, onClose }) {
  const [at, setAt] = useState(0);
  const n = p.images.length;
  const go = useCallback((step) => setAt((i) => (i + step + n) % n), [n]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); else if (e.key === "ArrowLeft") go(-1); else if (e.key === "ArrowRight") go(1); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, go]);
  return (
    <div className="modal" style={{ alignItems: "center" }} onClick={onClose}>
      <div className="zoom-box" role="dialog" aria-modal="true" aria-label={`Photo de ${p.name}`} onClick={(e) => e.stopPropagation()} data-testid="product-photo-zoom">
        <img src={imgUrl(p.images[at])} alt={p.name} />
        <div className="flex justify-between items-center gap-3 mt-3">
          <div className="min-w-0"><div className="od-name">{p.name}</div><div className="meta">{p.sku || productRef(p.id)}</div></div>
          <div className="flex items-center gap-2">
            {n > 1 && <>
              <button className="icon-btn sm" onClick={() => go(-1)} title="Photo précédente"><ChevronLeft size={15} /></button>
              <span className="mono text-sm" data-testid="product-photo-count">{at + 1} / {n}</span>
              <button className="icon-btn sm" onClick={() => go(1)} title="Photo suivante" data-testid="product-photo-next"><ChevronRight size={15} /></button>
            </>}
            <button className="icon-btn sm" autoFocus onClick={onClose} title="Fermer" data-testid="product-photo-close"><X size={15} /></button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function AdminProducts({ onOpenPurchase }) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [figures, setFigures] = useState(null);
  const [changes, setChanges] = useState(0); // products saved, moved or deleted on this page
  const [loading, setLoading] = useState(false);
  const [cats, setCats] = useState([]);
  const [orders, setOrders] = useState([]); // purchase orders: [{id, reference, supplier}]
  const [editing, setEditing] = useState(null);
  const [importing, setImporting] = useState(false);
  const [zoomed, setZoomed] = useState(null); // product whose photos are shown in large
  const closeZoom = useCallback(() => setZoomed(null), []);
  const [flt, setFlt] = useState(NO_FILTERS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [selected, setSelected] = useState(new Set());
  const q = useDebounced(flt.q);
  const setF = (k) => (e) => { const v = e.target.value; setFlt((s) => ({ ...s, [k]: v, ...(k === "category" ? { subcategory: "" } : {}) })); setPage(1); };
  const setFilter = (k, v) => { setFlt((s) => ({ ...s, [k]: v })); setPage(1); };

  const load = useCallback(async () => {
    setLoading(true);
    const params = Object.fromEntries(Object.entries({ ...flt, q, page, page_size: pageSize }).filter(([, v]) => v !== ""));
    try {
      const res = await api("get", "/admin/products", undefined, { params });
      if (page > res.pages) setPage(res.pages);
      setData(res);
    } catch (e) { toast.error(errMsg(e)); }
    finally { setLoading(false); }
  }, [api, flt.category, flt.subcategory, flt.status, flt.stock, flt.promo, flt.purchase_order, flt.sort, q, page, pageSize]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);
  // Read again with the products, so that a change shows at once; only the latest answer is kept
  const chosen = JSON.stringify(Object.fromEntries(Object.entries({ ...flt, q, sort: "" }).filter(([, v]) => v !== "")));
  useEffect(() => {
    let on = true;
    api("get", "/admin/products/stats", undefined, { params: JSON.parse(chosen) }).then((r) => on && setFigures(r)).catch((e) => on && toast.error(errMsg(e)));
    return () => { on = false; };
  }, [api, chosen, changes]);
  useEffect(() => { setSelected(new Set()); }, [flt.status, flt.category, flt.subcategory, flt.stock, flt.promo, flt.purchase_order, q, page, pageSize]);
  useEffect(() => { axios.get(`${API}/categories`).then((r) => setCats(r.data)); }, []);
  // Read again with the products: an import or an assignment may create a purchase order
  useEffect(() => { api("get", "/admin/purchase-orders/choices").then(setOrders).catch(() => {}); }, [api, data]);

  const refresh = () => { load(); setChanges((n) => n + 1); };

  const items = data?.items || [];
  const counts = data?.counts;
  const subs = data?.subcategories?.[flt.category] || [];
  const filtered = Object.keys(NO_FILTERS).some((k) => k !== "sort" && k !== "status" && flt[k]);
  const allSelected = items.length > 0 && items.every((p) => selected.has(p.id));
  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const setStatus = async (p, status) => {
    if (status === "archived" && !window.confirm(`Archiver « ${p.name} » ? Il disparaît de la boutique et du catalogue, mais reste consultable dans « Archivés » et dans les commandes.`)) return;
    try {
      await api("patch", `/admin/products/${p.id}/status`, { status });
      toast.success({ active: "Produit activé", inactive: "Produit désactivé", archived: "Produit archivé" }[status]);
      refresh();
    } catch (e) { toast.error(errMsg(e)); }
  };

  const bulk = async (status) => {
    const ids = [...selected];
    if (!ids.length) return;
    if (!window.confirm(`Passer ${ids.length} produit(s) en « ${PRODUCT_STATUS_LABELS[status]} » ?`)) return;
    try {
      const r = await api("post", "/admin/products/status", { ids, status });
      toast.success(`${r.updated} produit(s) : ${PRODUCT_STATUS_LABELS[status]}`);
      setSelected(new Set());
      refresh();
    } catch (e) { toast.error(errMsg(e)); }
  };

  const assign = async (target) => {
    const ids = [...selected];
    if (!ids.length || !target) return;
    try {
      const po = target === "new" ? await api("post", "/admin/purchase-orders", { product_ids: ids })
        : await api("post", `/admin/purchase-orders/${target}/products`, { ids });
      toast.success(`${ids.length} produit(s) dans le bon ${po.reference}`);
      setSelected(new Set());
      refresh();
    } catch (e) { toast.error(errMsg(e)); }
  };

  const remove = async (p) => {
    const msg = p.order_count > 0
      ? `« ${p.name} » figure dans ${p.order_count} commande(s) : il sera archivé (et non supprimé) pour conserver l'historique de ces commandes. Continuer ?`
      : `Supprimer définitivement « ${p.name} » ? Cette action est irréversible.`;
    if (!window.confirm(msg)) return;
    try {
      const r = await api("delete", `/admin/products/${p.id}`);
      toast.success(r.archived ? "Produit archivé (lié à des commandes)" : "Produit supprimé");
      refresh();
    } catch (e) { toast.error(errMsg(e)); }
  };

  const duplicate = ({ id, created_at, updated_at, sku, order_count, purchase_order_id, purchase_qty, purchase_sold, purchase_sold_price, ...p }) =>
    setEditing({ ...p, name: `${p.name} (copie)`, status: p.status === "archived" ? "inactive" : p.status, duplicateOf: id });

  return (
    <div data-testid="admin-products">
      <div className="flex justify-between items-center mb-4 flex-wrap gap-2">
        <div className="meta">{counts ? `${counts.active + counts.inactive} produit(s) ${filtered ? "avec ces filtres" : "au catalogue"} · ${counts.active} en vente` : "…"}</div>
        <div className="flex gap-2">
          <button className="btn btn-ghost btn-sm" onClick={() => setImporting(true)} data-testid="admin-import-products-button"><FileSpreadsheet size={14} /> Importer Excel</button>
          <button className="btn btn-primary btn-sm" onClick={() => setEditing({})} data-testid="admin-add-product-button"><Plus size={14} /> Nouveau produit</button>
        </div>
      </div>

      {figures && <Figures s={figures} />}

      <div className="pills mb-3">
        {STATUS_TABS.map(([k, l]) => (
          <button key={k} className={`pill ${flt.status === k ? "active" : ""}`} onClick={() => setFilter("status", k)} data-testid={`admin-products-status-${k || "all"}`}>
            {l}{counts && <span className="pill-count">{k ? counts[k] : counts.active + counts.inactive}</span>}
          </button>
        ))}
        {(counts?.low_stock > 0 || flt.stock === "low") && counts && (
          <button className={`pill pill-warn ${flt.stock === "low" ? "active" : ""}`} onClick={() => setFilter("stock", flt.stock === "low" ? "" : "low")} data-testid="admin-products-alert-low">
            <AlertTriangle size={12} /> Stock faible<span className="pill-count">{counts.low_stock}</span>
          </button>
        )}
        {(counts?.out_of_stock > 0 || flt.stock === "out") && counts && (
          <button className={`pill pill-warn ${flt.stock === "out" ? "active" : ""}`} onClick={() => setFilter("stock", flt.stock === "out" ? "" : "out")} data-testid="admin-products-alert-out">
            Épuisés<span className="pill-count">{counts.out_of_stock}</span>
          </button>
        )}
      </div>

      <div className="orders-toolbar">
        <div className="search orders-search">
          <Search size={15} />
          <input placeholder="Nom (FR / AR), référence, marque…" value={flt.q} onChange={setF("q")} data-testid="admin-products-search" />
        </div>
        <select className="input orders-select" value={flt.category} onChange={setF("category")} data-testid="admin-products-filter-category">
          <option value="">Toutes catégories</option>
          {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
        </select>
        {flt.category && subs.length > 0 && (
          <select className="input orders-select" value={flt.subcategory} onChange={setF("subcategory")} data-testid="admin-products-filter-subcategory">
            <option value="">Toutes sous-catégories</option>
            {subs.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        )}
        <select className="input orders-select" value={flt.stock} onChange={setF("stock")} data-testid="admin-products-filter-stock">
          <option value="">Tout le stock</option>
          <option value="in">En stock</option>
          <option value="low">Stock faible (≤ seuil)</option>
          <option value="out">Épuisé</option>
        </select>
        <select className="input orders-select" value={flt.promo} onChange={setF("promo")} data-testid="admin-products-filter-promo">
          <option value="">Promo : tous</option>
          <option value="yes">En promotion</option>
          <option value="no">Sans promotion</option>
        </select>
        <select className="input orders-select" value={flt.purchase_order} onChange={setF("purchase_order")} data-testid="admin-products-filter-purchase">
          <option value="">Tous les bons</option>
          <option value="none">Sans bon de commande</option>
          {orders.map((o) => <option key={o.id} value={o.id}>{o.reference}{o.supplier && ` · ${o.supplier}`}</option>)}
        </select>
        <select className="input orders-select" value={flt.sort} onChange={setF("sort")} data-testid="admin-products-sort">
          <option value="new">Plus récents</option>
          <option value="updated">Dernière modification</option>
          <option value="name">Nom A→Z</option>
          <option value="price_asc">Prix ↑</option>
          <option value="price_desc">Prix ↓</option>
          <option value="stock_asc">Stock ↑</option>
          <option value="stock_desc">Stock ↓</option>
        </select>
        {filtered && <button className="icon-btn" onClick={() => { setFlt((s) => ({ ...NO_FILTERS, sort: s.sort, status: s.status })); setPage(1); }} title="Effacer les filtres" data-testid="admin-products-clear-filters"><X size={15} /></button>}
        <button className="icon-btn" onClick={refresh} title="Actualiser" data-testid="admin-products-refresh"><RefreshCw size={15} className={loading ? "spin" : ""} /></button>
      </div>

      <div className="orders-bar">
        <label className="check">
          <input type="checkbox" checked={allSelected} onChange={() => setSelected(allSelected ? new Set() : new Set(items.map((p) => p.id)))} data-testid="admin-products-select-all" />
          {selected.size ? `${selected.size} sélectionné(s)` : `${data?.total ?? 0} produit(s)`}
        </label>
        {selected.size > 0 && (
          <div className="flex gap-2 flex-wrap">
            <select className="input orders-select" value="" onChange={(e) => assign(e.target.value)} aria-label="Affecter à un bon de commande" data-testid="admin-products-bulk-purchase">
              <option value="">Affecter à un bon…</option>
              <option value="new">+ Nouveau bon de commande</option>
              {orders.map((o) => <option key={o.id} value={o.id}>{o.reference}{o.supplier && ` · ${o.supplier}`}</option>)}
            </select>
            {flt.status === "archived" ? (
              <button className="btn btn-ghost btn-sm" onClick={() => bulk("inactive")} data-testid="admin-products-bulk-restore"><ArchiveRestore size={13} /> Restaurer (inactif)</button>
            ) : (
              <>
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("active")} data-testid="admin-products-bulk-activate"><Eye size={13} /> Activer</button>
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("inactive")} data-testid="admin-products-bulk-deactivate"><EyeOff size={13} /> Désactiver</button>
                <button className="btn btn-ghost btn-sm" onClick={() => bulk("archived")} data-testid="admin-products-bulk-archive"><Archive size={13} /> Archiver</button>
              </>
            )}
          </div>
        )}
      </div>

      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><th></th><th>Produit</th><th>Pointure</th><th>Catégorie</th><th>Prix</th><th>Achat</th><th>Stock</th><th>Ventes</th><th>Statut</th><th>Modifié</th><th></th></tr></thead>
          <tbody>
            {items.map((p) => {
              const archived = p.status === "archived";
              return (
                <tr key={p.id} className={`product-row ${p.status} ${selected.has(p.id) ? "selected" : ""}`} data-testid={`admin-product-row-${p.id}`}>
                  <td><input type="checkbox" className="order-check" checked={selected.has(p.id)} onChange={() => toggle(p.id)} aria-label={`Sélectionner ${p.name}`} /></td>
                  <td>{p.images?.[0] && <button type="button" style={{ cursor: "zoom-in", minWidth: 48 }} onClick={() => setZoomed(p)} title="Agrandir la photo" data-testid={`admin-product-photo-${p.id}`}><img src={imgUrl(p.images[0])} alt="" className="w-12 h-12 object-cover rounded-sm bg-white" /></button>}{p.images?.length > 1 && <div className="meta text-center">{p.images.length} img</div>}</td>
                  <td style={{ minWidth: 170 }}>
                    <div className="brand">{p.brand}</div>
                    <ProductLink id={p.id} onSaved={refresh}>{p.name}</ProductLink>
                    {p.name_ar && <div className="meta" dir="rtl" lang="ar">{p.name_ar}</div>}
                    <div className="meta mt-1" title="Référence / SKU, visible dans les commandes">{p.sku || productRef(p.id)}{p.featured && " · ★ en avant"}</div>
                  </td>
                  <td data-testid={`admin-product-sizes-${p.id}`}>{p.options?.length ? <div className="flex gap-1 flex-wrap" style={{ maxWidth: 170 }}>{p.options.map((o) => <span key={o} className="opt-chip">{o}</span>)}</div> : <span className="meta">—</span>}</td>
                  <td className="meta">{cats.find((c) => c.slug === p.category)?.name}{p.subcategory && <div>› {p.subcategory}</div>}</td>
                  <td className="whitespace-nowrap"><PriceCell p={p} /></td>
                  <td className="whitespace-nowrap">
                    <div className="mono">{p.purchase_price == null ? "—" : tnd(p.purchase_price)}</div>
                    {p.purchase_order_ref && <button className="meta underline" onClick={() => onOpenPurchase(p.purchase_order_id)} title="Ouvrir le bon de commande" data-testid={`admin-product-purchase-${p.id}`}>{p.purchase_order_ref}</button>}
                  </td>
                  <td className="whitespace-nowrap"><StockCell p={p} /></td>
                  <td><span className={`status sale-${p.sale_state}`}>{SALE_STATE_LABELS[p.sale_state]}</span>{p.sold_qty > 0 && <div className="meta mt-1">{p.sold_qty} vendu(s)</div>}</td>
                  <td><span className={`status prod-${p.status}`}>{PRODUCT_STATUS_LABELS[p.status]}</span></td>
                  <td className="meta whitespace-nowrap" title={`Créé le ${fmtDateTime(p.created_at)}\nModifié le ${fmtDateTime(p.updated_at)}`}>{fmtDate(p.updated_at || p.created_at)}</td>
                  <td className="whitespace-nowrap text-right">
                    {!archived && <button className="icon-btn sm mr-1" onClick={() => setEditing(p)} title="Modifier" data-testid={`admin-edit-product-${p.id}`}><Pencil size={14} /></button>}
                    <button className="icon-btn sm mr-1" onClick={() => duplicate(p)} title="Dupliquer" data-testid={`admin-duplicate-product-${p.id}`}><Copy size={14} /></button>
                    {!archived && (p.status === "active"
                      ? <button className="icon-btn sm mr-1" onClick={() => setStatus(p, "inactive")} title="Désactiver (masquer de la boutique)" data-testid={`admin-deactivate-product-${p.id}`}><EyeOff size={14} /></button>
                      : <button className="icon-btn sm mr-1" onClick={() => setStatus(p, "active")} title="Activer (mettre en vente)" data-testid={`admin-activate-product-${p.id}`}><Eye size={14} /></button>)}
                    {archived
                      ? <button className="icon-btn sm mr-1" onClick={() => setStatus(p, "inactive")} title="Restaurer (en inactif)" data-testid={`admin-restore-product-${p.id}`}><ArchiveRestore size={14} /></button>
                      : <button className="icon-btn sm mr-1" onClick={() => setStatus(p, "archived")} title="Archiver" data-testid={`admin-archive-product-${p.id}`}><Archive size={14} /></button>}
                    {!(archived && p.order_count > 0) && (
                      <button className="icon-btn sm" onClick={() => remove(p)} title={p.order_count > 0 ? `Supprimer (sera archivé : ${p.order_count} commande(s))` : "Supprimer définitivement"} data-testid={`admin-delete-product-${p.id}`}><Trash2 size={14} /></button>
                    )}
                  </td>
                </tr>
              );
            })}
            {data && !items.length && <tr><td colSpan={12} className="meta text-center" style={{ padding: 24 }}>Aucun produit ne correspond aux filtres</td></tr>}
            {!data && <tr><td colSpan={12} className="meta text-center" style={{ padding: 24 }}>Chargement…</td></tr>}
          </tbody>
        </table>
      </div>
      <Pager data={data} page={page} setPage={setPage} pageSize={pageSize} setPageSize={setPageSize} />

      {zoomed && <PhotoZoom product={zoomed} onClose={closeZoom} />}
      {editing && <ProductForm product={editing} cats={cats} purchaseOrders={orders} subcategories={data?.subcategories} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />}
      {importing && <ImportProducts cats={cats} purchaseOrders={orders} onClose={() => setImporting(false)} onSaved={() => { setImporting(false); refresh(); }} />}
    </div>
  );
}
