import { useCallback, useEffect, useMemo, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { Plus, Pencil, Trash2, FileSpreadsheet, Copy, Search, X } from "lucide-react";
import { API, useAuthedApi, imgUrl, tnd } from "@/lib/api";
import ProductForm from "@/pages/admin/ProductForm";
import ImportProducts from "@/pages/admin/ImportProducts";
import { productRef } from "@/pages/admin/orderUtils";

const LOW_STOCK = 3;
const NO_FILTERS = { q: "", category: "", stock: "", featured: "", sort: "new" };
const SORTS = {
  new: (a, b) => (b.created_at || "").localeCompare(a.created_at || ""),
  name: (a, b) => a.name.localeCompare(b.name, "fr"),
  price_asc: (a, b) => a.price - b.price,
  price_desc: (a, b) => b.price - a.price,
  stock_asc: (a, b) => a.stock - b.stock,
};

export default function AdminProducts() {
  const api = useAuthedApi();
  const [list, setList] = useState([]);
  const [cats, setCats] = useState([]);
  const [editing, setEditing] = useState(null);
  const [importing, setImporting] = useState(false);
  const [flt, setFlt] = useState(NO_FILTERS);
  const setF = (k) => (e) => setFlt((s) => ({ ...s, [k]: e.target.value }));

  const load = useCallback(() => axios.get(`${API}/products`, { params: { limit: 200 } }).then((r) => setList(r.data)), []);
  useEffect(() => { load(); axios.get(`${API}/categories`).then((r) => setCats(r.data)); }, [load]);

  const shown = useMemo(() => {
    const q = flt.q.trim().toLowerCase();
    return list.filter((p) => {
      if (q && ![p.name, p.brand, productRef(p.id)].some((s) => (s || "").toLowerCase().includes(q))) return false;
      if (flt.category && p.category !== flt.category) return false;
      if (flt.stock === "out" && p.stock > 0) return false;
      if (flt.stock === "low" && (p.stock <= 0 || p.stock > LOW_STOCK)) return false;
      if (flt.stock === "in" && p.stock <= 0) return false;
      if (flt.featured === "yes" && !p.featured) return false;
      if (flt.featured === "no" && p.featured) return false;
      return true;
    }).sort(SORTS[flt.sort] || SORTS.new);
  }, [list, flt]);
  const filtered = Object.keys(NO_FILTERS).some((k) => k !== "sort" && flt[k]);

  const remove = async (p) => {
    if (!window.confirm(`Supprimer « ${p.name} » ?`)) return;
    await api("delete", `/admin/products/${p.id}`);
    toast.success("Produit supprimé");
    load();
  };

  const duplicate = ({ id, created_at, ...p }) => setEditing({ ...p, name: `${p.name} (copie)`, duplicateOf: id });

  return (
    <div data-testid="admin-products">
      <div className="flex justify-between items-center mb-4">
        <div className="meta">{filtered ? `${shown.length} / ${list.length}` : list.length} produits</div>
        <div className="flex gap-2">
          <button className="btn btn-ghost btn-sm" onClick={() => setImporting(true)} data-testid="admin-import-products-button"><FileSpreadsheet size={14} /> Importer Excel</button>
          <button className="btn btn-primary btn-sm" onClick={() => setEditing({})} data-testid="admin-add-product-button"><Plus size={14} /> Nouveau produit</button>
        </div>
      </div>
      <div className="orders-toolbar">
        <div className="search orders-search">
          <Search size={15} />
          <input placeholder="Nom, marque, référence…" value={flt.q} onChange={setF("q")} data-testid="admin-products-search" />
        </div>
        <select className="input orders-select" value={flt.category} onChange={setF("category")} data-testid="admin-products-filter-category">
          <option value="">Toutes catégories</option>
          {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
        </select>
        <select className="input orders-select" value={flt.stock} onChange={setF("stock")} data-testid="admin-products-filter-stock">
          <option value="">Tout le stock</option>
          <option value="in">En stock</option>
          <option value="low">Stock faible (≤ {LOW_STOCK})</option>
          <option value="out">Épuisé</option>
        </select>
        <select className="input orders-select" value={flt.featured} onChange={setF("featured")} data-testid="admin-products-filter-featured">
          <option value="">Mis en avant : tous</option>
          <option value="yes">Mis en avant</option>
          <option value="no">Non mis en avant</option>
        </select>
        <select className="input orders-select" value={flt.sort} onChange={setF("sort")} data-testid="admin-products-sort">
          <option value="new">Plus récents</option>
          <option value="name">Nom A→Z</option>
          <option value="price_asc">Prix ↑</option>
          <option value="price_desc">Prix ↓</option>
          <option value="stock_asc">Stock ↑</option>
        </select>
        {filtered && <button className="icon-btn" onClick={() => setFlt((s) => ({ ...NO_FILTERS, sort: s.sort }))} title="Effacer les filtres" data-testid="admin-products-clear-filters"><X size={15} /></button>}
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><th>Produit</th><th>Catégorie</th><th>Prix</th><th>Stock</th><th></th></tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.id} data-testid={`admin-product-row-${p.id}`}>
                <td><img src={imgUrl(p.images?.[0])} alt="" className="w-12 h-12 object-cover rounded-sm bg-white" /></td>
                <td><div className="brand">{p.brand}</div>{p.name}<div className="meta mt-1" title="Référence unique, visible dans les commandes">{productRef(p.id)}</div></td>
                <td className="meta">{cats.find((c) => c.slug === p.category)?.name}</td>
                <td className="mono">{tnd(p.price)}</td>
                <td className="mono">{p.stock}</td>
                <td className="whitespace-nowrap text-right">
                  <button className="icon-btn mr-2" onClick={() => setEditing(p)} title="Modifier" data-testid={`admin-edit-product-${p.id}`}><Pencil size={14} /></button>
                  <button className="icon-btn mr-2" onClick={() => duplicate(p)} title="Dupliquer" data-testid={`admin-duplicate-product-${p.id}`}><Copy size={14} /></button>
                  <button className="icon-btn" onClick={() => remove(p)} title="Supprimer" data-testid={`admin-delete-product-${p.id}`}><Trash2 size={14} /></button>
                </td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={6} className="meta text-center" style={{ padding: 24 }}>Aucun produit ne correspond aux filtres</td></tr>}
          </tbody>
        </table>
      </div>
      {editing && <ProductForm product={editing} cats={cats} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
      {importing && <ImportProducts cats={cats} onClose={() => setImporting(false)} onSaved={() => { setImporting(false); load(); }} />}
    </div>
  );
}
