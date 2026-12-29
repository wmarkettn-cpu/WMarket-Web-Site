import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Award, CreditCard, Package, ShoppingBag, Tag } from "lucide-react";
import { useAuthedApi, apiError, tnd, pts, fmtDate, STATUS_LABELS } from "@/lib/api";

const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;

function Tile({ icon: Icon, label, value, hint, to, testid }) {
  return (
    <Link to={to} className="stat dash-tile" data-testid={testid}>
      <div className="k"><Icon size={12} className="inline" /> {label}</div>
      <div className="v">{value}</div>
      <div className="meta mt-1">{hint}</div>
    </Link>
  );
}

const Progress = ({ percent, label }) => (
  <div className="loyalty-progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percent)}>
    <span style={{ width: `${Math.max(0, Math.min(100, percent))}%` }} />
  </div>
);

function CreditPanel({ c }) {
  return (
    <div className="panel" data-testid="dash-credit-panel">
      <h4 className="od-title" style={{ marginTop: 0 }}>Mon crédit</h4>
      {c.late > 0 && <div className="od-note mb-3" data-testid="dash-credit-late">{tnd(c.late)} en retard. Contacte la boutique pour régler ce montant.</div>}
      {c.requests > 0 && <div className="meta mb-3">{plural(c.requests, "demande en cours d'étude", "demandes en cours d'étude")}</div>}
      {c.granted > 0 && <>
        <div className="line"><span>Crédit total accordé</span><span>{tnd(c.granted)}</span></div>
        {c.waived > 0 && <div className="line"><span>Remises</span><span>−{tnd(c.waived)}</span></div>}
        <div className="line"><span>Déjà réglé</span><span>{tnd(c.paid)}</span></div>
        <div className="line total mb-3"><span>Reste à payer</span><b>{tnd(c.balance)}</b></div>
        <Progress percent={c.rate} label="Part du crédit déjà réglée" />
        <div className="meta mt-1">{c.rate} % réglé</div>
        {c.next_due && <div className="line mt-3"><span>Prochaine échéance · {fmtDate(c.next_due.due)}</span><span>{tnd(c.next_due.amount)}</span></div>}
      </>}
      <Link to="/compte?tab=credits" className="y text-sm mt-3 inline-block">Voir mes crédits →</Link>
    </div>
  );
}

function LoyaltySummary({ l }) {
  return (
    <div className="panel" data-testid="dash-loyalty-panel">
      <h4 className="od-title" style={{ marginTop: 0 }}>Ma fidélité</h4>
      <div className="line"><span>Points gagnés</span><span>{pts(l.earned)}</span></div>
      <div className="line"><span>Points utilisés</span><span>{pts(l.used)}</span></div>
      <div className="line"><span>À venir (commandes en cours)</span><span>{pts(l.pending)}</span></div>
      <div className="line total mb-3"><span>Solde</span><b>{pts(l.balance)}</b></div>
      {l.can_redeem
        ? <div className="meta">{l.best_value ? `Tu peux obtenir jusqu'à ${tnd(l.best_value)} de réduction sur ta prochaine commande.` : "Tes points sont utilisables."}</div>
        : <>
          <Progress percent={(l.balance / l.min_balance) * 100} label="Points avant de pouvoir les utiliser" />
          <div className="meta mt-1">Encore {pts(l.min_balance - l.balance)} avant de pouvoir utiliser tes points.</div>
        </>}
      <Link to="/compte?tab=fidelite" className="y text-sm mt-3 inline-block">Voir ma carte fidélité →</Link>
    </div>
  );
}

/** Mon compte > Tableau de bord: the account at a glance (backend/account_summary.py). */
export default function Dashboard() {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("get", "/me/summary").then(setData).catch((e) => setError(apiError(e, "Tableau de bord indisponible pour le moment."))); }, [api]);

  if (error) return <div className="empty" data-testid="dash-error">{error}</div>;
  if (!data) return <div className="meta">Chargement…</div>;
  const { purchases: p, credit: c, loyalty: l } = data;
  return (
    <div className="grid gap-6" data-testid="account-dashboard">
      <div className="dash-tiles">
        <Tile icon={ShoppingBag} label="Total des achats" value={tnd(p.total)} to="/compte?tab=commandes" testid="dash-total"
          hint={`${plural(p.delivered, "commande livrée", "commandes livrées")}, livraison comprise`} />
        {c && <Tile icon={CreditCard} label="Crédit à payer" value={tnd(c.balance)} to="/compte?tab=credits" testid="dash-credit"
          hint={c.granted > 0 ? `sur ${tnd(c.granted)} accordés` : "Demande en cours d'étude"} />}
        <Tile icon={Award} label="Points fidélité" value={Number(l.balance).toLocaleString("fr-TN")} to="/compte?tab=fidelite" testid="dash-points"
          hint={`${pts(l.earned)} gagnés au total`} />
        <Tile icon={Package} label="Commandes en cours" value={p.open} to="/compte?tab=commandes" testid="dash-open"
          hint={p.open ? `${tnd(p.open_due)} à payer à la livraison` : "Aucune livraison attendue"} />
        {p.saved > 0 && <Tile icon={Tag} label="Économies" value={tnd(p.saved)} to="/compte?tab=commandes" testid="dash-saved" hint="Points et codes promo utilisés" />}
      </div>

      <div className="grid lg:grid-cols-2 gap-6 items-start">
        {c && <CreditPanel c={c} />}
        <LoyaltySummary l={l} />
        <div className="panel" data-testid="dash-recent">
          <h4 className="od-title" style={{ marginTop: 0 }}>Dernières commandes</h4>
          {p.recent.length === 0
            ? <div className="meta">Aucune commande pour l'instant. <Link to="/#catalogue" className="y">Commencer</Link></div>
            : <>
              {p.recent.map((o) => (
                <div key={o.id} className="line items-center gap-3">
                  <span><b className="y">{o.number}</b> · {fmtDate(o.created_at)}</span>
                  <span className="flex items-center gap-3 flex-wrap justify-end"><span className={`status ${o.status}`}>{STATUS_LABELS[o.status]}</span>{tnd(o.total)}</span>
                </div>
              ))}
              <Link to="/compte?tab=commandes" className="y text-sm mt-3 inline-block">Voir toutes mes commandes →</Link>
            </>}
        </div>
      </div>
    </div>
  );
}
