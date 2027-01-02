import { useEffect } from "react";
import { Download } from "lucide-react";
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
            <h2>Android</h2>
            {android
              ? <a className="btn btn-primary" href={android} data-testid="download-android"><Download size={16} /> Télécharger pour Android</a>
              : <span className="btn btn-ghost app-soon" data-testid="soon-android">Bientôt disponible</span>}
            {android && <Steps items={["Ouvre le fichier wmarket.apk une fois téléchargé.", "Si ton téléphone le demande, autorise l'installation depuis ton navigateur.", "Ouvre WMARKET et connecte-toi avec ton e-mail."]} />}
          </div>
          <div className="app-card">
            <h2>iPhone</h2>
            {iphone
              ? <a className="btn btn-primary" href={iphone} data-testid="download-iphone"><Download size={16} /> Télécharger dans l'App Store</a>
              : <span className="btn btn-ghost app-soon" data-testid="soon-iphone">Bientôt dans l'App Store</span>}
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
