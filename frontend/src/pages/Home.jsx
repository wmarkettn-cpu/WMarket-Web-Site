import { useEffect, useState } from "react";
import { useLocation, useSearchParams, useNavigate } from "react-router-dom";
import axios from "axios";
import * as Icons from "lucide-react";
import { Truck, Tag } from "lucide-react";
import { API } from "@/lib/api";
import Marquee from "@/components/shop/Marquee";
import Catalogue from "@/components/shop/Catalogue";
import Reviews from "@/components/shop/Reviews";
import { NO_FILTERS } from "@/lib/filters";

const HERO_IMG = "/logo-512.png";
const CAT_DESC = {
  chaussures: "Sneakers de grandes marques, jamais portées ou en occasion contrôlée.",
  electronique: "Casques, montres connectées et gadgets du quotidien, garantis.",
  mode: "Sacs, lunettes et accessoires pour compléter chaque look.",
  // maison: "Cafetières, blenders et indispensables pour la cuisine.",
  beaute: "Parfums et coffrets soin pour elle et pour lui.",
  sport: "Équipement pour s'entraîner à la maison ou en salle.",
  // enfants: "Jouets d'éveil et idées cadeaux pour les petits.",
};

// Background photo of each category card (files in frontend/public), with a dark overlay to keep the text readable
const CAT_IMG = {
  chaussures: { src: "/chaussures-bg.jpg", pos: "center 60%" },
  electronique: { src: "/cat-electronique.webp", pos: "center" },
  mode: { src: "/cat-mode.webp", pos: "center" },
  beaute: { src: "/cat-beaute.webp", pos: "center 40%" },
  sport: { src: "/cat-sport.webp", pos: "center 70%" },
};
const WIDE_SHADE = "linear-gradient(90deg, rgba(var(--noir-rgb),.95) 0%, rgba(var(--noir-rgb),.7) 45%, rgba(var(--noir-rgb),.15) 100%)";
const CARD_SHADE = "linear-gradient(180deg, rgba(var(--noir-rgb),.92) 0%, rgba(var(--noir-rgb),.72) 55%, rgba(var(--noir-rgb),.4) 100%)";
const catBg = (slug) => {
  const img = CAT_IMG[slug];
  if (!img) return undefined;
  return {
    backgroundImage: `${slug === "chaussures" ? WIDE_SHADE : CARD_SHADE}, url(${img.src})`,
    backgroundSize: "cover",
    backgroundPosition: img.pos,
    backgroundRepeat: "no-repeat",
  };
};
const Hero = () => (
  <section className="hero" data-testid="hero-section">
    <div className="wrap hero-grid">
      <div>
        <span className="eyebrow">Nouveau · livraison partout en Tunisie</span>
        <h1>Ça y est,<br /><span className="stroke">WMarket</span><br />débarque !</h1>
        <p>Tout ce qu'il te faut, au même endroit. Électronique, mode, maison, beauté — des prix en dinars, livrés chez toi et payés à la livraison.</p>
        <div className="hero-cta">
          {/* <a href="#catalogue" className="btn btn-primary" data-testid="hero-catalogue-button"><ShoppingBag size={15} /> Voir le catalogue</a> */}
          {/* <a href="#comment" className="btn btn-ghost" data-testid="hero-how-button">Comment ça marche</a> */}
        </div>
      </div>
      <div className="stamp-stage">
        <img src={HERO_IMG} alt="WMARKET" width="512" height="512" className="hero-logo" />
      </div>
    </div>
  </section>
);

const Categories = ({ cats, active, onPick }) => (
  <section className="section" id="categories">
    <div className="wrap">
      <span className="eyebrow">cinq univers</span>
      <h2 className="section-title">Choisis ta catégorie</h2>
      <div className="cat-grid">
        {cats.map((c, i) => {
          const Icon = Icons[c.icon] || Tag;
          return (
          /*   <button key={c.slug} className={`cat-card ${c.slug === "chaussures" ? "cat-wide" : ""} ${active === c.slug ? "active" : ""}`} onClick={() => onPick(c.slug)} data-testid={`category-card-${c.slug}`}>
              <span className="dot" />
              <Icon size={40} strokeWidth={1.3} className="ico" />
              <span className="num">{String(i + 1).padStart(2, "0")}</span>
              <h3>{c.name} <small>· {c.ar}</small></h3>
              <p>{CAT_DESC[c.slug]}</p>
              <div className="count">{c.count} produits</div>
            </button> */
            <button
  key={c.slug}
  className={`cat-card ${c.slug === "chaussures" ? "cat-wide" : ""} ${active === c.slug ? "active" : ""}`}
  style={catBg(c.slug)}
  onClick={() => onPick(c.slug)}
  data-testid={`category-card-${c.slug}`}
>
  <span className="dot" />
  {!CAT_IMG[c.slug] && <Icon size={40} strokeWidth={1.3} className="ico" />}
  <span className="num">{String(i + 1).padStart(2, "0")}</span>
  <h3>{c.name} <small>· {c.ar}</small></h3>
  <p>{CAT_DESC[c.slug]}</p>
  <div className="count">{c.count} produits</div>
</button>
          );
        })}
      </div>
      <div className="promo" data-testid="promo-banner">
        <div>
          <h3>Livraison gratuite<br />dès 500 DT</h3>
          <p><Truck size={14} className="inline mr-2" />Partout en Tunisie · paiement en espèces à la réception</p>
        </div>
        <a href="#catalogue" className="btn" data-testid="promo-shop-button">J'en profite</a>
      </div>
    </div>
  </section>
);

const Steps = () => (
  <section className="section" id="comment">
    <div className="wrap">
      <span className="eyebrow">Simple & rapide</span>
      <h2 className="section-title">Comment ça marche</h2>
      <div className="steps">
        {[["Choisis", "Ajoute tes produits au panier, choisis la couleur ou la taille."],
          ["Commande", "Crée ton compte, indique ton adresse et ton gouvernorat."],
          ["Paie à la livraison", "Tu reçois ta commande sous 24–72h et tu paies en espèces."]].map(([t, d], i) => (
          <div className="step" key={t}><div className="n">0{i + 1}</div><h4>{t}</h4><p>{d}</p></div>
        ))}
      </div>
    </div>
  </section>
);

// Kept while the client browses the site, so that coming back from a product page finds the same list
let saved = { q: "", filters: NO_FILTERS, sort: "new" };

export default function Home() {
  const [cats, setCats] = useState([]);
  const [params] = useSearchParams();
  const q = params.get("q") || "";
  const [view, setView] = useState(saved);
  // A new search starts without filters
  const filters = view.q === q ? view.filters : NO_FILTERS;
  const { sort } = view;
  const { hash } = useLocation();
  const navigate = useNavigate();

  useEffect(() => { saved = view; }, [view]);
  useEffect(() => { axios.get(`${API}/categories`).then((r) => setCats(r.data)); }, []);
  useEffect(() => {
    if (hash) setTimeout(() => document.querySelector(hash)?.scrollIntoView({ behavior: "smooth" }), 80);
  }, [hash, q]);

  const setFilters = (next) => setView((v) => ({
    ...v, q, filters: typeof next === "function" ? next(v.q === q ? v.filters : NO_FILTERS) : next,
  }));

  // A category card shows that category alone; a second click shows everything again
  const active = filters.category.length === 1 ? filters.category[0] : "";
  const pick = (slug) => {
    setFilters({ ...NO_FILTERS, category: slug === active ? [] : [slug] });
    setTimeout(() => document.querySelector("#catalogue")?.scrollIntoView({ behavior: "smooth" }), 80);
  };

  return (
    <div data-testid="home-page">
      <Hero />
      <Marquee />
      <Categories cats={cats} active={active} onPick={pick} />
      <Catalogue cats={cats} q={q} filters={filters} setFilters={setFilters} sort={sort}
        setSort={(next) => setView((v) => ({ ...v, sort: next }))} onClearSearch={() => navigate("/#catalogue")} />
      <Reviews />
      <Steps />
    </div>
  );
}
