// Catalogue filters: several values can be ticked in each criterion.
// Values of the same criterion add up (Nike OR Puma); criteria combine (Nike AND size 42).
import { GENDERS, matchesGender } from "@/lib/api";

const trim = (s) => String(s || "").trim();
// "PUMA", "Puma " and "puma" are one brand, and so are "U.S. Polo Assn" and "U.S. Polo Assn."
const brandKey = (s) => trim(s).normalize("NFKD").replace(/[^\p{L}\p{N}]/gu, "").toLowerCase();

const PRICES = [[0, 100], [100, 200], [200, 300], [300, 500], [500, Infinity]];
const priceLabel = ([min, max]) => (min === 0 ? `Moins de ${max} DT` : max === Infinity ? `${min} DT et plus` : `${min} – ${max} DT`);

const LETTERS = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "2XL", "XXXL", "3XL", "4XL"];
// Numbers first (36, 37.5...), then S / M / L..., then the rest
const sizeRank = (s) => {
  if (/^\d+([.,]\d+)?$/.test(s)) return [0, parseFloat(s.replace(",", "."))];
  const i = LETTERS.indexOf(s.toUpperCase());
  return i >= 0 ? [1, i] : [2, 0];
};
const bySize = (a, b) => {
  const [x, i] = sizeRank(a.value), [y, j] = sizeRank(b.value);
  return x - y || i - j || a.label.localeCompare(b.label, "fr");
};
const byLabel = (a, b) => a.label.localeCompare(b.label, "fr", { sensitivity: "base" });

/** One criterion: `options(products)` lists its [value, label] pairs, `match` tests one product with one value.
 *  `min`: hidden when the catalogue offers fewer choices than that. `toggle`: a single box to tick. */
export const FACETS = [
  { key: "category", label: "Catégorie", options: (_, cats) => cats.map((c) => [c.slug, c.name]), match: (p, v) => p.category === v },
  { key: "subcategory", label: "Type", options: (ps) => ps.map((p) => [trim(p.subcategory), trim(p.subcategory)]), sort: byLabel, match: (p, v) => trim(p.subcategory) === v },
  { key: "gender", label: "Genre", options: () => GENDERS, match: matchesGender },
  // Only sizes still in stock
  { key: "size", label: "Taille / Pointure", options: (ps) => ps.flatMap((p) => (p.stock > 0 ? p.options || [] : []).map((o) => [o, o])), sort: bySize, match: (p, v) => p.stock > 0 && !!p.options?.includes(v) },
  { key: "brand", label: "Marque", options: (ps) => ps.map((p) => [brandKey(p.brand), trim(p.brand)]), sort: byLabel, match: (p, v) => brandKey(p.brand) === v },
  { key: "price", label: "Prix", options: () => PRICES.map((r) => [String(r[0]), priceLabel(r)]), match: (p, v) => { const [min, max] = PRICES.find((r) => String(r[0]) === v); return p.price >= min && p.price < max; } },
  { key: "condition", label: "État", min: 2, options: () => [["neuf", "Neuf / jamais porté"], ["occasion", "Occasion"]], match: (p, v) => (p.condition === "occasion") === (v === "occasion") },
  { key: "promo", label: "En promotion", toggle: true, options: () => [["1", "En promotion"]], match: (p) => !!p.old_price },
  { key: "stock", label: "En stock", toggle: true, options: () => [["1", "En stock"]], match: (p) => p.stock > 0 },
];

export const NO_FILTERS = Object.fromEntries(FACETS.map((f) => [f.key, []]));

const passes = (p, filters, except) =>
  FACETS.every((f) => f.key === except || !filters[f.key].length || filters[f.key].some((v) => f.match(p, v)));

/** Models with at least one variant that meets every criterion at once, with that variant's matching
 *  size as `size` (the one the card selects first). */
export function applyFilters(groups, filters) {
  const active = FACETS.some((f) => filters[f.key].length);
  if (!active) return groups;
  return groups.flatMap((g) => {
    const hits = g.variants.filter((p) => passes(p, filters));
    if (!hits.length) return [];
    const hit = hits.find((p) => p.stock > 0) || hits[0];
    const size = (hit.options || []).find((o) => !filters.size.length || filters.size.includes(o));
    return [{ ...g, size }];
  });
}

/** The criteria to show, each with its choices and the number of models each choice would give
 *  with the other criteria kept. Choices that give nothing are left out, unless ticked. */
export function buildFacets(groups, products, cats, filters) {
  return FACETS.flatMap((f) => {
    const labels = new Map();
    for (const [value, label] of f.options(products, cats)) if (value && !labels.has(value)) labels.set(value, label);
    const all = [...labels].map(([value, label]) => ({ value, label })).filter((o) => products.some((p) => f.match(p, o.value)));
    if (all.length < (f.min || 1) && !filters[f.key].length) return [];
    if (f.sort) all.sort(f.sort);
    const options = all
      .map((o) => ({ ...o, count: groups.filter((g) => g.variants.some((p) => f.match(p, o.value) && passes(p, filters, f.key))).length }))
      .filter((o) => f.toggle || o.count > 0 || filters[f.key].includes(o.value));
    return [{ key: f.key, label: f.label, toggle: f.toggle, options }];
  });
}
