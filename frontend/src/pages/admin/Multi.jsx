import { useState } from "react";
import { ChevronDown, Search, X } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

/** Filter with several choices: nothing ticked keeps everything. `options`: [[value, label]]; `values`: the ones ticked. */
export default function Multi({ label, options, values, onChange, testid }) {
  const [q, setQ] = useState("");
  const names = Object.fromEntries(options);
  const all = [...options, ...values.filter((v) => !(v in names)).map((v) => [v, v || "—"])]; // a value chosen stays visible, to be unticked
  const text = q.trim().toLowerCase();
  const shown = text ? all.filter(([, l]) => l.toLowerCase().includes(text)) : all;
  const title = !values.length ? label : values.length === 1 ? names[values[0]] || values[0] : `${label} (${values.length})`;
  return (
    <Popover onOpenChange={() => setQ("")}>
      <PopoverTrigger asChild>
        <button type="button" className={`input orders-select multi ${values.length ? "filter-on" : ""}`} aria-label={`Filtrer : ${label}`} title={values.length ? values.map((v) => names[v] || v || "—").join(", ") : label} data-testid={testid}><span>{title}</span><ChevronDown size={13} /></button>
      </PopoverTrigger>
      <PopoverContent align="start" collisionPadding={8} className="multi-pop" data-testid={`${testid}-list`}>
        {options.length > 8 && <div className="search mb-2"><Search size={14} /><input autoFocus placeholder="Chercher…" value={q} onChange={(e) => setQ(e.target.value)} aria-label={`Chercher : ${label}`} /></div>}
        <div className="multi-list">
          {shown.map(([v, l]) => (
            <label key={v} className="check"><input type="checkbox" checked={values.includes(v)} onChange={() => onChange(values.includes(v) ? values.filter((x) => x !== v) : [...values, v])} />{l}</label>
          ))}
          {!shown.length && <div className="meta">Aucun choix</div>}
        </div>
        {values.length > 0 && <button type="button" className="meta underline mt-2" onClick={() => onChange([])}>Tout décocher</button>}
      </PopoverContent>
    </Popover>
  );
}

/** Puts back every filter and the usual order. */
export const ClearFilters = ({ on, onClear, testid }) => (on ? <button type="button" className="icon-btn" onClick={onClear} title="Effacer les filtres et le tri" data-testid={testid}><X size={15} /></button> : null);

/** Choices made of plain words (brands, suppliers…): `rows` may repeat them. */
export const choices = (rows, none) => {
  const known = [...new Set(rows)];
  return [...(none && known.some((x) => !x) ? [["", none]] : []), ...known.filter(Boolean).sort((a, b) => a.localeCompare(b, "fr", { numeric: true, sensitivity: "base" })).map((x) => [x, x])];
};

/** Is this value kept by the filter? */
export const passes = (values, value) => !values.length || values.includes(value || "");

/** Parameters of a request: a list is sent as the same name several times, what is empty is left out. */
export const query = (params) => {
  const out = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => [v].flat().forEach((x) => x !== "" && x !== undefined && x !== null && out.append(k, x)));
  return out;
};
