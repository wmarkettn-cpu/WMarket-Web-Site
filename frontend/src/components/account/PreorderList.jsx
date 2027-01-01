import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Check, X, Link2 } from "lucide-react";
import { useAuthedApi, apiError, fmtDateTime } from "@/lib/api";
import { SITES } from "@/lib/webCarts";
import { refreshNotifications } from "@/components/shop/NotificationBell";
import { PreorderStatus, PreorderItems, CartSummary, OfferTotals } from "@/components/preorder/PreorderParts";

const HELP = {
  stock: { en_attente: "Nous t'appelons dès que l'article est disponible.", en_cours: "Nous nous occupons de ta précommande." },
  web: { en_attente: "Nous préparons ton offre.", en_cours: "Nous préparons ton offre.", offre: "Cette offre attend ta réponse.",
    acceptee: "Offre acceptée : nous lançons ta commande.", refusee: "Tu as refusé cette offre." },
};

function Card({ preorder: p, onChange, onStale }) {
  const api = useAuthedApi();
  const [busy, setBusy] = useState(false);
  const offer = ["en_attente", "en_cours"].includes(p.status) ? null : p.offer; // taken back by the shop: a new one is coming

  const send = async (path, body, message) => {
    setBusy(true);
    try { onChange(await api("post", `/preorders/${p.id}/${path}`, body)); toast.success(message); refreshNotifications(); }
    catch (err) { toast.error(apiError(err, "Action impossible")); if (err.response?.status === 409) onStale(); }
    finally { setBusy(false); }
  };
  const answer = (accept) => {
    if (!accept && !window.confirm("Refuser cette offre ?")) return;
    send("answer", { offer_id: offer.id, accept }, accept ? "Offre acceptée" : "Offre refusée");
  };
  const cancel = () => window.confirm(`Annuler la précommande ${p.number} ?`) && send("cancel", undefined, "Précommande annulée");

  return (
    <div className="panel" data-testid={`account-preorder-${p.number}`}>
      <div className="flex justify-between items-start flex-wrap gap-3 mb-3">
        <div>
          <div className="mono y" style={{ fontWeight: 700 }}>{p.number}</div>
          <div className="meta">{p.kind === "web" ? `Devis ${SITES[p.site] && p.site !== "autre" ? SITES[p.site] : "sur lien"}` : "Article épuisé"} · {fmtDateTime(p.created_at)}</div>
        </div>
        <PreorderStatus client status={p.status} testid={`account-preorder-status-${p.number}`} />
      </div>
      <PreorderItems preorder={p} offer={offer} />
      {p.kind === "web" && <div className="mt-3"><CartSummary preorder={p} offer={offer} /></div>}
      {offer && <OfferTotals offer={offer} />}
      {p.order && <div className="mt-3 text-sm">Commande <Link className="y mono" to="/compte?tab=commandes">{p.order.number}</Link></div>}
      {HELP[p.kind][p.status] && <div className="meta mt-3">{HELP[p.kind][p.status]}</div>}
      {["en_attente", "en_cours", "offre"].includes(p.status) && (
        <div className="flex gap-3 justify-end flex-wrap mt-4">
          {p.status === "offre" ? (
            <>
              <button className="btn btn-ghost" disabled={busy} onClick={() => answer(false)} data-testid={`account-offer-refuse-${p.number}`}><X size={14} /> Refuser</button>
              <button className="btn btn-primary" disabled={busy} onClick={() => answer(true)} data-testid={`account-offer-accept-${p.number}`}><Check size={14} /> Accepter l'offre</button>
            </>
          ) : <button className="btn btn-ghost" disabled={busy} onClick={cancel} data-testid={`account-preorder-cancel-${p.number}`}><X size={14} /> Annuler</button>}
        </div>
      )}
    </div>
  );
}

export default function PreorderList() {
  const api = useAuthedApi();
  const [list, setList] = useState(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => api("get", "/preorders/me").then((l) => { setList(l); setFailed(false); }).catch(() => setFailed(true)), [api]);
  useEffect(() => { load(); }, [load]);

  return (
    <div className="grid gap-4" data-testid="account-preorders">
      <div><Link to="/precommande" className="btn btn-ghost btn-sm"><Link2 size={14} /> Demander un devis : SHEIN, Amazon ou un lien</Link></div>
      {!list && (failed ? <div className="empty">Précommandes indisponibles. <button className="y underline" onClick={load}>Réessayer</button></div> : <div className="meta">Chargement…</div>)}
      {list?.length === 0 && <div className="empty">Aucune précommande pour l'instant.</div>}
      {list?.map((p) => <Card key={p.id} preorder={p} onStale={load} onChange={(n) => setList((l) => l.map((x) => (x.id === n.id ? n : x)))} />)}
    </div>
  );
}
