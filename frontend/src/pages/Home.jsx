import { useEffect, useState } from "react";
import { useLocation, useSearchParams, useNavigate } from "react-router-dom";
import axios from "axios";
import { Truck } from "lucide-react";
import { API } from "@/lib/api";
import Marquee from "@/components/shop/Marquee";
import WMark from "@/components/shop/WMark";
import CategoryCard from "@/components/shop/CategoryCard";
import Catalogue from "@/components/shop/Catalogue";
import AppBadge from "@/components/shop/AppBadge";
import Reviews from "@/components/shop/Reviews";
import { NO_FILTERS } from "@/lib/filters";

const HERO_IMG = "/logo-512.png";
const Hero = () => (
  <section className="hero" data-testid="hero-section">
    <div className="wrap hero-grid">
      <div>
        <span className="eyebrow">Nouveau · livraison partout en Tunisie</span>
        <h1>Ça y est,<br /><span className="sr-only">WMarket</span><span className="stroke" aria-hidden="true"><WMark outline />Market</span><br />débarque !</h1>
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
      <span className="eyebrow">{cats.length > 1 ? `${cats.length} univers` : "Notre univers"}</span>
      <h2 className="section-title">Choisis ta catégorie</h2>
      <div className="cat-grid">
        {cats.map((c, i) => <CategoryCard key={c.slug} c={c} index={i} active={active === c.slug} onClick={() => onPick(c.slug)} testid={`category-card-${c.slug}`} />)}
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

const AppBanner = () => (
  <section className="section">
    <div className="wrap">
      <div className="app-banner" data-testid="app-banner">
        <div><h3>WMARKET dans ton téléphone</h3><p>L'application de la boutique, pour Android et iPhone.</p></div>
        <div className="app-badges"><AppBadge phone="android" testid="app-banner-android" /><AppBadge phone="iphone" testid="app-banner-iphone" /></div>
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
  const { hash, key } = useLocation();
  const navigate = useNavigate();

  useEffect(() => { saved = view; }, [view]);
  useEffect(() => { axios.get(`${API}/categories`).then((r) => setCats(r.data)); }, []);
  useEffect(() => {
    if (hash) setTimeout(() => document.querySelector(hash)?.scrollIntoView({ behavior: "smooth" }), 80);
  }, [hash, q, key]); // key: a second click on the same link scrolls again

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
      <Categories cats={cats.filter((c) => c.on_home !== false)} active={active} onPick={pick} />
      <Catalogue cats={cats} q={q} filters={filters} setFilters={setFilters} sort={sort}
        setSort={(next) => setView((v) => ({ ...v, sort: next }))} onClearSearch={() => navigate("/#catalogue")} />
      <Reviews />
      <Steps />
      <AppBanner />
    </div>
  );
}
