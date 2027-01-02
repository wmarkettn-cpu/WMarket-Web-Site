import { useEffect } from "react";
import AppBadge, { PhoneLogo } from "@/components/shop/AppBadge";
import { MOBILE_APPS } from "@/lib/mobileApps";

const Steps = ({ items }) => <ol className="app-steps">{items.map((t) => <li key={t}>{t}</li>)}</ol>;

export default function MobileApps() {
  useEffect(() => { window.scrollTo(0, 0); }, []);
  const { android, iphone } = MOBILE_APPS;
  return (
    <section className="section" data-testid="mobile-apps-page">
      <div className="wrap">
        <span className="eyebrow">Android et iPhone</span>
        <h1 className="section-title">L'application WMARKET</h1>
        <p className="app-intro">Toute la boutique dans ton téléphone : tes commandes, tes favoris et tes points, avec le même compte que sur le site.</p>
        <div className="app-grid">
          <div className="app-card">
            <div className="app-hero"><PhoneLogo phone="android" size={132} /><AppBadge phone="android" direct testid="download-android" /><h2>APK</h2></div>
            {android && <Steps items={["Ouvre le fichier wmarket.apk une fois téléchargé.", "Si ton téléphone le demande, autorise l'installation depuis ton navigateur.", "Ouvre WMARKET et connecte-toi avec ton e-mail."]} />}
          </div>
          <div className="app-card">
            <div className="app-hero"><PhoneLogo phone="iphone" size={132} /><AppBadge phone="iphone" direct testid="download-iphone" /><h2>iOS</h2></div>
            {!iphone && <>
              <p>En attendant, ajoute le site à ton écran d'accueil :</p>
              <Steps items={["Ouvre wmarket.tn dans Safari.", "Touche le bouton Partager.", "Choisis « Sur l'écran d'accueil »."]} />
            </>}
          </div>
        </div>
      </div>
    </section>
  );
}
