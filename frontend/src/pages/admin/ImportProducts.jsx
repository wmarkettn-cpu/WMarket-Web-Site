import { useState } from "react";
import { toast } from "sonner";
import { X, FileSpreadsheet } from "lucide-react";
import { useAuthedApi, imgUrl, tnd } from "@/lib/api";

const COLUMN_LABELS = {
  sku: "Référence", name: "Nom", name_ar: "Nom (arabe)", brand: "Marque", subcategory: "Sous-catégorie", category: "Catégorie", price: "Prix", purchase_price: "Prix d'achat", old_price: "Prix normal (promo)", stock: "Stock", low_stock_threshold: "Seuil d'alerte",
  description: "Description", description_ar: "Description (arabe)", images: "Images", options: "Options", featured: "En avant", condition: "État", gender: "Genre",
  promo_price: "Prix promo", promo_start: "Début promo", promo_end: "Fin promo", status: "Statut", loyalty_eligible: "Fidélité",
};

export default function ImportProducts({ cats, purchaseOrders = [], onClose, onSaved }) {
  const api = useAuthedApi();
  const [file, setFile] = useState(null);
  const [sheet, setSheet] = useState("");
  const [defaultCat, setDefaultCat] = useState("");
  const [target, setTarget] = useState("new"); // purchase order: "new", "none" or an existing one
  const [supplier, setSupplier] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);

  const send = async (dryRun, opts = {}) => {
    const f = opts.file ?? file;
    if (!f) return null;
    const fd = new FormData();
    fd.append("file", f);
    const params = { dry_run: dryRun };
    const sh = opts.sheet ?? sheet;
    const dc = opts.defaultCat ?? defaultCat;
    if (sh) params.sheet = sh;
    if (dc) params.default_category = dc;
    params.purchase_order = target;
    if (target === "new" && supplier.trim()) params.supplier = supplier.trim();
    setBusy(true);
    try {
      return await api("post", "/admin/products/import", fd, { params });
    } catch (err) {
      toast.error(err.response?.data?.detail?.toString() || "Impossible de lire ce fichier");
      return null;
    } finally { setBusy(false); }
  };

  const analyse = async (opts) => {
    const res = await send(true, opts);
    setPreview(res);
    if (res) setSheet(res.sheet);
  };

  const pick = (e) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    setFile(f);
    setSheet("");
    analyse({ file: f, sheet: "" });
  };

  const valid = preview?.rows.filter((r) => !r.errors.length) || [];
  const purchaseTotal = valid.reduce((s, r) => s + (r.product.purchase_price || 0) * r.product.stock, 0);
  const invalid = (preview?.rows.length || 0) - valid.length;

  const confirm = async () => {
    const res = await send(false);
    if (!res) return;
    toast.success(`${res.created} produit${res.created > 1 ? "s" : ""} importé${res.created > 1 ? "s" : ""}${res.purchase_order ? ` · bon ${res.purchase_order.reference}` : ""}`);
    onSaved();
  };

  return (
    <div className="modal" data-testid="import-products-modal">
      <div className="modal-box" style={{ maxWidth: 960 }}>
        <div className="modal-head">
          <h3>Importer depuis Excel</h3>
          <button type="button" onClick={onClose} data-testid="import-products-close"><X size={20} /></button>
        </div>
        <div style={{ padding: 22 }}>
          <p className="meta mb-4">
            Fichier .xlsx ou .csv. La première ligne contient les titres des colonnes : <b>Nom</b> et <b>Prix</b> obligatoires, <b>Catégorie</b> sauf si une catégorie par défaut est choisie ;
            les autres sont facultatives : Référence, Nom (arabe), Marque, Sous-catégorie, Genre, Prix d'achat, Prix promo, Début promo, Fin promo (JJ/MM/AAAA), Stock, Seuil d'alerte,
            Options/Tailles, Description, Description (arabe), Images (liens, séparés par des virgules), État, Statut (actif/inactif), En avant, Fidélité (oui/non).
            L'onglet « Aide » du modèle détaille chaque colonne. Depuis Google Drive : Fichier → Télécharger → Microsoft Excel (.xlsx).{" "}
            <a href="/modele-import-produits.xlsx" download className="y underline" data-testid="import-products-template">Télécharger le modèle Excel</a>
          </p>
          <div className="flex flex-wrap gap-3 items-end mb-4">
            <label className="btn btn-ghost btn-sm cursor-pointer" data-testid="import-products-pick">
              <FileSpreadsheet size={14} /> {file ? file.name : "Choisir un fichier"}
              <input type="file" accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv" hidden onChange={pick} data-testid="import-products-input" />
            </label>
            {preview?.sheets.length > 1 && (
              <div className="field" style={{ margin: 0 }}><label>Feuille</label>
                <select className="input" value={sheet} onChange={(e) => { setSheet(e.target.value); analyse({ sheet: e.target.value }); }} data-testid="import-products-sheet">
                  {preview.sheets.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
            )}
            {file && (
              <div className="field" style={{ margin: 0 }}><label>Catégorie par défaut</label>
                <select className="input" value={defaultCat} onChange={(e) => { setDefaultCat(e.target.value); analyse({ defaultCat: e.target.value }); }} data-testid="import-products-default-cat">
                  <option value="">— aucune —</option>
                  {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
                </select>
              </div>
            )}
            {busy && <span className="meta">Analyse…</span>}
          </div>

          {preview && (
            <>
              <div className="meta mb-2">
                Colonnes reconnues : {preview.columns.map((c) => COLUMN_LABELS[c] || c).join(", ")}
                {" · "}{valid.length} prêt{valid.length > 1 ? "s" : ""}{invalid > 0 && <span style={{ color: "#ff6b6b" }}> · {invalid} en erreur (ignoré{invalid > 1 ? "s" : ""})</span>}
              </div>
              <div className="panel overflow-auto mb-4" style={{ padding: 0, maxHeight: 420 }}>
                <table className="table">
                  <thead><tr><th>Ligne</th><th></th><th>Produit</th><th>Catégorie</th><th>Prix</th><th>Achat</th><th>Stock</th><th>Statut</th></tr></thead>
                  <tbody>
                    {preview.rows.map((r) => (
                      <tr key={r.line} style={r.errors.length ? { opacity: 0.6 } : undefined}>
                        <td className="mono">{r.line}</td>
                        <td>{r.product.images[0] && <img src={imgUrl(r.product.images[0])} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" />}</td>
                        <td><div className="brand">{r.product.brand}</div>{r.product.name}
                          {(r.product.sku || r.product.status === "inactive") && <div className="meta">{[r.product.sku, r.product.status === "inactive" && "masqué"].filter(Boolean).join(" · ")}</div>}</td>
                        <td className="meta">{cats.find((c) => c.slug === r.product.category)?.name || "—"}</td>
                        <td className="mono">{r.product.price ? tnd(r.product.price) : "—"}
                          {r.product.promo_price && <div className="y">{tnd(r.product.promo_price)}</div>}</td>
                        <td className="mono">{r.product.purchase_price == null ? "—" : tnd(r.product.purchase_price)}</td>
                        <td className="mono">{r.product.stock}</td>
                        <td className="text-xs">
                          {r.errors.map((e) => <div key={e} style={{ color: "#ff6b6b" }}>✕ {e}</div>)}
                          {r.warnings.map((w) => <div key={w} className="meta">! {w}</div>)}
                          {!r.errors.length && !r.warnings.length && <span style={{ color: "var(--jaune)" }}>OK</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="grid sm:grid-cols-2 gap-x-4">
                <div className="field"><label>Bon de commande</label>
                  <select className="input" value={target} onChange={(e) => setTarget(e.target.value)} data-testid="import-products-purchase">
                    <option value="new">Nouveau bon (référence automatique)</option>
                    {purchaseOrders.map((o) => <option key={o.id} value={o.id}>{o.reference}{o.supplier && ` · ${o.supplier}`}</option>)}
                    <option value="none">Sans bon de commande</option>
                  </select>
                </div>
                {target === "new" && <div className="field"><label>Fournisseur (facultatif)</label><input className="input" maxLength={120} value={supplier} onChange={(e) => setSupplier(e.target.value)} data-testid="import-products-supplier" /></div>}
              </div>
              {target !== "none" && <div className="form-hint">Total achat de cet import : {tnd(purchaseTotal)} (prix d'achat × stock). Le stock de chaque ligne devient la quantité achetée.</div>}
              <button className="btn btn-primary w-full" disabled={busy || !valid.length} onClick={confirm} data-testid="import-products-submit">
                {busy ? "Patiente…" : `Importer ${valid.length} produit${valid.length > 1 ? "s" : ""}`}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
