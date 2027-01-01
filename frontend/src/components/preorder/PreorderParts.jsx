import { ExternalLink } from "lucide-react";
import CartPhoto from "@/components/preorder/CartPhoto";
import OpenCart from "@/components/preorder/OpenCart";
import { Estimate } from "@/components/preorder/CartEditor";
import { SITES, siteMoney } from "@/lib/webCarts";
import { imgUrl, tnd, fmtDate, PREORDER_STATUS_LABELS, PREORDER_TONES } from "@/lib/api";

const CLIENT_LABELS = { ...PREORDER_STATUS_LABELS, en_attente: "En attente", offre: "Offre reçue" };

/** `client`: in the words of the client, not of the shop. */
export const PreorderStatus = ({ status, client, testid }) => <span className={`status ${PREORDER_TONES[status]}`} data-testid={testid}>{(client ? CLIENT_LABELS : PREORDER_STATUS_LABELS)[status]}</span>;

const host = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } };

/** The articles of a pre-order, with the prices of the offer when there is one. */
export function PreorderItems({ preorder: p, offer }) {
  return p.items.map((i, k) => {
    const price = offer ? offer.prices[k] : i.price;
    return (
      <div key={k} className="line items-center gap-3">
        <span className="flex items-center gap-3 min-w-0">
          {i.image && (p.kind === "web" ? <CartPhoto src={i.image} small /> : <img src={imgUrl(i.image)} alt="" className="w-11 h-11 object-cover rounded-sm bg-white shrink-0" />)}
          <span className="min-w-0">{i.name}{i.option && ` · ${i.option}`} × {i.qty}
            {i.url && <a className="meta y block" href={i.url} target="_blank" rel="noopener noreferrer nofollow">{host(i.url)} <ExternalLink size={11} className="inline" /></a>}
            {i.site_price && <span className="meta block">{siteMoney(i.site_price, i.site_currency)} la pièce sur le site</span>}
          </span>
        </span>
        <span className="whitespace-nowrap">{price == null ? (offer ? <span className="meta">Indisponible</span> : "") : tnd(price * i.qty)}</span>
      </div>
    );
  });
}

/** The shared cart behind a request, and what it was estimated at before the offer. */
export const CartSummary = ({ preorder: p, offer, shop, rules }) => (
  <>
    {p.cart_url && shop && <div className="mb-3"><OpenCart url={p.cart_url} label={`Ouvrir le panier ${SITES[p.site] || ""}`} testid="preorder-cart-link" /></div>}
    {p.cart_url && !shop && <a className="btn btn-ghost btn-sm mb-3" href={p.cart_url} target="_blank" rel="noopener noreferrer nofollow" data-testid="preorder-cart-link"><ExternalLink size={13} /> Ouvrir le panier {SITES[p.site] || ""}</a>}
    {!offer && p.estimate && <div className="mb-3"><Estimate e={p.estimate} shop={shop} rules={rules} /></div>}
  </>
);

export function OfferTotals({ offer }) {
  return (
    <>
      <div className="line"><span>Livraison</span><span>{offer.delivery_fee ? tnd(offer.delivery_fee) : "Gratuite"}</span></div>
      <div className="line total"><span>Total de l'offre</span><b data-testid="offer-total">{tnd(offer.total)}</b></div>
      <div className="mt-2 text-sm">Réception estimée : <b data-testid="offer-eta">{fmtDate(offer.eta)}</b></div>
      {offer.message && <div className="od-note mt-3 whitespace-pre-line">{offer.message}</div>}
    </>
  );
}
