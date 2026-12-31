import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ImagePlus, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import { useAuthedApi, apiError, imgUrl } from "@/lib/api";
import { CATEGORY_ICONS } from "@/lib/categoryIcons";
import { shrinkPhoto } from "@/lib/photo";
import CategoryCard from "@/components/shop/CategoryCard";
import SortTh, { sorted } from "@/pages/admin/SortTh";
import Multi, { ClearFilters, passes } from "@/pages/admin/Multi";

const URL = "/admin/categories";
const BLANK = { name: "", ar: "", icon: "Tag", description: "", image: "", image_y: 50, wide: false, gendered: false, on_home: true };
const NO_FILTERS = { q: "", home: [], filled: [], subs: [] };
const plural = (n) => `${n} produit${n > 1 ? "s" : ""}`;

const IconPicker = ({ value, onChange }) => (
  <div className="flex gap-2 flex-wrap">
    {Object.entries(CATEGORY_ICONS).map(([k, Icon]) => (
      <button type="button" key={k} className={`icon-pick ${value === k ? "active" : ""}`} onClick={() => onChange(k)} aria-label={`Icône ${k}`} aria-pressed={value === k}><Icon size={18} /></button>
    ))}
  </div>
);

/** Renames, merges or removes the sub-categories, which are the text typed on the products. */
function Subcategories({ category, onChanged }) {
  const api = useAuthedApi();
  const [names, setNames] = useState({});
  const [busy, setBusy] = useState(false);
  const list = category.subcategories;
  const save = async (s, name) => {
    const target = name.trim();
    if (!target && !window.confirm(`Retirer « ${s.name} » de ${plural(s.products)} ? Les produits restent dans la catégorie.`)) return;
    if (target && list.some((x) => x.name === target) && !window.confirm(`« ${target} » existe déjà : regrouper les deux sous-catégories ?`)) return;
    setBusy(true);
    try {
      const r = await api("patch", `${URL}/${category.slug}/subcategories`, { old: s.name, new: target });
      toast.success(`${plural(r.products)} mis à jour`);
      setNames({});
      await onChanged();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <div className="mt-6" data-testid="category-subs">
      <div className="form-section">Sous-catégories</div>
      {!list.length && <p className="meta">Aucune. Une sous-catégorie se crée en la tapant dans la fiche d'un produit.</p>}
      {list.map((s) => {
        const value = names[s.name] ?? s.name;
        return (
          <div key={s.name} className="flex gap-2 items-center mb-2">
            <input className="input" style={{ padding: "8px 10px" }} maxLength={80} value={value} onChange={(e) => setNames({ ...names, [s.name]: e.target.value })} aria-label={`Sous-catégorie ${s.name}`} data-testid={`category-sub-${s.name}`} />
            <span className="meta whitespace-nowrap">{plural(s.products)}</span>
            <button type="button" className="btn btn-ghost btn-sm" disabled={busy || !value.trim() || value.trim() === s.name} onClick={() => save(s, value)} data-testid={`category-sub-save-${s.name}`}>Renommer</button>
            <button type="button" className="icon-btn sm" disabled={busy} onClick={() => save(s, "")} title={`Retirer ${s.name}`}><Trash2 size={14} /></button>
          </div>
        );
      })}
    </div>
  );
}

function CategoryForm({ category, index, onClose, onSaved, onChanged }) {
  const api = useAuthedApi();
  const [f, setF] = useState(() => (category ? Object.fromEntries(Object.keys(BLANK).map((k) => [k, category[k]])) : BLANK));
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => { const v = e.target.type === "checkbox" ? e.target.checked : e.target.value; setF((x) => ({ ...x, [k]: v })); };
  const upload = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", await shrinkPhoto(file));
      const { url } = await api("post", "/admin/upload", fd);
      setF((x) => ({ ...x, image: url, image_y: 50 }));
    } catch (err) { toast.error(apiError(err, "Échec de l'envoi de l'image")); } finally { setBusy(false); }
  };
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await (category ? api("put", `${URL}/${category.slug}`, { ...f, image_y: Number(f.image_y) }) : api("post", URL, { ...f, image_y: Number(f.image_y) }));
      toast.success(category ? "Catégorie enregistrée" : "Catégorie créée");
      onSaved();
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  return (
    <div className="modal">
      <div className="modal-box" data-testid="category-form">
        <div className="modal-head"><h3>{category ? `Modifier ${category.name}` : "Nouvelle catégorie"}</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <form onSubmit={save}>
            <div className="meta mb-2">Aperçu sur l'accueil</div>
            <div className="cat-preview mb-4"><CategoryCard c={{ ...f, name: f.name || "Nom", count: category?.products || 0 }} index={index} onClick={() => {}} testid="category-preview" /></div>
            <div className="grid sm:grid-cols-2 gap-x-4">
              <div className="field"><label>Nom</label><input className="input" required minLength={2} maxLength={60} value={f.name} onChange={set("name")} data-testid="category-name" /></div>
              <div className="field"><label>Nom en arabe</label><input className="input" dir="rtl" maxLength={60} value={f.ar} onChange={set("ar")} /></div>
            </div>
            <div className="field"><label>Texte de la carte</label><input className="input" maxLength={200} value={f.description} onChange={set("description")} data-testid="category-description" /></div>
            <div className="field"><label>Photo de fond</label>
              <div className="flex gap-2 flex-wrap items-center">
                <label className="btn btn-ghost btn-sm" style={{ cursor: "pointer" }}><ImagePlus size={14} /> {f.image ? "Changer la photo" : "Ajouter une photo"}
                  <input type="file" accept="image/*" hidden disabled={busy} onChange={upload} data-testid="category-upload" /></label>
                {f.image && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setF({ ...f, image: "" })}><Trash2 size={13} /> Retirer</button>}
              </div>
            </div>
            {f.image ? (
              <div className="field"><label htmlFor="category-y">Partie visible de la photo (haut ↔ bas)</label><input id="category-y" type="range" min={0} max={100} value={f.image_y} onChange={set("image_y")} style={{ accentColor: "var(--jaune)" }} /></div>
            ) : (
              <div className="field"><label>Icône</label><IconPicker value={f.icon} onChange={(icon) => setF({ ...f, icon })} /></div>
            )}
            <div className="grid gap-3 mb-5">
              <label className="check"><input type="checkbox" checked={f.on_home} onChange={set("on_home")} data-testid="category-on-home" /> Afficher la carte sur l'accueil (les produits restent en vente dans tous les cas)</label>
              <label className="check"><input type="checkbox" checked={f.wide} onChange={set("wide")} /> Grande carte (deux fois plus large)</label>
              <label className="check"><input type="checkbox" checked={f.gendered} onChange={set("gendered")} /> Demander le genre (homme, femme, enfant) dans la fiche des produits</label>
            </div>
            <button className="btn btn-primary w-full" disabled={busy} data-testid="category-save">{busy ? "Patiente…" : "Enregistrer"}</button>
          </form>
          {category && <Subcategories category={category} onChanged={onChanged} />}
        </div>
      </div>
    </div>
  );
}

function DeleteForm({ category, others, onClose, onDone }) {
  const api = useAuthedApi();
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const total = category.products + category.archived;
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api("delete", `${URL}/${category.slug}`, undefined, { params: { move_to: to || undefined } });
      toast.success(`Catégorie supprimée${r.moved ? ` · ${plural(r.moved)} déplacé(s)` : ""}`);
      onDone();
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  return (
    <div className="modal">
      <form className="modal-box" onSubmit={submit} data-testid="category-delete">
        <div className="modal-head"><h3>Supprimer {category.name}</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          {total > 0 ? (
            <div className="field"><label>Déplacer {plural(total)}{category.archived > 0 ? ` (dont ${category.archived} archivé${category.archived > 1 ? "s" : ""})` : ""} vers</label>
              <select className="input" required value={to} onChange={(e) => setTo(e.target.value)} data-testid="category-delete-to">
                <option value="">Choisir une catégorie…</option>
                {others.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select></div>
          ) : <p className="mb-4">Cette catégorie est vide. Elle disparaîtra de l'accueil et des filtres.</p>}
          <div className="flex gap-2 justify-end">
            <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>Annuler</button>
            <button className="btn btn-primary btn-sm" disabled={busy || (total > 0 && !to)} data-testid="category-delete-submit"><Trash2 size={13} /> Supprimer</button>
          </div>
        </div>
      </form>
    </div>
  );
}

/** Admin > Produits > Catégories (rules in backend/categories.py). */
export default function AdminCategories() {
  const api = useAuthedApi();
  const [cats, setCats] = useState(null);
  const [form, setForm] = useState(null); // slug, or "" for a new category
  const [removing, setRemoving] = useState(null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState(NO_FILTERS);
  const [sort, setSort] = useState("order");
  const load = useCallback(() => api("get", URL).then(setCats).catch((e) => toast.error(apiError(e))), [api]);
  useEffect(() => { load(); }, [load]);
  if (!cats) return <div className="empty">Chargement…</div>;

  const move = async (i, d) => {
    const slugs = cats.map((c) => c.slug);
    [slugs[i], slugs[i + d]] = [slugs[i + d], slugs[i]];
    setBusy(true);
    try { setCats(await api("put", `${URL}/order`, { slugs })); } catch (e) { toast.error(apiError(e)); load(); } finally { setBusy(false); }
  };
  const editing = form ? cats.find((c) => c.slug === form) : null;
  const text = f.q.trim().toLowerCase();
  const filtered = Object.values(f).some((v) => v.length);
  const kept = cats.map((c, i) => ({ c, i })).filter(({ c }) => (!text || [c.name, c.ar, ...c.subcategories.map((s) => s.name)].join(" ").toLowerCase().includes(text))
    && passes(f.home, c.on_home ? "yes" : "no") && passes(f.filled, c.products ? "yes" : "no") && passes(f.subs, c.subcategories.length ? "yes" : "no"));
  const shown = sorted(kept, sort, ({ c, i }, k) => ({ order: i, name: c.name, subs: c.subcategories.length, products: c.products }[k]));
  const usual = sort === "order" && !filtered; // the arrows move a category among all the others
  const th = { sort, onSort: setSort };
  const pick = (k) => (v) => setF((s) => ({ ...s, [k]: v }));

  return (
    <div data-testid="admin-categories">
      <div className="flex justify-between items-center gap-3 flex-wrap mb-4">
        <p className="meta">L'ordre de cette liste est celui de l'accueil et des filtres.</p>
        <button className="btn btn-primary btn-sm" onClick={() => setForm("")} data-testid="category-new"><Plus size={14} /> Nouvelle catégorie</button>
      </div>
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Catégorie ou sous-catégorie…" value={f.q} onChange={(e) => pick("q")(e.target.value)} data-testid="category-search" /></div>
        <Multi label="Accueil" options={[["yes", "Sur l'accueil"], ["no", "Pas sur l'accueil"]]} values={f.home} onChange={pick("home")} testid="category-filter-home" />
        <Multi label="Produits" options={[["yes", "Avec des produits"], ["no", "Sans produit"]]} values={f.filled} onChange={pick("filled")} testid="category-filter-products" />
        <Multi label="Sous-catégories" options={[["yes", "Avec sous-catégories"], ["no", "Sans sous-catégorie"]]} values={f.subs} onChange={pick("subs")} testid="category-filter-subs" />
        <ClearFilters on={!usual} onClear={() => { setF(NO_FILTERS); setSort("order"); }} testid="category-clear" />
      </div>
      {!usual && <p className="meta mb-3">{shown.length} catégorie(s) sur {cats.length}. Efface les filtres et le tri pour changer l'ordre d'affichage.</p>}
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><SortTh k="order" {...th}>Ordre</SortTh><th></th><SortTh k="name" {...th}>Catégorie</SortTh><SortTh k="subs" number {...th}>Sous-catégories</SortTh><SortTh k="products" right {...th}>Produits</SortTh><th></th></tr></thead>
          <tbody>
            {!shown.length && <tr><td colSpan={6} className="meta text-center" style={{ padding: 24 }}>Aucune catégorie ne correspond aux filtres</td></tr>}
            {shown.map(({ c, i }) => {
              const Icon = CATEGORY_ICONS[c.icon] || CATEGORY_ICONS.Tag;
              return (
                <tr key={c.slug} data-testid={`category-row-${c.slug}`}>
                  <td><div className="flex gap-1">
                    <button className="icon-btn sm" disabled={busy || !usual || i === 0} onClick={() => move(i, -1)} title={`Monter ${c.name}`} data-testid={`category-up-${c.slug}`}><ArrowUp size={14} /></button>
                    <button className="icon-btn sm" disabled={busy || !usual || i === cats.length - 1} onClick={() => move(i, 1)} title={`Descendre ${c.name}`}><ArrowDown size={14} /></button>
                  </div></td>
                  <td>{c.image ? <img src={imgUrl(c.image)} alt="" className="w-14 h-10 object-cover rounded-sm" /> : <Icon size={24} className="y" />}</td>
                  <td><b>{c.name}</b> {c.ar && <span className="meta">· {c.ar}</span>}{!c.on_home && <div className="mt-1"><span className="status prod-inactive">Pas sur l'accueil</span></div>}</td>
                  <td className="meta">{c.subcategories.map((s) => s.name).join(", ") || "—"}</td>
                  <td className="mono text-right">{c.products}{c.archived > 0 && <div className="meta">+ {c.archived} archivé{c.archived > 1 ? "s" : ""}</div>}</td>
                  <td><div className="flex gap-2 justify-end">
                    <button className="icon-btn sm" onClick={() => setForm(c.slug)} title={`Modifier ${c.name}`} data-testid={`category-edit-${c.slug}`}><Pencil size={14} /></button>
                    <button className="icon-btn sm" disabled={cats.length === 1} onClick={() => setRemoving(c)} title={`Supprimer ${c.name}`} data-testid={`category-remove-${c.slug}`}><Trash2 size={14} /></button>
                  </div></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {form !== null && <CategoryForm category={editing} index={editing ? cats.indexOf(editing) : cats.length} onClose={() => setForm(null)} onSaved={() => { setForm(null); load(); }} onChanged={load} />}
      {removing && <DeleteForm category={removing} others={cats.filter((c) => c.slug !== removing.slug)} onClose={() => setRemoving(null)} onDone={() => { setRemoving(null); load(); }} />}
    </div>
  );
}
