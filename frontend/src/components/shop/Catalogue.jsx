import { useEffect, useMemo, useState } from "react";
import axios from "axios";
import { API } from "@/lib/api";
import { applyFilters, buildFacets, NO_FILTERS } from "@/lib/filters";
import { groupProducts } from "@/lib/variants";
import ProductCard from "@/components/shop/ProductCard";
import CatalogueFilters from "@/components/shop/CatalogueFilters";

const SORTS = [["new", "Nouveautés"], ["price_asc", "Prix croissant"], ["price_desc", "Prix décroissant"]];

/** `filters` / `setFilters`: the ticked values of each criterion (see lib/filters). */
export default function Catalogue({ cats, q, filters, setFilters, sort, setSort, onClearSearch }) {
  const [products, setProducts] = useState(null);

  // The whole list is loaded once (200 is the API maximum); filters and sorting are then instant
  useEffect(() => {
    let current = true;
    axios.get(`${API}/products`, { params: { q: q || undefined, limit: 200 } }).then((r) => { if (current) setProducts(r.data); });
    return () => { current = false; };
  }, [q]);

  const groups = useMemo(() => {
    const list = [...(products || [])];
    if (sort !== "new") list.sort((a, b) => (sort === "price_asc" ? a.price - b.price : b.price - a.price));
    return groupProducts(list);
  }, [products, sort]);
  const shown = useMemo(() => applyFilters(groups, filters), [groups, filters]);
  const facets = useMemo(() => buildFacets(groups, products || [], cats, filters), [groups, products, cats, filters]);

  const toggle = (key, value) => setFilters((f) => ({ ...f, [key]: f[key].includes(value) ? f[key].filter((v) => v !== value) : [...f[key], value] }));
  const reset = () => setFilters(NO_FILTERS);

  return (
    <section className="section" id="catalogue" data-testid="catalogue-section">
      <div className="wrap">
        <span className="eyebrow">Catalogue</span>
        <h2 className="section-title">{q ? `Résultats : « ${q} »` : "Tous les produits"}</h2>
        {q && <button className="pill mb-4" onClick={onClearSearch} data-testid="clear-search-button">Effacer la recherche ×</button>}
        <CatalogueFilters facets={facets} filters={filters} onToggle={toggle} onReset={reset} total={shown.length}
          onClear={(key) => setFilters((f) => ({ ...f, [key]: [] }))} />
        {products && (
          <div className="facet-summary">
            <span aria-live="polite" data-testid="catalogue-count">{shown.length} article{shown.length > 1 ? "s" : ""}</span>
            <select className="input" value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Trier" data-testid="catalogue-sort">
              {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
        )}
        {products && shown.length === 0 && <div className="empty" data-testid="catalogue-empty">Aucun produit trouvé.</div>}
        <div className="grid-products" data-testid="product-grid">
          {shown.map((g, i) => <ProductCard key={g.key} product={g.variants[0]} variants={g.variants} size={g.size} index={i} />)}
        </div>
      </div>
    </section>
  );
}
