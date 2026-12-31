import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";

/** Header of a table that sorts it. `sort`: the key of the column, « - » first when it goes down. Numbers (`number`, or `right`: aligned right) start with the highest. */
export default function SortTh({ k, sort, onSort, right, number = right, children }) {
  const on = sort.replace("-", "") === k, down = sort.startsWith("-");
  return (
    <th className={right ? "text-right" : ""} aria-sort={on ? (down ? "descending" : "ascending") : "none"}>
      <button type="button" className="th-sort" onClick={() => onSort(on ? (down ? k : `-${k}`) : number ? `-${k}` : k)} title={on && !down ? "Trier en ordre décroissant" : on || !number ? "Trier en ordre croissant" : "Trier en ordre décroissant"} data-testid={`sort-${k}`}>
        {children}{on ? (down ? <ArrowDown size={11} /> : <ArrowUp size={11} />) : <ArrowUpDown size={11} style={{ opacity: 0.45 }} />}</button>
    </th>
  );
}

/** The rows in the order asked; `value(row, key)`. What is unknown stays at the end both ways; without `sort`, nothing moves. */
export const sorted = (rows, sort, value) => {
  if (!sort) return rows;
  const k = sort.replace("-", ""), way = sort.startsWith("-") ? -1 : 1;
  const none = (v) => v === null || v === undefined || v === "";
  return [...rows].sort((a, b) => {
    const x = value(a, k), y = value(b, k);
    if (none(x) || none(y)) return none(x) - none(y);
    return way * (typeof x === "string" ? x.localeCompare(y, "fr", { numeric: true, sensitivity: "base" }) : x - y);
  });
};
