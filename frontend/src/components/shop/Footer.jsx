import { Instagram, Facebook, MessageCircle, MapPin, Smartphone } from "lucide-react";
import { Link } from "react-router-dom";
import WMark from "@/components/shop/WMark";
import { MOBILE_APPS } from "@/lib/mobileApps";

export default function Footer() {
  return (
    <footer className="site-footer" id="contact" data-testid="site-footer">
      <div className="wrap">
        <div className="foot-top">
          <div>
            <div className="logo"><img src="/logo-96.png" alt="" width="40" height="40" className="logo-mark" /><span className="sr-only">WMARKET</span><span className="logo-text" aria-hidden="true"><span className="y"><WMark /></span>MARKET</span></div>
            <div className="tag">Ça y est, WMarket Kelibia débarque ! · wmarket.tn</div>
          </div>
          <div className="socials">
            <a href="https://www.instagram.com/w_market.tn" target="_blank" rel="noreferrer" data-testid="footer-instagram"><Instagram size={15} /> Instagram</a>
            <a href="https://www.facebook.com/profile.php?id=61595207801679" target="_blank" rel="noreferrer" data-testid="footer-facebook"><Facebook size={15} /> Facebook</a>
            <a href="https://wa.me/21626500936" target="_blank" rel="noreferrer" data-testid="footer-whatsapp"><MessageCircle size={15} /> WhatsApp</a>
          </div>
        </div>
        <div className="foot-apps" data-testid="footer-apps">
          <h5>L'application WMARKET</h5>
          {[["android", "Android"], ["iphone", "iPhone"]].map(([k, name]) => (
            <Link key={k} to="/application" className="btn btn-ghost btn-sm" data-testid={`footer-app-${k}`}>
              <Smartphone size={15} /> {MOBILE_APPS[k] ? `Télécharger pour ${name}` : `${name} : bientôt`}
            </Link>
          ))}
        </div>
        <div className="foot-cols">
          <div>
            <h5>Boutique</h5>
            <ul>
              <li><Link to="/#categories">Catégories</Link></li>
              <li><Link to="/#catalogue">Catalogue</Link></li>
              <li><Link to="/precommande">Commander sur SHEIN, Amazon…</Link></li>
              <li><Link to="/compte?tab=commandes">Mes commandes</Link></li>
              <li><a href="/confidentialite">Confidentialité</a></li>
              <li><a href="/conditions">Conditions d'utilisation</a></li>
            </ul>
          </div>
          <div>
            <h5>Livraison & paiement</h5>
            <p>Livraison partout en Tunisie sous 24–72h.<br />8 DT · gratuite dès 500 DT.<br />Paiement en espèces à la livraison.</p>
          </div>
          <div>
            <h5><MapPin size={13} /> Contact</h5>
            <p>wmarket.tn@gmail.com<br />+216 26 500 936<br />Kelibia · Tunisie</p>
          </div>
        </div>
        <div className="foot-bottom">
          © {new Date().getFullYear()} WMARKET — wmarket.tn — Tous les prix sont en dinars tunisiens (TND).
        </div>
      </div>
    </footer>
  );
}
