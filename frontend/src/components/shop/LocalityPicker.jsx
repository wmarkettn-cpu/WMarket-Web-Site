import { useEffect, useMemo, useState } from "react";
import axios from "axios";
import { API } from "@/lib/api";

// First Delivery localities, loaded once per gouvernorat (public endpoint, no token involved)
const cache = new Map();
export const loadLocalities = (gouvernorat) => {
  if (!gouvernorat) return Promise.resolve([]);
  if (!cache.has(gouvernorat)) {
    cache.set(gouvernorat, axios.get(`${API}/localities`, { params: { gouvernorat } }).then((r) => r.data.items || [])
      .catch(() => { cache.delete(gouvernorat); return []; }));
  }
  return cache.get(gouvernorat);
};

const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/**
 * Delivery locality of the address (FD-02). `onChange(item | null)` gives { locality_id, locality, delegation, gouvernorat }.
 * Renders nothing while no locality has been synchronised from the carrier.
 */
export default function LocalityPicker({ gouvernorat, value, onChange, required = false, label = "Localité de livraison", testid = "locality" }) {
  const [items, setItems] = useState(null);
  const [q, setQ] = useState("");
  useEffect(() => {
    let live = true;
    setItems(null);
    loadLocalities(gouvernorat).then((list) => live && setItems(list));
    return () => { live = false; };
  }, [gouvernorat]);

  const groups = useMemo(() => {
    const f = fold(q.trim());
    const out = new Map();
    for (const it of items || []) {
      if (f && !fold(`${it.locality} ${it.delegation}`).includes(f) && it.locality_id !== value) continue;
      if (!out.has(it.delegation)) out.set(it.delegation, []);
      out.get(it.delegation).push(it);
    }
    return [...out.entries()];
  }, [items, q, value]);

  if (!items || items.length === 0) return null;
  const current = items.find((i) => i.locality_id === value);

  return (
    <div className="field locality-picker" data-testid={`${testid}-picker`}>
      <label>{label}{required && " *"}</label>
      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)] gap-2">
        <input className="input" placeholder="Rechercher…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filtrer les localités" data-testid={`${testid}-search`} />
        <select className="input" required={required} value={current ? String(value) : ""} data-testid={`${testid}-select`}
          onChange={(e) => onChange(items.find((i) => String(i.locality_id) === e.target.value) || null)}>
          <option value="">— Choisir la localité —</option>
          {groups.map(([delegation, list]) => (
            <optgroup key={delegation} label={delegation}>
              {list.map((i) => <option key={i.locality_id} value={i.locality_id}>{i.locality}</option>)}
            </optgroup>
          ))}
        </select>
      </div>
      {value && !current && <div className="meta mt-1">La localité enregistrée n'est plus proposée : choisis-en une autre.</div>}
    </div>
  );
}
