import { useEffect, useState } from "react";
import { useAuthedApi, tnd } from "@/lib/api";
import { Estimate } from "@/components/preorder/CartEditor";
import CartPhoto from "@/components/preorder/CartPhoto";
import { SITES, estimateOf, shopPrice, siteMoney } from "@/lib/webCarts";

/** The whole cart with its prices, read again just before it is sent. */
export default function CartReview({ site, cart, shop }) {
  const api = useAuthedApi();
  const [rules, setRules] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { api("get", shop ? "/admin/preorders/pricing" : "/preorders/pricing").then(setRules).catch(() => setFailed(true)); }, [api, shop]);
  if (!cart.items.length) return (
    <p className="od-note" role="status" data-testid="cart-review-link">{shop ? "Seul le lien est enregistré. Ajoute les articles plus tard, dans la précommande, avant d'envoyer l'offre."
      : "Tu envoies seulement le lien de ton panier. Nous remplissons les articles et les prix, puis tu les vois dans notre offre avant d'accepter. Rien n'est commandé avant ton accord."}</p>);
  const pieces = cart.items.reduce((n, i) => n + Number(i.qty), 0);
  const rows = cart.items.map((i) => ({ ...i, qty: Number(i.qty), dt: shopPrice(i.price, cart.currency, rules) }));
  const missing = rows.filter((i) => i.dt == null).length;
  return (
    <div data-testid="cart-review">
      {!rules && !failed ? <p className="meta" role="status">Calcul des prix…</p> : <>
        <table className="review-table">
          <thead><tr><th scope="col">Article</th><th scope="col" className="n">Qté</th><th scope="col" className="n wide">Prix {SITES[site]}</th><th scope="col" className="n wide">Prix WMARKET</th><th scope="col" className="n">Total</th></tr></thead>
          <tbody>{rows.map((i, k) => (
            <tr key={i.key} data-testid={`cart-review-${k}`}>
              <td><span className="flex gap-3 items-start"><CartPhoto src={i.image} small /><span className="min-w-0">{i.name}{i.option && <span className="meta block">{i.option}</span>}</span></span></td>
              <td className="n">{i.qty}</td>
              <td className="n wide">{Number(i.price) > 0 ? siteMoney(i.price, cart.currency) : "—"}</td>
              <td className="n wide">{i.dt == null ? "—" : tnd(i.dt)}</td>
              <td className="n">{i.dt == null ? <span className="meta">À confirmer</span> : <b>{tnd(i.dt * i.qty)}</b>}</td>
            </tr>))}</tbody>
        </table>
        <p className="meta mt-3">{rows.length} article(s), {pieces} pièce(s)</p>
        {failed && <p className="od-note mt-3" role="alert">{shop ? "Les prix ne s'affichent pas pour le moment : ils seront calculés à la création." : "Nos prix ne s'affichent pas pour le moment. Recharge la page un peu plus tard, ou envoie ta demande : tu verras les prix dans notre offre avant d'accepter."}</p>}
        {!failed && missing > 0 && <p className="od-note mt-3" role="status">{missing} article(s) sans prix en dinars : {shop ? "tu le donneras dans l'offre." : "reviens en arrière pour ajouter le prix, ou attends notre offre pour le connaître."}</p>}
        <div className="od-box mt-4"><Estimate e={estimateOf(rows, cart.currency, rules)} shop={shop} rules={rules} /></div>
      </>}
    </div>
  );
}
