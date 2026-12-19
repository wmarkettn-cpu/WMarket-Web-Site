import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { Plus, Pencil, Trash2, FileSpreadsheet } from "lucide-react";
import { API, useAuthedApi, imgUrl, tnd } from "@/lib/api";
import ProductForm from "@/pages/admin/ProductForm";
import ImportProducts from "@/pages/admin/ImportProducts";
import { productRef } from "@/pages/admin/orderUtils";

export default function AdminProducts() {
  const api = useAuthedApi();
  const [list, setList] = useState([]);
  const [cats, setCats] = useState([]);
  const [editing, setEditing] = useState(null);
  const [importing, setImporting] = useState(false);

  const load = useCallback(() => axios.get(`${API}/products`, { params: { limit: 200 } }).then((r) => setList(r.data)), []);
  useEffect(() => { load(); axios.get(`${API}/categories`).then((r) => setCats(r.data)); }, [load]);

  const remove = async (p) => {
    if (!window.confirm(`Supprimer « ${p.name} » ?`)) return;
    await api("delete", `/admin/products/${p.id}`);
    toast.success("Produit supprimé");
    load();
  };

  return (
    <div data-testid="admin-products">
      <div className="flex justify-between items-center mb-4">
        <div className="meta">{list.length} produits</div>
        <div className="flex gap-2">
          <button className="btn btn-ghost btn-sm" onClick={() => setImporting(true)} data-testid="admin-import-products-button"><FileSpreadsheet size={14} /> Importer Excel</button>
          <button className="btn btn-primary btn-sm" onClick={() => setEditing({})} data-testid="admin-add-product-button"><Plus size={14} /> Nouveau produit</button>
        </div>
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th></th><th>Produit</th><th>Catégorie</th><th>Prix</th><th>Stock</th><th></th></tr></thead>
          <tbody>
            {list.map((p) => (
              <tr key={p.id} data-testid={`admin-product-row-${p.id}`}>
                <td><img src={imgUrl(p.images?.[0])} alt="" className="w-12 h-12 object-cover rounded-sm bg-white" /></td>
                <td><div className="brand">{p.brand}</div>{p.name}<div className="meta mt-1" title="Référence unique, visible dans les commandes">{productRef(p.id)}</div></td>
                <td className="meta">{cats.find((c) => c.slug === p.category)?.name}</td>
                <td className="mono">{tnd(p.price)}</td>
                <td className="mono">{p.stock}</td>
                <td className="whitespace-nowrap text-right">
                  <button className="icon-btn mr-2" onClick={() => setEditing(p)} data-testid={`admin-edit-product-${p.id}`}><Pencil size={14} /></button>
                  <button className="icon-btn" onClick={() => remove(p)} data-testid={`admin-delete-product-${p.id}`}><Trash2 size={14} /></button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && <ProductForm product={editing} cats={cats} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
      {importing && <ImportProducts cats={cats} onClose={() => setImporting(false)} onSaved={() => { setImporting(false); load(); }} />}
    </div>
  );
}
