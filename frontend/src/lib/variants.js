// Products that are the same model in different sizes are separate products (each with its
// own stock). They are shown together: one card, one size row, sold-out sizes struck through.

const norm = (s) => String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();

export const groupKey = (p) => [p.category, norm(p.brand), norm(p.name), p.condition || "neuf", p.gender || ""].join("|");

const bySize = (a, b) => {
  const x = parseFloat(a.size), y = parseFloat(b.size);
  return Number.isNaN(x) || Number.isNaN(y) ? 0 : x - y;
};

/** [{ size, product, available }] for a list of variants; a size offered by several variants
 *  points to one that is in stock. */
export function sizesOf(variants) {
  const map = new Map();
  for (const p of variants) {
    for (const size of p.options || []) {
      const available = p.stock > 0;
      if (!map.has(size) || (available && !map.get(size).available)) map.set(size, { size, product: p, available });
    }
  }
  return [...map.values()].sort(bySize);
}

/** Groups a product list, keeping the order in which each group first appears. */
export function groupProducts(products) {
  const groups = new Map();
  for (const p of products || []) {
    const k = groupKey(p);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(p);
  }
  return [...groups.entries()].map(([key, variants]) => ({ key, variants }));
}
