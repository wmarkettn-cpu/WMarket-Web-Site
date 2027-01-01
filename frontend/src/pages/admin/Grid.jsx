import { useState } from "react";
import { Search } from "lucide-react";
import Multi, { ClearFilters, choices } from "@/pages/admin/Multi";
import { sorted } from "@/pages/admin/SortTh";
import { tnd } from "@/lib/api";

/** Filter by month, the latest first. `of`: the date of a row. */
export const byMonth = (of, label = "Mois") => ({
  k: "month", label, of: (r) => (of(r) || "").slice(0, 7), latest: true,
  name: (m) => (m ? new Date(`${m}-15T12:00:00`).toLocaleDateString("fr-FR", { month: "long", year: "numeric" }) : "Sans date"),
});

/** Search, filters with several choices and sorting of a table whose rows are all on the page.
 * `search(row)`: the words looked in. `filters`: [{ k, label, of(row), name?(value), options? }]; `of` may give several values.
 * `value(row, key)`: what a column is sorted by. The choices offered are the ones found in the rows. */
export function useGrid(rows, { search, filters, value = (r, k) => r[k] }) {
  const [q, setQ] = useState("");
  const [picks, setPicks] = useState({});
  const [sort, setSort] = useState("");
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const keeps = (r) => {
    const text = search(r).filter(Boolean).join(" ").toLowerCase();
    return words.every((w) => text.includes(w)) && filters.every(({ k, of }) => !picks[k]?.length || [of(r)].flat().some((v) => picks[k].includes(v || "")));
  };
  const bars = filters.map((x) => {
    const known = choices(rows.flatMap((r) => [x.of(r)].flat()), x.none || "—").map(([v, l]) => [v, x.name ? x.name(v) : l]);
    return { ...x, options: x.options || (x.latest ? known.reverse() : known), values: picks[x.k] || [], onChange: (v) => setPicks((s) => ({ ...s, [x.k]: v })) };
  });
  const filtered = !!words.length || Object.values(picks).some((v) => v.length);
  return { shown: sorted(rows.filter(keeps), sort, value), q, setQ, sort, setSort, bars, filtered, on: filtered || !!sort, clear: () => { setQ(""); setPicks({}); setSort(""); } };
}

/** The search and the filters above a table. */
export const GridBar = ({ g, placeholder, testid, children }) => (
  <div className="orders-toolbar" data-testid={`${testid}-filters`}>
    <div className="search orders-search"><Search size={15} /><input placeholder={placeholder} aria-label={placeholder} maxLength={80} value={g.q} onChange={(e) => g.setQ(e.target.value)} data-testid={`${testid}-search`} /></div>
    {g.bars.map((b) => <Multi key={b.k} label={b.label} options={b.options} values={b.values} onChange={b.onChange} testid={`${testid}-${b.k}`} />)}
    <ClearFilters on={g.on} onClear={g.clear} testid={`${testid}-clear`} />
    {children}
  </div>
);

/** Rows ticked, then hidden by a filter: they are left out of the operation, and the page says so. */
export const HiddenTicks = ({ n }) => (n > 0 ? <div className="meta mb-3">{n} ligne(s) cochée(s) masquée(s) par les filtres : non comptée(s).</div> : null);

/** What a client has not finished paying on credit, under an order. */
export const CreditLeft = ({ credit }) => (credit ? <div className="meta trend-bad" data-testid={`credit-left-${credit.number}`}>Crédit {credit.number} : manque {tnd(credit.rest)}</div> : null);

export const add = (rows, value) => Math.round(rows.reduce((n, r) => n + (value(r) || 0), 0) * 1000) / 1000;
