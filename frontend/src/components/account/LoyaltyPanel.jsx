import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Copy, Gift, Hourglass, TrendingDown, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { useAuthedApi, tnd, pts, fmtDateTime } from "@/lib/api";
import WMark from "@/components/shop/WMark";

// US-05.5: balance, points earned and used, history and the digital loyalty card
export default function LoyaltyPanel() {
  const api = useAuthedApi();
  const [acc, setAcc] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => { api("get", "/loyalty/me").then(setAcc).catch(() => setError(true)); }, [api]);

  if (error) return <div className="empty">Programme de fidélité indisponible pour le moment.</div>;
  if (!acc) return <div className="meta">Chargement…</div>;
  const copy = () => navigator.clipboard.writeText(acc.card_number).then(() => toast.success("Numéro de carte copié"), () => {});

  return (
    <div className="grid lg:grid-cols-[minmax(0,400px)_1fr] gap-6" data-testid="account-loyalty">
      <div className="grid gap-4 h-fit">
        <div className="loyalty-card" data-testid="loyalty-card">
          <div className="flex justify-between items-start">
            <span className="lc-brand"><span className="sr-only">WMARKET</span><span aria-hidden="true"><WMark />MARKET</span></span>
            <span className="lc-tag">Carte fidélité</span>
          </div>
          <div className="lc-balance" data-testid="loyalty-balance">{Number(acc.balance).toLocaleString("fr-TN")}<small> points</small></div>
          <div className="flex justify-between items-end gap-3">
            <div className="min-w-0">
              <div className="lc-name">{acc.name || acc.email}</div>
              <button className="lc-number" onClick={copy} title="Copier le numéro" data-testid="loyalty-card-number">{acc.card_number} <Copy size={11} className="inline" /></button>
            </div>
            <span className="lc-since">Membre depuis<br />{new Date(acc.created_at).toLocaleDateString("fr-TN", { month: "short", year: "numeric" })}</span>
          </div>
        </div>
        <div className="grid grid-cols-3 gap-3">
          <div className="stat"><div className="k"><TrendingUp size={12} className="inline" /> Gagnés</div><div className="v" data-testid="loyalty-earned">{acc.earned_total}</div></div>
          <div className="stat"><div className="k"><TrendingDown size={12} className="inline" /> Utilisés</div><div className="v" data-testid="loyalty-used">{acc.used_total}</div></div>
          <div className="stat"><div className="k"><Hourglass size={12} className="inline" /> À venir</div><div className="v" data-testid="loyalty-pending">{acc.pending_points}</div></div>
        </div>
        <div className="panel text-sm">
          <h4 className="od-title" style={{ marginTop: 0 }}>Comment ça marche</h4>
          <ul className="grid gap-2 meta">
            <li><b className="y">1 DT = {pts(acc.points_per_dt)}</b> sur les articles éligibles (hors livraison), crédités à la livraison.</li>
            <li><b className="y">{acc.welcome_bonus} points</b> offerts à l'inscription.</li>
            <li>Dès <b className="y">{pts(acc.min_balance)}</b> cumulés, convertis tes points en réduction au moment de commander.</li>
            <li>Une commande annulée te rend les points utilisés ; un article retourné retire ses points.</li>
          </ul>
        </div>
      </div>

      <div className="grid gap-6 h-fit">
        <div className="panel">
          <h4 className="od-title" style={{ marginTop: 0 }}><Gift size={14} className="inline y" /> Paliers de conversion</h4>
          {!acc.can_redeem && (
            <div className="mb-4" data-testid="loyalty-locked">
              <div className="flex justify-between text-sm mb-1">
                <span>Utilisables dès <b className="y">{pts(acc.min_balance)}</b> cumulés</span>
                <span className="mono">{acc.balance} / {acc.min_balance}</span>
              </div>
              <div className="loyalty-progress"><span style={{ width: `${Math.max(0, Math.min(100, (acc.balance / acc.min_balance) * 100))}%` }} /></div>
              <div className="meta mt-1">Encore {pts(acc.min_balance - acc.balance)} avant de pouvoir utiliser tes points.</div>
            </div>
          )}
          {acc.tiers.length === 0 ? <div className="meta">Aucun palier disponible pour le moment.</div> : (
            <div className="grid sm:grid-cols-3 gap-3" data-testid="loyalty-tiers">
              {acc.tiers.map((t) => (
                <div key={t.id} className={`tier ${t.affordable ? "ok" : ""}`}>
                  <div className="tier-value">−{tnd(t.value)}</div>
                  <div className="meta">{pts(t.points)}</div>
                  <div className="tier-state">{t.affordable ? "Disponible" : !acc.can_redeem ? "Bloqué" : `Encore ${pts(t.points - acc.balance)}`}</div>
                </div>
              ))}
            </div>
          )}
          <Link to="/#catalogue" className="y text-sm mt-3 inline-block">Utiliser mes points sur une commande →</Link>
        </div>

        <div className="panel" style={{ padding: 0 }}>
          <h4 className="od-title" style={{ margin: 0, padding: "18px 20px 6px" }}>Historique</h4>
          {acc.history.length === 0 ? <div className="meta" style={{ padding: 20 }}>Aucune opération.</div> : (
            <table className="table" data-testid="loyalty-history">
              <tbody>
                {acc.history.map((t) => (
                  <tr key={t.id}>
                    <td className="meta whitespace-nowrap">{fmtDateTime(t.at)}</td>
                    <td>{t.label}{t.order_number && <span className="meta mono"> · {t.order_number}</span>}
                      {t.type === "adjust" && t.reason && <div className="meta">{t.reason}</div>}</td>
                    <td className={`mono text-right whitespace-nowrap ${t.points > 0 ? "y" : ""}`}>{t.points > 0 ? "+" : ""}{t.points}</td>
                    <td className="meta mono text-right whitespace-nowrap">{t.balance_after}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
