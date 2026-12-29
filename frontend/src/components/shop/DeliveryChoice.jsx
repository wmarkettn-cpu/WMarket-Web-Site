import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuthedApi, deliveryFor, tnd } from "@/lib/api";

/**
 * How the client gets the order: at home, at the shop (free) or at a relay point of their gouvernorat (its own fee).
 * `point`: where it is collected, null at home. `body`: what POST /orders and /admin/orders expect.
 */
export function useDelivery(city, subtotal) {
  const api = useAuthedApi();
  const [places, setPlaces] = useState({ shop: null, relays: [] });
  const [mode, setMode] = useState("domicile"); // domicile | boutique | relais
  const [relayId, setRelayId] = useState("");
  const load = () => api("get", "/pickup-points").then(setPlaces).catch(() => toast.error("Points de retrait indisponibles : seule la livraison à domicile est proposée"));
  useEffect(() => { load(); }, [api]); // eslint-disable-line react-hooks/exhaustive-deps
  const relays = places.relays.filter((r) => r.gouvernorat === city);
  const way = (mode === "relais" && !relays.length) || (mode === "boutique" && !places.shop) ? "domicile" : mode;
  const relay = way === "relais" ? relays.find((r) => r.id === relayId) || relays[0] : null;
  const point = way === "boutique" ? { ...places.shop, fee: 0 } : relay;
  return { shop: places.shop, relays, way, setMode, relay, setRelayId, point, reload: load, subtotal, fee: deliveryFor(subtotal, point),
    label: way === "boutique" ? "Retrait en boutique" : relay ? `Point relais ${relay.name}` : "Livraison", body: { delivery: way, relay_id: relay?.id ?? null } };
}

const price = (n) => (n ? tnd(n) : "gratuit");

export default function DeliveryChoice({ choice, testid }) {
  const { shop, relays, way, setMode, relay, setRelayId, subtotal } = choice;
  const at = subtotal || 1; // an empty basket would show every fee as free
  const ways = [["domicile", `Livraison à domicile · ${price(deliveryFor(at))}`], ...(shop ? [["boutique", "Retrait en boutique · gratuit"]] : []), ...(relays.length ? [["relais", "Point relais"]] : [])];
  if (ways.length === 1) return null;
  return (
    <div className="field" data-testid={testid}>
      <label>Mode de livraison</label>
      <div className="pills">
        {ways.map(([k, l]) => <button key={k} type="button" className={`pill ${way === k ? "active" : ""}`} aria-pressed={way === k} onClick={() => setMode(k)} data-testid={`${testid}-${k}`}>{l}</button>)}
      </div>
      {way === "boutique" && <div className="od-note mt-2">{[shop.address, shop.gouvernorat, shop.hours, shop.phone].filter(Boolean).join(" · ")}</div>}
      {relay && <div className="mt-2">
        <select className="input" value={relay.id} onChange={(e) => setRelayId(e.target.value)} aria-label="Point relais" data-testid={`${testid}-relay`}>
          {relays.map((r) => <option key={r.id} value={r.id}>{r.name} · {r.address} · {price(deliveryFor(at, r))}</option>)}
        </select>
        {(relay.hours || relay.phone) && <span className="meta">{[relay.hours, relay.phone].filter(Boolean).join(" · ")}</span>}
      </div>}
    </div>
  );
}
