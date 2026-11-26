import { Tag } from "lucide-react";

const ITEMS = ["Livraison 58 villes", "Paiement à la livraison", "Électronique", "Mode", "Maison", "Beauté", "Sport", "Enfants", "Retour 7 jours", "Made for Tunisia"];

export default function Marquee() {
  const list = [...ITEMS, ...ITEMS];
  return (
    <div className="marquee" data-testid="marquee">
      <div className="marquee-track">
        {list.map((t, i) => (
          <span key={i}><Tag size={13} /> {t}</span>
        ))}
      </div>
    </div>
  );
}
