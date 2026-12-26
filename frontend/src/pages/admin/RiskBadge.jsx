import { AlertTriangle } from "lucide-react";

/** Internal warning: parcels this phone number refused (backend/risk.py). Never shown to the client. */
export default function RiskBadge({ risk }) {
  if (!risk?.level) return null;
  const total = risk.delivered + risk.returned;
  return (
    <span className={`status risk-${risk.level}`} title={`Même numéro de téléphone : ${risk.delivered} colis livré(s), ${risk.returned} retourné(s)`} data-testid="risk-badge">
      <AlertTriangle size={11} className="inline" /> {risk.returned} refus sur {total} colis
    </span>
  );
}
