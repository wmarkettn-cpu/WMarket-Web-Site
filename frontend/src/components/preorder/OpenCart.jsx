import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { useAuthedApi, apiError } from "@/lib/api";

/** Opens the cart of a client, for the team (or the client, `client`): on a computer, the short link of SHEIN opens its home page instead of the cart. */
export default function OpenCart({ url, client, label = "Ouvrir le panier", testid }) {
  const api = useAuthedApi();
  const short = /^https?:\/\/(onelink\.shein\.com\/|api-shein\.shein\.com\/h5\/sharejump\/appjump)/i.test(url);
  const [found, setFound] = useState({}); // {url, page} or {url, error}
  useEffect(() => {
    if (!short) return undefined;
    let on = true;
    const t = setTimeout(() => api("get", client ? "/preorders/cart-address" : "/admin/preorders/cart-address", null, { params: { url } })
      .then((r) => on && setFound({ url, page: r.url })).catch((e) => on && setFound({ url, error: apiError(e, "Panier introuvable derrière ce lien") })), 400);
    return () => { on = false; clearTimeout(t); };
  }, [api, url, short, client]);
  const now = found.url === url ? found : {};
  const page = short ? now.page : url;
  if (now.error) return <span className="text-sm" role="alert" data-testid={`${testid}-error`}>{now.error}</span>;
  return page ? <a className="btn btn-ghost btn-sm" href={page} target="_blank" rel="noopener noreferrer nofollow" data-testid={testid}><ExternalLink size={13} /> {label}</a>
    : <button type="button" className="btn btn-ghost btn-sm" disabled><ExternalLink size={13} /> Recherche du panier…</button>;
}
