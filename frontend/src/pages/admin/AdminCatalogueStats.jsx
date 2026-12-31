import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, Search } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import PeriodPicker, { thisMonth, tick } from "@/pages/admin/PeriodPicker";
import { downloadCsv } from "@/pages/admin/orderUtils";
import { useAuthedApi, apiError, fmtDate, imgUrl, tnd, STOCK_REASON_LABELS } from "@/lib/api";
import ProductLink from "@/pages/admin/ProductLink";
import SortTh, { sorted } from "@/pages/admin/SortTh";
import Multi, { ClearFilters, choices, query } from "@/pages/admin/Multi";

const NO_FILTERS = { category: [], supplier: [], brand: [], q: "" };
const FIRST = 15; // rows shown before asking for the others

const Stat = ({ k, v, hint }) => <div className="stat"><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{hint}</div></div>;

function Tip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const x = payload[0].payload;
  return (
    <div className="chart-tip"><b>{x.date.length === 7 ? tick(x.date) : fmtDate(x.date)}</b>
      <div className="line"><span><i style={{ background: "var(--viz-1)" }} /> Ventes</span><b>{tnd(x.sales)}</b></div>
      <div className="line"><span><i style={{ background: "var(--viz-2)" }} /> Achats</span><b>{tnd(x.purchases)}</b></div>
      <div className="line"><span>Pièces vendues</span><b>{x.units}</b></div>
    </div>
  );
}

/** A table sorted by its headers. `cols`: [[key, label, how to show it]]: the first is a text, the others are numbers; `rows` have these keys. */
function Table({ cols, rows, empty }) {
  const [sort, setSort] = useState("");
  const [all, setAll] = useState(false);
  const list = sorted(rows, sort, (r, k) => r[k]);
  return (
    <>
      <table className="table">
        <thead><tr>{cols.map(([k, l], i) => <SortTh key={k} k={k} right={i > 0} number={i > 0 || k === "date"} sort={sort} onSort={setSort}>{l}</SortTh>)}</tr></thead>
        <tbody>
          {(all ? list : list.slice(0, FIRST)).map((r) => <tr key={r.key}>{cols.map(([k, , show], i) => <td key={k} className={i ? "mono text-right whitespace-nowrap" : ""}>{show ? show(r) : r[k]}</td>)}</tr>)}
          {!rows.length && <tr><td colSpan={cols.length} className="meta text-center" style={{ padding: 24 }}>{empty}</td></tr>}
        </tbody>
      </table>
      {rows.length > FIRST && <button type="button" className="meta underline" style={{ padding: "10px 16px" }} onClick={() => setAll(!all)}>{all ? `Montrer seulement ${FIRST} lignes` : `Montrer les ${rows.length} lignes`}</button>}
    </>
  );
}
const Panel = ({ title, id, ...table }) => (
  <div className="panel overflow-x-auto" style={{ padding: 0 }} data-testid={`catalogue-table-${id}`}><h4 className="display" style={{ fontSize: 16, padding: "16px 16px 8px" }}>{title}</h4><Table {...table} /></div>
);

/** Admin > Produits > Statistiques: the stock today, then purchases and sales of a period (permission finance.view). */
export default function AdminCatalogueStats() {
  const api = useAuthedApi();
  const [range, setRange] = useState(thisMonth);
  const [f, setF] = useState(NO_FILTERS);
  const [q, setQ] = useState(""); // f.q once the typing stops
  const [r, setR] = useState(null);
  const [tries, setTries] = useState(0); // read again after a product is changed
  const [start, end] = range;
  useEffect(() => { const t = setTimeout(() => setQ(f.q.trim()), 300); return () => clearTimeout(t); }, [f.q]);
  useEffect(() => {
    if (!start || !end || end < start) return undefined;
    let live = true;
    api("get", "/admin/catalogue/stats", undefined, { params: query({ start, end, category: f.category, supplier: f.supplier, brand: f.brand, q }) }).then((x) => live && setR(x)).catch((e) => live && toast.error(apiError(e)));
    return () => { live = false; };
  }, [api, start, end, f.category, f.supplier, f.brand, q, tries]);
  if (!r) return <div className="empty">Chargement…</div>;
  const { stock: s, purchases: b, sales: v } = r;
  const pick = (k) => (x) => setF((old) => ({ ...old, [k]: x }));
  const filtered = Object.values(f).some((x) => x.length);
  const categories = r.choices.categories.map((c) => [c.slug, c.name]);
  const exportCsv = () => downloadCsv(`statistiques-${r.start}-${r.end}.csv`, [
    ...(filtered ? [["Filtres", categories.filter(([k]) => f.category.includes(k)).map(([, l]) => l).join(", "), f.supplier.join(", "), f.brand.join(", "), f.q], []] : []),
    ["Stock actuel"], ["Produits", s.products], ["Pièces", s.units], ["Valeur au prix d'achat", s.cost_value], ["Valeur au prix de vente", s.sale_value], ["Épuisés", s.out], ["Stock faible", s.low], [],
    ["Du", r.start, "Au", r.end], ["Achats", b.amount], ["Pièces achetées", b.units], ["Ventes", v.amount], ["Pièces vendues", v.units], ["Commandes", v.orders], [],
    ["Date", "Ventes", "Achats", "Pièces vendues"], ...r.series.map((x) => [x.date, x.sales, x.purchases, x.units]), [],
    ["Catégorie", "Produits", "Pièces en stock", "Valeur d'achat", "Valeur de vente"], ...s.categories.map((c) => [c.name || "Sans catégorie", c.products, c.units, c.cost_value, c.sale_value]), [],
    ["Fournisseur", "Bons", "Pièces", "Montant"], ...b.suppliers.map((x) => [x.supplier || "Non précisé", x.orders, x.units, x.amount]), [],
    ["Produit", "Référence", "Vendus", "Ventes", "Stock"], ...v.products.map((x) => [x.name, x.sku, x.units, x.amount, x.stock]), [],
    ["Mouvement de stock", "Entrées", "Sorties"], ...r.moves.map((m) => [STOCK_REASON_LABELS[m.reason] || m.reason, m.in, m.out]),
  ]);
  return (
    <div data-testid="admin-catalogue-stats">
      <div className="orders-toolbar">
        <div className="search orders-search"><Search size={15} /><input placeholder="Un produit : nom, référence, marque…" maxLength={80} value={f.q} onChange={(e) => pick("q")(e.target.value)} data-testid="catalogue-stats-search" /></div>
        <Multi label="Catégories" options={categories} values={f.category} onChange={pick("category")} testid="catalogue-stats-category" />
        <Multi label="Fournisseurs" options={choices(r.choices.suppliers)} values={f.supplier} onChange={pick("supplier")} testid="catalogue-stats-supplier" />
        <Multi label="Marques" options={choices(r.choices.brands)} values={f.brand} onChange={pick("brand")} testid="catalogue-stats-brand" />
        <ClearFilters on={filtered} onClear={() => setF(NO_FILTERS)} testid="catalogue-stats-clear" />
      </div>
      {filtered && <p className="meta mb-3">Tous les chiffres de la page ne comptent que les produits de ce filtre.</p>}
      <h4 className="od-title">Stock aujourd'hui <span className="meta">(sans les produits archivés, quelle que soit la période)</span></h4>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
        <Stat k="Pièces en stock" v={s.units} hint={`${s.products} produit(s)`} />
        <Stat k="Valeur au prix d'achat" v={tnd(s.cost_value)} hint={s.missing_cost ? `${s.missing_cost} produit(s) sans prix d'achat non comptés` : "tous les prix d'achat sont connus"} />
        <Stat k="Valeur au prix de vente" v={tnd(s.sale_value)} hint="prix normaux, sans les promos" />
        <Stat k="À surveiller" v={s.out + s.low} hint={`${s.out} épuisé(s) · ${s.low} en stock faible`} />
      </div>
      <div className="flex justify-between items-start gap-3 flex-wrap"><h4 className="od-title">Achats et ventes</h4>
        <button className="btn btn-ghost btn-sm" onClick={exportCsv} data-testid="catalogue-stats-export"><Download size={13} /> CSV</button></div>
      <PeriodPicker range={range} setRange={setRange} />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
        <Stat k="Ventes" v={tnd(v.amount)} hint={`${v.orders} commande(s) confirmée(s)`} />
        <Stat k="Pièces vendues" v={v.units} hint="retours déduits" />
        <Stat k="Achats" v={tnd(b.amount)} hint={b.missing_cost ? `${b.missing_cost} article(s) sans prix d'achat non comptés` : `${b.orders} bon(s) de commande`} />
        <Stat k="Pièces achetées" v={b.units} hint="bons datés de la période, hors brouillons" />
      </div>
      <div className="panel mb-4">
        <h4 className="display mb-3" style={{ fontSize: 16 }}>Ventes et achats (DT)</h4>
        <div className="viz" role="img" aria-label={`Ventes ${tnd(v.amount)}, achats ${tnd(b.amount)} du ${fmtDate(r.start)} au ${fmtDate(r.end)}`}>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={r.series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barGap={2} barCategoryGap="25%">
              <CartesianGrid vertical={false} stroke="var(--ligne)" />
              <XAxis dataKey="date" tickFormatter={tick} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "var(--ligne)" }} minTickGap={18} />
              <YAxis tickFormatter={(n) => Number(n).toLocaleString("fr-TN")} tick={{ fill: "var(--gris)", fontSize: 11 }} tickLine={false} axisLine={false} width={56} />
              <Tooltip content={<Tip />} cursor={{ fill: "var(--ligne)", fillOpacity: 0.35 }} />
              <Legend formatter={(x) => <span style={{ color: "var(--texte-2)", fontSize: 12 }}>{x}</span>} />
              <Bar dataKey="sales" name="Ventes" fill="var(--viz-1)" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="purchases" name="Achats" fill="var(--viz-2)" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Voir les chiffres</summary><div style={{ maxHeight: 260, overflow: "auto" }}>
          <Table cols={[["date", "Date", (x) => (x.date.length === 7 ? tick(x.date) : fmtDate(x.date))], ["sales", "Ventes", (x) => tnd(x.sales)], ["purchases", "Achats", (x) => tnd(x.purchases)], ["units", "Pièces vendues"]]} rows={r.series.map((x) => ({ ...x, key: x.date }))} /></div></details>
        <p className="meta mt-3">Une vente compte ici à la date de la commande, dès qu'elle est confirmée. Dans Finances, elle compte le jour de la livraison.</p>
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Panel id="products" title="Produits les plus vendus" empty="Aucune vente sur cette période." rows={v.products.map((x) => ({ ...x, key: x.id }))}
          cols={[["name", "Produit", (x) => <div className="flex items-center gap-3">{x.image && <img src={imgUrl(x.image)} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" />}<div><ProductLink id={x.id} onSaved={() => setTries((n) => n + 1)}>{x.name}</ProductLink><div className="meta">{x.sku}</div></div></div>],
            ["units", "Vendus"], ["amount", "Ventes", (x) => tnd(x.amount)], ["stock", "Stock"]]} />
        <Panel id="suppliers" title="Achats par fournisseur" empty="Aucun achat sur cette période." rows={b.suppliers.map((x) => ({ ...x, key: x.supplier, supplier: x.supplier || "Non précisé" }))}
          cols={[["supplier", "Fournisseur"], ["orders", "Bons"], ["units", "Pièces"], ["amount", "Montant", (x) => tnd(x.amount)]]} />
        <Panel id="sold-categories" title="Ventes par catégorie" empty="Aucune vente sur cette période." rows={v.categories.map((c) => ({ ...c, key: c.category, name: c.name || "Sans catégorie" }))}
          cols={[["name", "Catégorie"], ["units", "Vendus"], ["amount", "Ventes", (x) => tnd(x.amount)]]} />
        <Panel id="moves" title="Mouvements de stock" empty="Aucun mouvement sur cette période." rows={r.moves.map((m) => ({ ...m, key: m.reason, label: STOCK_REASON_LABELS[m.reason] || m.reason }))}
          cols={[["label", "Motif"], ["in", "Entrées"], ["out", "Sorties"]]} />
        <Panel id="stock-categories" title="Stock actuel par catégorie" empty="Aucun produit." rows={s.categories.map((c) => ({ ...c, key: c.category, name: c.name || "Sans catégorie" }))}
          cols={[["name", "Catégorie"], ["products", "Produits"], ["units", "Pièces"], ["cost_value", "Valeur d'achat", (x) => tnd(x.cost_value)], ["sale_value", "Valeur de vente", (x) => tnd(x.sale_value)]]} />
      </div>
    </div>
  );
}
