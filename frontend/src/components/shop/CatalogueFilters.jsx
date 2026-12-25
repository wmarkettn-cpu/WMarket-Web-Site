import { useState } from "react";
import * as Popover from "@radix-ui/react-popover";
import * as Dialog from "@radix-ui/react-dialog";
import { ChevronDown, Search, SlidersHorizontal, X } from "lucide-react";
import { FACETS } from "@/lib/filters";

const SEARCH_FROM = 10; // a search box helps in lists longer than this
const plain = (s) => s.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();

const Box = ({ facet, option, selected, onToggle }) => {
  const checked = selected.includes(option.value);
  return (
    <label className={`facet-option ${checked ? "checked" : ""}`}>
      <input type="checkbox" checked={checked} disabled={!checked && option.count === 0}
        onChange={() => onToggle(facet.key, option.value)} data-testid={`filter-${facet.key}-${option.value}`} />
      <span className="facet-name">{option.label}</span>
      <span className="facet-count">{option.count}</span>
    </label>
  );
};

const CheckList = ({ facet, selected, onToggle }) => {
  const [q, setQ] = useState("");
  const list = q.trim() ? facet.options.filter((o) => plain(o.label).includes(plain(q.trim()))) : facet.options;
  return (
    <>
      {(facet.options.length > SEARCH_FROM || q) && (
        <div className="facet-search">
          <Search size={13} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher..." aria-label={`Rechercher : ${facet.label}`} data-testid={`filter-search-${facet.key}`} />
        </div>
      )}
      <div className="facet-list" role="group" aria-label={facet.label}>
        {list.map((o) => <Box key={o.value} facet={facet} option={o} selected={selected} onToggle={onToggle} />)}
        {list.length === 0 && <div className="facet-none">Aucun choix</div>}
      </div>
    </>
  );
};

const Count = ({ n }) => (n > 0 ? <span className="facet-badge">{n}</span> : null);

/** Lists with checkboxes: drop-down lists on a large screen, one side panel on a phone. */
export default function CatalogueFilters({ facets, filters, onToggle, onClear, onReset, total }) {
  const [panel, setPanel] = useState(false);
  const chips = FACETS.flatMap((f) => {
    const options = facets.find((x) => x.key === f.key)?.options || [];
    return filters[f.key].map((value) => ({ key: f.key, value, label: options.find((o) => o.value === value)?.label || value }));
  });

  return (
    <div className="facets" data-testid="catalogue-filters">
      <div className="facet-bar">
        {facets.map((f) => (f.toggle ? (
          <Box key={f.key} facet={f} option={f.options[0]} selected={filters[f.key]} onToggle={onToggle} />
        ) : (
          <Popover.Root key={f.key}>
            <Popover.Trigger className={`facet-btn ${filters[f.key].length ? "active" : ""}`} data-testid={`filter-open-${f.key}`}>
              {f.label} <Count n={filters[f.key].length} /> <ChevronDown size={14} className="chev" />
            </Popover.Trigger>
            <Popover.Portal>
              <Popover.Content className="facet-pop" align="start" sideOffset={6} collisionPadding={12}>
                <CheckList facet={f} selected={filters[f.key]} onToggle={onToggle} />
                <div className="facet-pop-foot">
                  <button onClick={() => onClear(f.key)} disabled={!filters[f.key].length} data-testid={`filter-clear-${f.key}`}>Effacer</button>
                  <Popover.Close className="y">Voir {total} article{total > 1 ? "s" : ""}</Popover.Close>
                </div>
              </Popover.Content>
            </Popover.Portal>
          </Popover.Root>
        )))}
      </div>

      <Dialog.Root open={panel} onOpenChange={setPanel}>
        <Dialog.Trigger className="facet-btn facet-mobile" data-testid="filter-open-panel">
          <SlidersHorizontal size={15} /> Filtrer <Count n={chips.length} />
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Overlay className="overlay" />
          <Dialog.Content className="drawer" aria-describedby={undefined} data-testid="filter-panel">
            <div className="drawer-head">
              <Dialog.Title asChild><h3><SlidersHorizontal size={18} /> Filtrer</h3></Dialog.Title>
              <Dialog.Close aria-label="Fermer" data-testid="filter-close-panel"><X size={20} /></Dialog.Close>
            </div>
            <div className="drawer-body">
              {facets.map((f) => (f.toggle ? (
                <Box key={f.key} facet={f} option={f.options[0]} selected={filters[f.key]} onToggle={onToggle} />
              ) : (
                <details key={f.key} className="facet-section">
                  <summary data-testid={`filter-section-${f.key}`}>{f.label} <Count n={filters[f.key].length} /> <ChevronDown size={16} className="chev" /></summary>
                  <CheckList facet={f} selected={filters[f.key]} onToggle={onToggle} />
                </details>
              )))}
            </div>
            <div className="drawer-foot facet-panel-foot">
              <button className="btn btn-ghost btn-sm" onClick={onReset} disabled={!chips.length}>Tout effacer</button>
              <Dialog.Close className="btn btn-primary btn-sm" data-testid="filter-apply">Voir {total} article{total > 1 ? "s" : ""}</Dialog.Close>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {chips.length > 0 && (
        <div className="facet-chips" data-testid="filter-chips">
          {chips.map((c) => (
            <button key={`${c.key}-${c.value}`} className="facet-chip" onClick={() => onToggle(c.key, c.value)} aria-label={`Retirer le filtre ${c.label}`} data-testid={`filter-chip-${c.key}-${c.value}`}>
              {c.label} <X size={12} />
            </button>
          ))}
          <button className="facet-reset" onClick={onReset} data-testid="filter-reset">Tout effacer</button>
        </div>
      )}
    </div>
  );
}
