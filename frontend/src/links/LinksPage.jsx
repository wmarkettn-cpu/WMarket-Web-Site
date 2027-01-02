import { useEffect, useState } from "react";
import PlatformIcon from "@/links/PlatformIcon";
import defaults from "@/links/defaults.json";
import { MOBILE_APPS } from "@/lib/mobileApps";
import { countClick, countView, fetchLinks } from "@/links/track";

const SLOGAN = "Ça y est WMarket débarque !";
const SHOP = { id: "boutique", title: "Découvrir notre boutique", url: "https://www.wmarket.tn" };
const APP = { id: "application", title: "Application mobile", url: "https://www.wmarket.tn/application" };
const PATIENCE = 3000; // ms: after that, the official links of the bundle are shown while the answer is awaited

const Arrow = () => (
  <svg className="lk-arrow" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
);

export default function LinksPage() {
  const [links, setLinks] = useState(null);
  useEffect(() => {
    countView();
    const abort = new AbortController();
    const fallback = () => setLinks((now) => now || defaults);
    const timer = setTimeout(fallback, PATIENCE);
    fetchLinks(abort.signal).then(setLinks).catch(() => { if (!abort.signal.aborted) fallback(); }).finally(() => clearTimeout(timer));
    return () => { abort.abort(); clearTimeout(timer); };
  }, []);

  return (
    <div className="lk-page" data-testid="links-page">
      <header className="lk-head">
        <img className="lk-logo" src="/links/logo.webp" alt="Logo WMARKET" width="112" height="112" />
        <h1>WMARKET<span>.TN</span></h1>
        <p className="lk-slogan">{SLOGAN}</p>
        <p className="lk-intro">Retrouvez-nous sur toutes nos plateformes.</p>
      </header>

      <main>
        <a className="lk-shop" href={SHOP.url} onClick={() => countClick(SHOP)} data-testid="links-shop">{SHOP.title}<Arrow /></a>
        <nav aria-label="Nos plateformes" aria-busy={!links}>
          <ul className="lk-list">
            <li>
              <a className="lk-link" href={APP.url} onClick={() => countClick(APP)} data-testid="links-application">
                <span className="lk-icon"><PlatformIcon platform="application" /></span>
                <span className="lk-text"><b>{APP.title}</b><small>{MOBILE_APPS.iphone ? "Téléchargez-la sur Android et iPhone." : "Disponible sur Android, bientôt sur iPhone."}</small></span>
                <Arrow />
              </a>
            </li>
            {links ? links.map((l, i) => (
              <li key={l.id} style={{ "--i": Math.min(i + 1, 8) }}>
                <a className="lk-link" href={l.url} onClick={() => countClick(l)} data-testid={`links-${l.id}`}>
                  <span className="lk-icon"><PlatformIcon platform={l.platform} /></span>
                  <span className="lk-text"><b>{l.title}</b>{l.description && <small>{l.description}</small>}</span>
                  <Arrow />
                </a>
              </li>
            )) : defaults.map((l) => <li key={l.id} className="lk-wait" aria-hidden="true" />)}
          </ul>
        </nav>
      </main>

      <footer className="lk-foot">
        <img src="/links/logo.webp" alt="" width="44" height="44" />
        <b>WMARKET.TN</b>
        <span>{SLOGAN}</span>
        <small>© {new Date().getFullYear()} WMARKET.TN. Tous droits réservés.</small>
        <small><a href="/confidentialite">Confidentialité</a></small>
      </footer>
    </div>
  );
}
