import { Fragment, useEffect, useState } from "react";
import { toast } from "sonner";
import { X } from "lucide-react";
import { useAuthedApi, apiError, tnd } from "@/lib/api";

const filled = (rates) => Object.fromEntries(Object.entries(rates).filter(([, v]) => Number(v) > 0).map(([k, v]) => [k, Number(v)]));

/** Rates, service and delivery behind the estimates of the carts (backend/preorders.py). */
export default function PreorderPricing({ onClose }) {
  const api = useAuthedApi();
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", "/admin/preorders/pricing").then(setF).catch((e) => { toast.error(apiError(e)); onClose(); }); }, [api, onClose]);
  if (!f) return null;
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api("put", "/admin/preorders/pricing", { rates: filled(f.rates), exchange: filled(f.exchange), service_percent: Number(f.service_percent) || 0, delivery_fee: Number(f.delivery_fee) || 0 });
      toast.success("Tarifs enregistrés : ils servent aux prochaines demandes");
      onClose();
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  const [sample] = Object.entries(f.rates).find(([, v]) => Number(v) > 0) || [];
  const factor = 1 + (Number(f.service_percent) || 0) / 100;
  const low = f.currencies.filter((c) => Number(f.rates[c]) > 0 && Number(f.exchange[c]) > 0 && f.rates[c] * factor < Number(f.exchange[c]));
  const rate = (kind, c, label) => <input className="input" type="number" min="0.001" max="1000" step="0.001" aria-label={`${label} pour 1 ${c}`} value={f[kind][c] ?? ""} onChange={(e) => setF({ ...f, [kind]: { ...f[kind], [c]: e.target.value } })} data-testid={`pricing-${kind === "rates" ? "rate" : "exchange"}-${c}`} />;
  return (
    <div className="modal">
      <form className="modal-box" onSubmit={save} data-testid="preorder-pricing">
        <div className="modal-head"><h3>Tarifs des paniers</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <p className="meta mb-4"><b>Taux de change</b> : la valeur réelle de la monnaie, vue seulement par l'équipe. <b>Prix WMARKET</b> : ce que tu demandes au client, avec la douane, le transport international et ta marge. Une monnaie sans prix WMARKET ne donne pas de total en dinars.</p>
          <div className="pricing-rates mb-4">
            <span className="meta" /><span className="meta">Taux de change (DT)</span><span className="meta">Prix WMARKET (DT)</span>
            {f.currencies.filter((c) => c !== "TND").map((c) => <Fragment key={c}><b>1 {c}</b>{rate("exchange", c, "Taux de change")}{rate("rates", c, "Prix WMARKET")}</Fragment>)}
          </div>
          <div className="grid grid-cols-2 gap-x-4">
            <div className="field"><label htmlFor="pricing-service">Service (%)</label><input id="pricing-service" className="input" type="number" min="0" max="200" step="0.1" value={f.service_percent} onChange={(e) => setF({ ...f, service_percent: e.target.value })} data-testid="pricing-service" /></div>
            <div className="field"><label htmlFor="pricing-delivery">Livraison en Tunisie (DT)</label><input id="pricing-delivery" className="input" type="number" min="0" step="0.001" value={f.delivery_fee} onChange={(e) => setF({ ...f, delivery_fee: e.target.value })} data-testid="pricing-delivery" /></div>
          </div>
          {sample && <p className="od-note mb-4" data-testid="pricing-sample">Exemple : un article à 10 {sample}{Number(f.exchange[sample]) > 0 && ` vaut ${tnd(Math.round(10 * f.exchange[sample] * 1000) / 1000)} au change et`} sera proposé à {tnd(Math.round(10 * f.rates[sample] * factor * 10) / 10)}, plus la livraison.</p>}
          {low.length > 0 && <p className="text-sm mb-4" role="alert">Attention : ton prix est plus bas que le taux de change pour {low.join(", ")}, tu vendrais à perte.</p>}
          <button className="btn btn-primary w-full" disabled={busy} data-testid="pricing-save">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}
