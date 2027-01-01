import { useEffect, useState } from "react";
import { toast } from "sonner";
import { X } from "lucide-react";
import { useAuthedApi, apiError, tnd } from "@/lib/api";

/** Rates, service and delivery behind the estimates of the carts (backend/preorders.py). */
export default function PreorderPricing({ onClose }) {
  const api = useAuthedApi();
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", "/preorders/pricing").then(setF).catch((e) => { toast.error(apiError(e)); onClose(); }); }, [api, onClose]);
  if (!f) return null;
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api("put", "/admin/preorders/pricing", { rates: Object.fromEntries(Object.entries(f.rates).filter(([, v]) => Number(v) > 0).map(([k, v]) => [k, Number(v)])), service_percent: Number(f.service_percent) || 0, delivery_fee: Number(f.delivery_fee) || 0 });
      toast.success("Tarifs enregistrés : ils servent aux prochaines demandes");
      onClose();
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  const [sample] = Object.entries(f.rates).find(([, v]) => Number(v) > 0) || [];
  return (
    <div className="modal">
      <form className="modal-box" onSubmit={save} data-testid="preorder-pricing">
        <div className="modal-head"><h3>Tarifs des paniers</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
        <div style={{ padding: 22 }}>
          <p className="meta mb-4">Combien de dinars demandes-tu pour 1 unité de chaque monnaie ? Compte le change, la douane et le transport international. Une monnaie laissée vide ne donne pas de total en dinars.</p>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-4">
            {f.currencies.filter((c) => c !== "TND").map((c) => <div className="field" key={c}><label htmlFor={`rate-${c}`}>1 {c} = … DT</label><input id={`rate-${c}`} className="input" type="number" min="0.001" max="1000" step="0.001" value={f.rates[c] ?? ""} onChange={(e) => setF({ ...f, rates: { ...f.rates, [c]: e.target.value } })} data-testid={`pricing-rate-${c}`} /></div>)}
          </div>
          <div className="grid grid-cols-2 gap-x-4">
            <div className="field"><label htmlFor="pricing-service">Service (%)</label><input id="pricing-service" className="input" type="number" min="0" max="200" step="0.1" value={f.service_percent} onChange={(e) => setF({ ...f, service_percent: e.target.value })} data-testid="pricing-service" /></div>
            <div className="field"><label htmlFor="pricing-delivery">Livraison en Tunisie (DT)</label><input id="pricing-delivery" className="input" type="number" min="0" step="0.001" value={f.delivery_fee} onChange={(e) => setF({ ...f, delivery_fee: e.target.value })} data-testid="pricing-delivery" /></div>
          </div>
          {sample && <p className="od-note mb-4">Exemple : un article à 10 {sample} sera estimé à {tnd(Math.round(10 * f.rates[sample] * (1 + (Number(f.service_percent) || 0) / 100) * 10) / 10)}, plus la livraison.</p>}
          <button className="btn btn-primary w-full" disabled={busy} data-testid="pricing-save">{busy ? "Patiente…" : "Enregistrer"}</button>
        </div>
      </form>
    </div>
  );
}
