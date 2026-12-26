import { Tag } from "lucide-react";
import { imgUrl } from "@/lib/api";
import { CATEGORY_ICONS } from "@/lib/categoryIcons";

// Dark overlay on the photo, to keep the text readable
const WIDE_SHADE = "linear-gradient(90deg, rgba(var(--noir-rgb),.95) 0%, rgba(var(--noir-rgb),.7) 45%, rgba(var(--noir-rgb),.15) 100%)";
const CARD_SHADE = "linear-gradient(180deg, rgba(var(--noir-rgb),.92) 0%, rgba(var(--noir-rgb),.72) 55%, rgba(var(--noir-rgb),.4) 100%)";

/** A category on the home page; also the preview in Admin > Produits > Catégories. */
export default function CategoryCard({ c, index, active, onClick, testid }) {
  const Icon = CATEGORY_ICONS[c.icon] || Tag;
  const style = c.image ? {
    backgroundImage: `${c.wide ? WIDE_SHADE : CARD_SHADE}, url("${imgUrl(c.image)}")`,
    backgroundSize: "cover", backgroundPosition: `center ${c.image_y ?? 50}%`, backgroundRepeat: "no-repeat",
  } : undefined;
  return (
    <button type="button" className={`cat-card ${c.wide ? "cat-wide" : ""} ${active ? "active" : ""}`} style={style} onClick={onClick} data-testid={testid}>
      <span className="dot" />
      {!c.image && <Icon size={40} strokeWidth={1.3} className="ico" />}
      <span className="num">{String(index + 1).padStart(2, "0")}</span>
      <h3>{c.name} {c.ar && <small>· {c.ar}</small>}</h3>
      <p>{c.description}</p>
      <div className="count">{c.count} produit{c.count > 1 ? "s" : ""}</div>
    </button>
  );
}
