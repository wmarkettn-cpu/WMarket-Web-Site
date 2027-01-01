import { useEffect, useState } from "react";
import { ArrowLeft, Check } from "lucide-react";
import { useAuthedApi, tnd } from "@/lib/api";
import { Estimate } from "@/components/preorder/CartEditor";
import { SITES, estimateOf, shopPrice, siteMoney } from "@/lib/webCarts";

/** The whole cart with its prices, for the client to decide before sending anything. */
export default function CartReview({ site, cart, contact, note, busy, onBack, onConfirm }) {
  const api = useAuthedApi();
  const [rules, setRules] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { api("get", "/preorders/pricing").then(setRules).catch(() => setFailed(true)); }, [api]);
  const pieces = cart.items.reduce((n, i) => n + Number(i.qty), 0);
  const rows = cart.items.map((i) => ({ ...i, qty: Number(i.qty), dt: shopPrice(i.price, cart.currency, rules) }));
  const missing = rows.filter((i) => i.dt == null).length;
  return (
    <div className="wrap" style={{ maxWidth: 860, paddingTop: 56 }} data-testid="cart-review">
      <span className="eyebrow">Vérifie avant de décider</span>
      <h1 className="section-title">Ton panier {SITES[site]}</h1>
      <p className="text-[color:var(--texte-2)] mb-6">Voici tes articles et nos prix. Rien n'est encore envoyé : confirme si cela te convient, ou reviens en arrière pour corriger.</p>
      <div className="panel">
        {!rules && !failed ? <p className="meta" role="status">Calcul des prix…</p> : <>
          <table className="review-table">
            <thead><tr><th scope="col">Article</th><th scope="col" className="n">Qté</th><th scope="col" className="n wide">Prix {SITES[site]}</th><th scope="col" className="n wide">Prix WMARKET</th><th scope="col" className="n">Total</th></tr></thead>
            <tbody>{rows.map((i, k) => (
              <tr key={i.key} data-testid={`cart-review-${k}`}>
                <td>{i.name}{i.option && <span className="meta block">{i.option}</span>}</td>
                <td className="n">{i.qty}</td>
                <td className="n wide">{Number(i.price) > 0 ? siteMoney(i.price, cart.currency) : "—"}</td>
                <td className="n wide">{i.dt == null ? "—" : tnd(i.dt)}</td>
                <td className="n">{i.dt == null ? <span className="meta">À confirmer</span> : <b>{tnd(i.dt * i.qty)}</b>}</td>
              </tr>))}</tbody>
          </table>
          <p className="meta mt-3">{rows.length} article(s), {pieces} pièce(s)</p>
          {failed && <p className="od-note mt-3" role="alert">Nos prix ne s'affichent pas pour le moment. Recharge la page un peu plus tard, ou envoie ta demande : tu verras les prix dans notre offre avant d'accepter.</p>}
          {!failed && missing > 0 && <p className="od-note mt-3" role="status">{missing} article(s) sans prix en dinars : reviens en arrière pour ajouter le prix, ou attends notre offre pour le connaître.</p>}
          <div className="od-box mt-4"><Estimate e={estimateOf(rows, cart.currency, rules)} rules={rules} /></div>
        </>}
      </div>
      <div className="panel mt-4">
        <p className="text-sm mb-4">Pour <b>{contact.full_name}</b> · {contact.phone} · {contact.city}{note.trim() && <span className="meta block mt-1 whitespace-pre-line">{note.trim()}</span>}</p>
        <div className="flex gap-3 flex-wrap justify-end">
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={onBack} data-testid="cart-review-back"><ArrowLeft size={14} /> Modifier</button>
          <button type="button" className="btn btn-primary" disabled={busy || (!rules && !failed)} onClick={onConfirm} data-testid="cart-review-confirm"><Check size={14} /> {busy ? "Envoi…" : "Confirmer ma précommande"}</button>
        </div>
        <p className="meta mt-3">Nous vérifions ensuite les prix sur le site et t'envoyons l'offre finale, avec la date de réception. Tu peux encore la refuser.</p>
      </div>
    </div>
  );
}
