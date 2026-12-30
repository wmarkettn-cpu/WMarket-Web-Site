import { useState } from "react";
import { externalBrowserUrl } from "@/lib/inAppBrowser";

/** Shown above the sign-in / sign-up form when the site is open inside Instagram, Facebook, TikTok... */
export default function InAppBrowserNotice() {
  const [copied, setCopied] = useState(null);
  const external = externalBrowserUrl(window.location.href);
  const copy = async () => {
    try { await navigator.clipboard.writeText(window.location.href); setCopied(true); }
    catch { setCopied(false); }
  };
  return (
    <div className="w-full" style={{ maxWidth: 400, padding: 16, border: "1px solid var(--ligne)", background: "var(--noir-2)" }}
      data-testid="in-app-notice">
      <p className="mb-3">Tu es dans le navigateur d'une application : Google n'y accepte pas la connexion. Utilise ton e-mail ci-dessous, ou ouvre le site dans ton navigateur pour continuer avec Google.</p>
      <div className="flex flex-wrap gap-2">
        {external && <a href={external} className="btn btn-primary btn-sm" data-testid="in-app-open">Ouvrir dans le navigateur</a>}
        <button type="button" className="btn btn-ghost btn-sm" onClick={copy} data-testid="in-app-copy">{copied ? "Lien copié" : "Copier le lien"}</button>
      </div>
      {copied === false && <p className="meta mt-2">Copie impossible : ouvre www.wmarket.tn dans ton navigateur.</p>}
    </div>
  );
}
