import { useState } from "react";
import { Star } from "lucide-react";

const LABELS = ["", "Très déçu", "Déçu", "Correct", "Satisfait", "Excellent"];

/** Read-only rating: filled stars, partially filled for an average (e.g. 4.3). */
export function Stars({ value = 0, size = 15, label }) {
  return (
    <span className="stars" role="img" aria-label={label || `${value} sur 5`}>
      {[1, 2, 3, 4, 5].map((n) => {
        const fill = Math.max(0, Math.min(1, value - n + 1));
        return (
          <span key={n} className="star" style={{ width: size, height: size }}>
            <Star size={size} className="star-empty" />
            {fill > 0 && <span className="star-fill" style={{ width: `${fill * 100}%` }}><Star size={size} fill="currentColor" /></span>}
          </span>
        );
      })}
    </span>
  );
}

/** Required 1–5 rating input (radio group, keyboard friendly). */
export function StarInput({ value, onChange, size = 28, name = "note" }) {
  const [hover, setHover] = useState(0);
  const shown = hover || value;
  return (
    <div className="star-input" role="radiogroup" aria-label="Note de 1 à 5" onMouseLeave={() => setHover(0)}>
      {[1, 2, 3, 4, 5].map((n) => (
        <label key={n} className={n <= shown ? "on" : ""} onMouseEnter={() => setHover(n)} title={LABELS[n]}>
          <input type="radio" name={name} value={n} checked={value === n} onChange={() => onChange(n)} required data-testid={`star-input-${n}`} />
          <Star size={size} fill={n <= shown ? "currentColor" : "none"} />
        </label>
      ))}
      <span className="meta star-input-label">{shown ? LABELS[shown] : "Choisis une note"}</span>
    </div>
  );
}
