import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ArrowLeft, Download, FileSpreadsheet, History, Save, Trash2, X } from "lucide-react";
import { downloadCsv } from "@/pages/admin/orderUtils";
import { useAuthedApi, apiError, fmtDateTime, imgUrl, tnd } from "@/lib/api";
import ProductLink from "@/pages/admin/ProductLink";

const COLUMN_LABELS = {
  sku: "Référence", name: "Nom", name_ar: "Nom (arabe)", brand: "Marque", subcategory: "Sous-catégorie", category: "Catégorie", price: "Prix", purchase_price: "Prix d'achat", old_price: "Prix normal (promo)", stock: "Stock", purchase_sold: "Vendu (hors site)", purchase_sold_price: "Prix vendu", low_stock_threshold: "Seuil d'alerte",
  description: "Description", description_ar: "Description (arabe)", images: "Images", options: "Options", featured: "En avant", condition: "État", gender: "Genre",
  promo_price: "Prix promo", promo_start: "Début promo", promo_end: "Fin promo", status: "Statut", loyalty_eligible: "Fidélité",
};

const URL = "/admin/products/import";
const RESULT_LABELS = { create: "Créé", update: "Mis à jour", stock: "Réapprovisionné", skip: "Ignoré (doublon)", error: "En erreur" };
const ACTION_LABELS = { create: "Nouveau", update: "Mise à jour", stock: "Ajout au stock" };
const COUNT_LABELS = { created: "créé(s)", updated: "mis à jour", restocked: "réapprovisionné(s)", skipped: "doublon(s) ignoré(s)", failed: "en erreur" };
const summary = (counts) => Object.entries(COUNT_LABELS).filter(([k]) => counts[k]).map(([k, l]) => `${counts[k]} ${l}`).join(" · ") || "aucune ligne";
const titleKey = (s) => s.trim().toLowerCase();

/** What happened to each line of an import: problems first. */
function Report({ report }) {
  const [only, setOnly] = useState("");
  const order = ["error", "skip", "create", "update", "stock"];
  const rows = report.rows.filter((r) => !only || r.result === only).sort((a, b) => order.indexOf(a.result) - order.indexOf(b.result) || a.line - b.line);
  const exportCsv = () => downloadCsv(`rapport-import-${report.at.slice(0, 10)}.csv`, [
    ["Fichier", report.filename], ["Importé le", fmtDateTime(report.at)], ["Par", report.by], ["Bon de commande", report.purchase_order?.reference || "aucun"], [],
    ["Ligne", "Référence", "Produit", "Résultat", "Détail"], ...report.rows.map((r) => [r.line, r.sku, r.name, RESULT_LABELS[r.result], r.messages.join(" | ")]),
  ]);
  return (
    <div data-testid="import-report">
      <div className="od-box mb-4">
        <b>{summary(report.counts)}</b>
        <div className="meta mt-1">{[report.filename, fmtDateTime(report.at), report.by, report.purchase_order && `bon ${report.purchase_order.reference}`].filter(Boolean).join(" · ")}</div>
      </div>
      <div className="flex justify-between gap-3 flex-wrap mb-3">
        <div className="pills">
          <button type="button" className={`pill pill-sm ${only ? "" : "active"}`} onClick={() => setOnly("")}>Toutes<span className="pill-count">{report.rows.length}</span></button>
          {order.map((k) => { const n = report.rows.filter((r) => r.result === k).length; return n > 0 && <button type="button" key={k} className={`pill pill-sm ${only === k ? "active" : ""}`} onClick={() => setOnly(k)}>{RESULT_LABELS[k]}<span className="pill-count">{n}</span></button>; })}
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={exportCsv} data-testid="import-report-csv"><Download size={13} /> Rapport CSV</button>
      </div>
      <div className="panel overflow-auto mb-4" style={{ padding: 0, maxHeight: 420 }}>
        <table className="table"><thead><tr><th>Ligne</th><th>Produit</th><th>Résultat</th><th>Détail</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.line}><td className="mono">{r.line}</td><td><ProductLink id={r.product_id}>{r.name || "—"}</ProductLink><div className="meta">{r.sku}</div></td><td style={r.result === "error" ? { color: "#ff6b6b" } : undefined}>{RESULT_LABELS[r.result]}</td><td className="text-xs">{r.messages.map((m) => <div key={m}>{m}</div>)}</td></tr>)}</tbody></table>
      </div>
    </div>
  );
}

/** The reports of the former imports. */
function Reports({ onOpen }) {
  const api = useAuthedApi();
  const [list, setList] = useState(null);
  useEffect(() => { api("get", `${URL}/reports`).then(setList).catch((e) => toast.error(apiError(e))); }, [api]);
  const open = (id) => api("get", `${URL}/reports/${id}`).then(onOpen).catch((e) => toast.error(apiError(e)));
  return (
    <div className="grid gap-1" data-testid="import-reports">
      {(list || []).map((r) => <button type="button" key={r.id} className="address-pick" style={{ textAlign: "left" }} onClick={() => open(r.id)}><b>{r.filename || "Fichier"}</b> <span className="meta">{fmtDateTime(r.at)} · {r.by}</span><div className="meta">{summary(r.counts)}{r.purchase_order && ` · bon ${r.purchase_order.reference}`}</div></button>)}
      {list && !list.length && <div className="empty">Aucun import pour l'instant.</div>}
      {!list && <div className="empty">Chargement…</div>}
    </div>
  );
}

/** Which WMARKET field each column of the file feeds, by hand or from a saved mapping. */
function Mapping({ headers, missing, busy, onChange }) {
  const api = useAuthedApi();
  const [saved, setSaved] = useState([]);
  const [open, setOpen] = useState(missing.length > 0);
  const [chosen, setChosen] = useState("");
  const [name, setName] = useState("");
  useEffect(() => { api("get", `${URL}/mappings`).then(setSaved).catch(() => {}); }, [api]);
  const fits = (m) => m.columns.every((c) => headers.some((h) => titleKey(h.title) === titleKey(c.title)));
  const assign = (index, field) => onChange(Object.fromEntries(headers.map((h) => [h.index, h.index === index ? field : h.field === field ? "" : h.field])));
  const apply = (id) => {
    const m = saved.find((x) => x.id === id);
    setChosen(id);
    setName(m?.name || "");
    if (!m) return;
    const byTitle = Object.fromEntries(m.columns.map((c) => [titleKey(c.title), c.field]));
    const used = new Set();
    onChange(Object.fromEntries(headers.map((h) => { const f = byTitle[titleKey(h.title)]; if (!f || used.has(f)) return [h.index, ""]; used.add(f); return [h.index, f]; })));
    if (!fits(m)) toast.warning("Ce fichier n'a pas toutes les colonnes de cette correspondance : vérifie-la");
  };
  const save = async () => {
    try {
      const m = await api("post", `${URL}/mappings`, { name, columns: headers.filter((h) => h.field && h.title).map((h) => ({ title: h.title.slice(0, 200), field: h.field })) });
      setSaved(await api("get", `${URL}/mappings`));
      setChosen(m.id);
      toast.success(`Correspondance « ${m.name} » enregistrée`);
    } catch (e) { toast.error(apiError(e)); }
  };
  const remove = async () => {
    const m = saved.find((x) => x.id === chosen);
    if (!window.confirm(`Supprimer la correspondance « ${m.name} » ?`)) return;
    try { await api("delete", `${URL}/mappings/${m.id}`); setSaved(saved.filter((x) => x.id !== m.id)); setChosen(""); setName(""); } catch (e) { toast.error(apiError(e)); }
  };
  return (
    <details className="od-box mb-4" open={open} onToggle={(e) => setOpen(e.currentTarget.open)} data-testid="import-mapping">
      <summary style={{ cursor: "pointer" }}><b>Correspondance des colonnes</b> <span className="meta">{headers.filter((h) => h.field).length} colonne(s) utilisée(s) sur {headers.length}</span></summary>
      {missing.length > 0 && <div className="od-note mt-3">Indique la colonne qui contient : {missing.map((f) => COLUMN_LABELS[f]).join(" et ")}.</div>}
      <div className="flex gap-2 flex-wrap items-center mt-3 mb-3">
        <select className="input orders-select" value={chosen} disabled={busy} onChange={(e) => apply(e.target.value)} aria-label="Correspondance enregistrée" data-testid="import-mapping-saved">
          <option value="">Correspondances enregistrées…</option>
          {saved.map((m) => <option key={m.id} value={m.id}>{m.name}{fits(m) ? " (convient à ce fichier)" : ""}</option>)}
        </select>
        <input className="input orders-select" maxLength={80} placeholder="Nom, ex. Grossiste Sfax" value={name} onChange={(e) => setName(e.target.value)} aria-label="Nom de la correspondance" data-testid="import-mapping-name" />
        <button type="button" className="btn btn-ghost btn-sm" disabled={!name.trim() || !headers.some((h) => h.field && h.title)} onClick={save} data-testid="import-mapping-save"><Save size={13} /> Enregistrer</button>
        {chosen && <button type="button" className="icon-btn sm" onClick={remove} title="Supprimer cette correspondance"><Trash2 size={13} /></button>}
      </div>
      <div style={{ maxHeight: 300, overflow: "auto" }}>
        <table className="table"><thead><tr><th>Colonne du fichier</th><th>Exemple</th><th>Champ WMARKET</th></tr></thead>
          <tbody>{headers.map((h) => (
            <tr key={h.index}><td>{h.title || <span className="meta">Colonne {h.index + 1}, sans titre</span>}</td><td className="meta">{h.sample}</td>
              <td><select className="input" value={h.field} disabled={busy} onChange={(e) => assign(h.index, e.target.value)} aria-label={`Champ de la colonne ${h.title || h.index + 1}`} data-testid={`import-mapping-${h.index}`}>
                <option value="">Ne pas importer</option>{Object.entries(COLUMN_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td></tr>
          ))}</tbody></table>
      </div>
    </details>
  );
}

/** `newOrderOnly`: opened from the purchase orders, the file always makes a new one. `onSaved` gets the import result. */
export default function ImportProducts({ cats, purchaseOrders = [], newOrderOnly = false, onClose, onSaved }) {
  const api = useAuthedApi();
  const [file, setFile] = useState(null);
  const [sheet, setSheet] = useState("");
  const [defaultCat, setDefaultCat] = useState("");
  const [target, setTarget] = useState("new"); // purchase order: "new", "none" or an existing one
  const [supplier, setSupplier] = useState("");
  const [number, setNumber] = useState(""); // reference typed for the new purchase order
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [mapping, setMapping] = useState(null); // {column index: field}, null = recognized by the titles
  const [duplicates, setDuplicates] = useState("skip");
  const [result, setResult] = useState(null); // the import once done
  const [old, setOld] = useState(null); // former reports: "list" or the one opened
  const last = useRef(0);

  const send = async (dryRun, opts = {}) => {
    const f = opts.file ?? file;
    if (!f) return null;
    const fd = new FormData();
    fd.append("file", f);
    const map = "mapping" in opts ? opts.mapping : mapping;
    if (map) fd.append("mapping", JSON.stringify(map));
    const params = { dry_run: dryRun, duplicates: opts.duplicates ?? duplicates };
    const sh = opts.sheet ?? sheet;
    const dc = opts.defaultCat ?? defaultCat;
    if (sh) params.sheet = sh;
    if (dc) params.default_category = dc;
    params.purchase_order = target;
    if (target === "new") {
      if (supplier.trim()) params.supplier = supplier.trim();
      fd.append("number", number.trim());
      fd.append("note", note.trim());
    }
    setBusy(true);
    try {
      return await api("post", URL, fd, { params });
    } catch (err) {
      toast.error(apiError(err, "Impossible de lire ce fichier"));
      return null;
    } finally { setBusy(false); }
  };

  const analyse = async (opts) => {
    const n = ++last.current; // a slower, older answer must not replace the latest preview
    const res = await send(true, opts);
    if (n !== last.current || (!res && opts.mapping)) return; // a mapping that failed leaves the former one on screen
    setPreview(res);
    if (!res) return;
    setSheet(res.sheet);
    if (opts.mapping) setMapping(opts.mapping);
  };

  const pick = (e) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    setFile(f);
    setSheet("");
    setMapping(null);
    analyse({ file: f, sheet: "", mapping: null });
  };

  const valid = preview?.rows.filter((r) => !r.errors.length) || [];
  const created = valid.filter((r) => r.action === "create");
  const purchaseTotal = created.reduce((s, r) => s + (r.product.purchase_price || 0) * (r.product.stock + r.product.purchase_sold), 0);
  const soldUnits = created.reduce((s, r) => s + r.product.purchase_sold, 0);
  const invalid = (preview?.rows.length || 0) - valid.length;

  const confirm = async () => {
    const res = await send(false);
    if (!res) return;
    toast.success(`Import terminé : ${summary(res.report.counts)}`);
    setResult(res);
  };

  const close = () => (result ? onSaved(result) : onClose()); // imported: the page behind must be read again

  if (result || old) {
    return (
      <div className="modal" data-testid="import-products-modal">
        <div className="modal-box" style={{ maxWidth: 960 }}>
          <div className="modal-head"><h3>{old === "list" ? "Rapports d'import" : "Rapport d'import"}</h3><button type="button" onClick={close} title="Fermer"><X size={20} /></button></div>
          <div style={{ padding: 22 }}>
            {!result && <button type="button" className="btn btn-ghost btn-sm mb-4" onClick={() => setOld(old === "list" ? null : "list")}><ArrowLeft size={14} /> Retour</button>}
            {old === "list" ? <Reports onOpen={setOld} /> : <Report report={result ? result.report : old} />}
            {result && <button type="button" className="btn btn-primary w-full" onClick={close} data-testid="import-report-done">{result.purchase_order && newOrderOnly ? `Ouvrir le bon ${result.purchase_order.reference}` : "Terminer"}</button>}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="modal" data-testid="import-products-modal">
      <div className="modal-box" style={{ maxWidth: 960 }}>
        <div className="modal-head">
          <h3>{newOrderOnly ? "Nouveau bon depuis Excel" : "Importer depuis Excel"}</h3>
          <button type="button" onClick={close} data-testid="import-products-close"><X size={20} /></button>
        </div>
        <div style={{ padding: 22 }}>
          <p className="meta mb-4">
            Fichier .xlsx ou .csv, avec une ligne de titres. Les colonnes sont reconnues par leur titre, ou à choisir à la main : <b>Nom</b> et <b>Prix</b> obligatoires, <b>Catégorie</b> sauf si une catégorie par défaut est choisie ;
            les autres sont facultatives : Référence, Nom (arabe), Marque, Sous-catégorie, Genre, Prix d'achat, Prix promo, Début promo, Fin promo (JJ/MM/AAAA), Stock, Vendu, Prix vendu, Seuil d'alerte,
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
                <select className="input" value={sheet} onChange={(e) => { setSheet(e.target.value); setMapping(null); analyse({ sheet: e.target.value, mapping: null }); }} data-testid="import-products-sheet">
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
            {file && (
              <div className="field" style={{ margin: 0 }}><label>Référence déjà au catalogue</label>
                <select className="input" value={duplicates} onChange={(e) => { setDuplicates(e.target.value); analyse({ duplicates: e.target.value }); }} data-testid="import-products-duplicates">
                  <option value="skip">Ignorer la ligne</option>
                  <option value="update">Mettre à jour la fiche produit</option>
                  <option value="stock">Ajouter la quantité au stock</option>
                </select>
              </div>
            )}
            {!file && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOld("list")} data-testid="import-reports-button"><History size={14} /> Rapports précédents</button>}
            {busy && <span className="meta">Analyse…</span>}
          </div>
          {file && duplicates === "update" && <p className="meta mb-4">Seules les cellules remplies remplacent la fiche ; le stock n'est pas modifié.</p>}
          {file && duplicates === "stock" && <p className="meta mb-4">La colonne Stock est la quantité reçue. Le prix d'achat devient la moyenne pondérée, et le produit reste dans son bon de commande actuel.</p>}
          {preview && <Mapping key={`${file.name}-${preview.sheet}`} headers={preview.headers} missing={preview.missing} busy={busy} onChange={(m) => analyse({ mapping: m })} />}

          {preview && !preview.missing.length && (
            <>
              <div className="meta mb-2">
                {valid.length} prêt{valid.length > 1 ? "s" : ""}{invalid > 0 && <span style={{ color: "#ff6b6b" }}> · {invalid} en erreur ou en double (ignoré{invalid > 1 ? "s" : ""})</span>}
              </div>
              <div className="panel overflow-auto mb-4" style={{ padding: 0, maxHeight: 420 }}>
                <table className="table">
                  <thead><tr><th>Ligne</th><th></th><th>Produit</th><th>Catégorie</th><th>Prix</th><th>Achat</th><th>Stock</th><th>Vendu</th><th>Statut</th></tr></thead>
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
                        <td className="mono">{r.action === "update" ? <span className="meta">inchangé</span> : <>{r.action === "stock" && "+"}{r.product.stock}</>}</td>
                        <td className="mono">{r.action === "create" && r.product.purchase_sold > 0 ? <>{r.product.purchase_sold}<div className="meta">{r.product.purchase_sold_price == null ? "prix ?" : tnd(r.product.purchase_sold_price)}</div></> : "—"}</td>
                        <td className="text-xs">
                          {r.errors.map((e) => <div key={e} style={{ color: "#ff6b6b" }}>✕ {e}</div>)}
                          {r.warnings.map((w) => <div key={w} className="meta">! {w}</div>)}
                          {!r.errors.length && <span style={{ color: "var(--jaune)" }}>{ACTION_LABELS[r.action]}</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {created.length > 0 && <><div className="grid sm:grid-cols-2 gap-x-4">
                {!newOrderOnly && <div className="field"><label>Bon de commande</label>
                  <select className="input" value={target} onChange={(e) => setTarget(e.target.value)} data-testid="import-products-purchase">
                    <option value="new">Nouveau bon (référence automatique)</option>
                    {purchaseOrders.map((o) => <option key={o.id} value={o.id}>{o.reference}{o.supplier && ` · ${o.supplier}`}</option>)}
                    <option value="none">Sans bon de commande</option>
                  </select>
                </div>}
                {target === "new" && <div className="field"><label>Référence du bon</label><input className="input" maxLength={60} placeholder="Automatique si vide" value={number} onChange={(e) => setNumber(e.target.value)} data-testid="import-products-number" /></div>}
                {target === "new" && <div className="field"><label>Fournisseur (facultatif)</label><input className="input" maxLength={120} value={supplier} onChange={(e) => setSupplier(e.target.value)} data-testid="import-products-supplier" /></div>}
              </div>
              {target === "new" && <div className="field"><label>Note (facultatif)</label><textarea className="input" rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} data-testid="import-products-note" /></div>}
              {target !== "none" && <div className="form-hint">Total achat de cet import : {tnd(purchaseTotal)} (prix d'achat × quantité). La quantité achetée de chaque ligne est son stock{soldUnits > 0 && ` plus les pièces vendues (${soldUnits} dans ce fichier)`}.</div>}</>}
              <button className="btn btn-primary w-full" disabled={busy || !valid.length} onClick={confirm} data-testid="import-products-submit">
                {busy ? "Patiente…" : `Importer ${valid.length} ligne${valid.length > 1 ? "s" : ""}`}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
