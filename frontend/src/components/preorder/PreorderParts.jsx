import { ExternalLink } from "lucide-react";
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
          {i.image && <img src={imgUrl(i.image)} alt="" className="w-11 h-11 object-cover rounded-sm bg-white shrink-0" />}
          <span className="min-w-0">{i.name}{i.option && ` · ${i.option}`} × {i.qty}
            {i.url && <a className="meta y block" href={i.url} target="_blank" rel="noopener noreferrer nofollow">{host(i.url)} <ExternalLink size={11} className="inline" /></a>}
          </span>
        </span>
        <span className="whitespace-nowrap">{price == null ? (offer ? <span className="meta">Indisponible</span> : "") : tnd(price * i.qty)}</span>
      </div>
    );
  });
}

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
