import { useState } from "react";
import { toast } from "sonner";
import { X, Upload } from "lucide-react";
import { useAuthedApi, imgUrl, GENDERS, GENDER_CATEGORIES, DEFAULT_DESCRIPTION } from "@/lib/api";

const EMPTY = { name: "", brand: "", category: "electronique", price: "", old_price: "", stock: 10, description: DEFAULT_DESCRIPTION, images: [], options: [], featured: false, condition: "neuf", gender: "" };

export default function ProductForm({ product, cats, onClose, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ ...EMPTY, ...product, old_price: product.old_price ?? "", options: product.options || [] });
  const [optText, setOptText] = useState((product.options || []).join(", "));
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const upload = async (e) => {
    const files = [...e.target.files];
    if (!files.length) return;
    setBusy(true);
    try {
      const urls = [];
      for (const file of files) {
        const fd = new FormData();
        fd.append("file", file);
        urls.push((await api("post", "/admin/upload", fd)).url);
      }
      setF((prev) => ({ ...prev, images: [...prev.images, ...urls] }));
    } catch { toast.error("Échec de l'envoi de l'image"); }
    finally { setBusy(false); e.target.value = ""; }
  };

  const save = async (e) => {
    e.preventDefault();
    if (!f.images.length) return toast.error("Ajoute au moins une image");
    setBusy(true);
    const body = {
      name: f.name, brand: f.brand, category: f.category, description: f.description, images: f.images, featured: f.featured, condition: f.condition || "neuf",
      gender: GENDER_CATEGORIES.includes(f.category) ? f.gender || "" : "",
      price: Number(f.price), old_price: f.old_price === "" ? null : Number(f.old_price), stock: Number(f.stock),
      options: optText.split(",").map((s) => s.trim()).filter(Boolean),
    };
    try {
      await (product.id ? api("put", `/admin/products/${product.id}`, body) : api("post", "/admin/products", body));
      toast.success("Produit enregistré");
      onSaved();
    } catch (err) { toast.error(err.response?.data?.detail?.toString() || "Erreur"); }
    finally { setBusy(false); }
  };

  return (
    <div className="modal" data-testid="product-form-modal">
      <form className="modal-box" onSubmit={save}>
        <div className="modal-head">
          <h3>{product.id ? "Modifier le produit" : product.duplicateOf ? "Dupliquer le produit" : "Nouveau produit"}</h3>
          <button type="button" onClick={onClose} data-testid="product-form-close"><X size={20} /></button>
        </div>
        <div style={{ padding: 22 }}>
          <div className="grid sm:grid-cols-2 gap-x-4">
            <div className="field"><label>Nom</label><input className="input" required value={f.name} onChange={set("name")} data-testid="product-form-name" /></div>
            <div className="field"><label>Marque</label><input className="input" value={f.brand} onChange={set("brand")} data-testid="product-form-brand" /></div>
            <div className="field"><label>Catégorie</label>
              <select className="input" value={f.category} onChange={set("category")} data-testid="product-form-category">
                {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Stock</label><input className="input" type="number" min="0" required value={f.stock} onChange={set("stock")} data-testid="product-form-stock" /></div>
            <div className="field"><label>Prix (TND)</label><input className="input" type="number" step="0.001" min="0.001" required value={f.price} onChange={set("price")} data-testid="product-form-price" /></div>
            <div className="field"><label>Ancien prix (optionnel)</label><input className="input" type="number" step="0.001" value={f.old_price} onChange={set("old_price")} data-testid="product-form-old-price" /></div>
          </div>
          {GENDER_CATEGORIES.includes(f.category) && (
            <div className="grid sm:grid-cols-2 gap-x-4">
              <div className="field"><label>Genre</label>
                <select className="input" value={f.gender || ""} onChange={set("gender")} data-testid="product-form-gender">
                  <option value="">Non précisé</option>
                  {GENDERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              </div>
              {f.category === "chaussures" && (
                <div className="field"><label>État</label>
                  <select className="input" value={f.condition || "neuf"} onChange={set("condition")} data-testid="product-form-condition">
                    <option value="neuf">Jamais porté</option><option value="occasion">Occasion — bon état</option>
                  </select>
                </div>
              )}
            </div>
          )}
          <div className="field"><label>{f.category === "chaussures" ? "Pointures (séparées par des virgules)" : "Options (séparées par des virgules)"}</label><input className="input" placeholder="S, M, L ou Noir, Blanc" value={optText} onChange={(e) => setOptText(e.target.value)} data-testid="product-form-options" /></div>
          <div className="field"><label>Description</label><textarea className="input" rows={4} value={f.description} onChange={set("description")} data-testid="product-form-description" /></div>
          <div className="field">
            <label>Images</label>
            <div className="flex flex-wrap gap-2">
              {f.images.map((src, i) => (
                <div key={src} className="relative w-20 h-20 rounded-sm overflow-hidden bg-white">
                  <img src={imgUrl(src)} alt="" className="w-full h-full object-cover" />
                  <button type="button" className="absolute top-1 right-1 bg-black/70 rounded-full p-0.5" onClick={() => setF({ ...f, images: f.images.filter((_, k) => k !== i) })} data-testid={`product-form-remove-image-${i}`}><X size={12} /></button>
                </div>
              ))}
              <label className="w-20 h-20 border border-dashed border-[var(--jaune-dim)] rounded-sm flex flex-col items-center justify-center cursor-pointer y text-xs mono">
                <Upload size={16} />{busy ? "…" : "Ajouter"}
                <input type="file" accept="image/*" multiple hidden onChange={upload} data-testid="product-form-upload-input" />
              </label>
            </div>
          </div>
          <label className="flex items-center gap-2 meta mb-5"><input type="checkbox" checked={f.featured} onChange={set("featured")} data-testid="product-form-featured" /> Mettre en avant</label>
          <button className="btn btn-primary w-full" disabled={busy} data-testid="product-form-submit">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}
