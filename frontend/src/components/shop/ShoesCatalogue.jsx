import { useEffect, useMemo, useState } from "react";
import axios from "axios";
import { Ruler, Tag, Users } from "lucide-react";
import { API, GENDERS, matchesGender } from "@/lib/api";
import ProductCard from "@/components/shop/ProductCard";
import { groupProducts } from "@/lib/variants";

const CONDITIONS = [["", "Tous"], ["neuf", "Jamais porté"], ["occasion", "Occasion"]];
const uniq = (arr) => [...new Set(arr)];

export default function ShoesCatalogue() {
  const [all, setAll] = useState([]);
  const [condition, setCondition] = useState("");
  const [size, setSize] = useState("");
  const [brand, setBrand] = useState("");
  const [gender, setGender] = useState("");

  useEffect(() => { axios.get(`${API}/products`, { params: { category: "chaussures", limit: 200 } }).then((r) => setAll(r.data)); }, []);

  const sizes = useMemo(() => uniq(all.flatMap((p) => p.options || [])).sort((a, b) => parseFloat(a) - parseFloat(b)), [all]);
  const brands = useMemo(() => uniq(all.map((p) => p.brand.trim())).sort(), [all]);
  const groups = useMemo(() => groupProducts(all), [all]);
  // Condition, gender and brand are the same for every size of a model; a size filter keeps
  // the models that still have that size in stock.
  const shown = groups.filter(({ variants: [p], variants }) =>
    (!condition || (condition === "occasion" ? p.condition === "occasion" : p.condition !== "occasion")) &&
    matchesGender(p, gender) &&
    (!size || variants.some((v) => v.stock > 0 && v.options?.includes(size))) &&
    (!brand || p.brand.trim().toLowerCase() === brand.toLowerCase()));

  return (
    <section className="section" id="chaussures" data-testid="shoes-section">
      <div className="wrap">
        <span className="eyebrow">Catalogue</span>
        <h2 className="section-title">Toutes les paires</h2>
        <div className="pills">
          {CONDITIONS.map(([k, l]) => (
            <button key={k} className={`pill ${condition === k ? "active" : ""}`} onClick={() => setCondition(k)} data-testid={`shoes-condition-${k || "all"}`}>{l}</button>
          ))}
        </div>
        <div className="filter-label mt-6"><Users size={12} /> Genre</div>
        <div className="pills">
          <button className={`pill pill-sm ${!gender ? "active" : ""}`} onClick={() => setGender("")} data-testid="shoes-gender-all">Tous</button>
          {GENDERS.map(([k, l]) => (
            <button key={k} className={`pill pill-sm ${gender === k ? "active" : ""}`} onClick={() => setGender(k)} data-testid={`shoes-gender-${k}`}>{l}</button>
          ))}
        </div>
        <div className="filter-label"><Ruler size={12} /> Pointure</div>
        <div className="pills">
          <button className={`pill pill-sm ${!size ? "active" : ""}`} onClick={() => setSize("")} data-testid="shoes-size-all">Tous</button>
          {sizes.map((s) => (
            <button key={s} className={`pill pill-sm ${size === s ? "active" : ""}`} onClick={() => setSize(s)} data-testid={`shoes-size-${s}`}>{s}</button>
          ))}
        </div>
        <div className="filter-label"><Tag size={12} /> Marque</div>
        <div className="pills">
          <button className={`pill pill-sm ${!brand ? "active" : ""}`} onClick={() => setBrand("")} data-testid="shoes-brand-all">Toutes</button>
          {brands.map((b) => (
            <button key={b} className={`pill pill-sm ${brand === b ? "active" : ""}`} onClick={() => setBrand(b)} data-testid={`shoes-brand-${b}`}>{b}</button>
          ))}
        </div>
        {shown.length === 0 && <div className="empty" data-testid="shoes-empty">Aucune paire ne correspond.</div>}
        <div className="grid-products" data-testid="shoes-grid">
          {shown.map((g, i) => <ProductCard key={g.key} product={g.variants[0]} variants={g.variants} size={size} index={i} />)}
        </div>
      </div>
    </section>
  );
}
