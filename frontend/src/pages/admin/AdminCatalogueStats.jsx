import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, Search, X } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import PeriodPicker, { thisMonth, tick } from "@/pages/admin/PeriodPicker";
import { downloadCsv } from "@/pages/admin/orderUtils";
import { useAuthedApi, apiError, fmtDate, imgUrl, tnd, STOCK_REASON_LABELS } from "@/lib/api";
import ProductLink from "@/pages/admin/ProductLink";

const NO_FILTERS = { category: "", supplier: "", q: "" };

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

const Table = ({ title, head, rows, empty }) => (
  <div className="panel overflow-x-auto" style={{ padding: 0 }}>
    <h4 className="display" style={{ fontSize: 16, padding: "16px 16px 8px" }}>{title}</h4>
    <table className="table">
      <thead><tr>{head.map((h, i) => <th key={h} className={i ? "text-right" : ""}>{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => <tr key={r[0]}>{r.slice(1).map((c, i) => <td key={i} className={i ? "mono text-right whitespace-nowrap" : ""}>{c}</td>)}</tr>)}
        {!rows.length && <tr><td colSpan={head.length} className="meta text-center" style={{ padding: 24 }}>{empty}</td></tr>}
      </tbody>
    </table>
  </div>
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
    api("get", "/admin/catalogue/stats", undefined, { params: { start, end, category: f.category, supplier: f.supplier, q } }).then((x) => live && setR(x)).catch((e) => live && toast.error(apiError(e)));
    return () => { live = false; };
  }, [api, start, end, f.category, f.supplier, q, tries]);
  if (!r) return <div className="empty">Chargement…</div>;
  const { stock: s, purchases: b, sales: v } = r;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const filtered = f.category || f.supplier || f.q;
  const categoryName = r.choices.categories.find((c) => c.slug === f.category)?.name || "";
  const exportCsv = () => downloadCsv(`statistiques-${r.start}-${r.end}.csv`, [
    ...(filtered ? [["Filtres", categoryName, f.supplier, f.q], []] : []),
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
        <div className="search orders-search"><Search size={15} /><input placeholder="Un produit : nom, référence, marque…" maxLength={80} value={f.q} onChange={set("q")} data-testid="catalogue-stats-search" /></div>
        <select className="input orders-select" value={f.category} onChange={set("category")} aria-label="Catégorie" data-testid="catalogue-stats-category"><option value="">Toutes catégories</option>{r.choices.categories.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}</select>
        <select className="input orders-select" value={f.supplier} onChange={set("supplier")} aria-label="Fournisseur" data-testid="catalogue-stats-supplier"><option value="">Tous les fournisseurs</option>{r.choices.suppliers.map((x) => <option key={x} value={x}>{x}</option>)}</select>
        {filtered && <button className="icon-btn" onClick={() => setF(NO_FILTERS)} title="Effacer les filtres" data-testid="catalogue-stats-clear"><X size={15} /></button>}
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
        <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Voir les chiffres</summary>
          <div style={{ maxHeight: 260, overflow: "auto" }}><table className="table"><thead><tr><th>Date</th><th className="text-right">Ventes</th><th className="text-right">Achats</th><th className="text-right">Pièces vendues</th></tr></thead>
            <tbody>{r.series.map((x) => <tr key={x.date}><td>{x.date.length === 7 ? tick(x.date) : fmtDate(x.date)}</td><td className="mono text-right">{tnd(x.sales)}</td><td className="mono text-right">{tnd(x.purchases)}</td><td className="mono text-right">{x.units}</td></tr>)}</tbody></table></div></details>
        <p className="meta mt-3">Une vente compte ici à la date de la commande, dès qu'elle est confirmée. Dans Finances, elle compte le jour de la livraison.</p>
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Table title="Produits les plus vendus" head={["Produit", "Vendus", "Ventes", "Stock"]} empty="Aucune vente sur cette période."
          rows={v.products.map((x) => [x.id, <div className="flex items-center gap-3">{x.image && <img src={imgUrl(x.image)} alt="" className="w-10 h-10 object-cover rounded-sm bg-white" />}<div><ProductLink id={x.id} onSaved={() => setTries((n) => n + 1)}>{x.name}</ProductLink><div className="meta">{x.sku}</div></div></div>, x.units, tnd(x.amount), x.stock])} />
        <Table title="Achats par fournisseur" head={["Fournisseur", "Bons", "Pièces", "Montant"]} empty="Aucun achat sur cette période."
          rows={b.suppliers.map((x) => [x.supplier, x.supplier || "Non précisé", x.orders, x.units, tnd(x.amount)])} />
        <Table title="Ventes par catégorie" head={["Catégorie", "Vendus", "Ventes"]} empty="Aucune vente sur cette période."
          rows={v.categories.map((c) => [c.category, c.name || "Sans catégorie", c.units, tnd(c.amount)])} />
        <Table title="Mouvements de stock" head={["Motif", "Entrées", "Sorties"]} empty="Aucun mouvement sur cette période."
          rows={r.moves.map((m) => [m.reason, STOCK_REASON_LABELS[m.reason] || m.reason, m.in, m.out])} />
        <Table title="Stock actuel par catégorie" head={["Catégorie", "Produits", "Pièces", "Valeur d'achat", "Valeur de vente"]} empty="Aucun produit."
          rows={s.categories.map((c) => [c.category, c.name || "Sans catégorie", c.products, c.units, tnd(c.cost_value), tnd(c.sale_value)])} />
      </div>
    </div>
  );
}
