import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Bookmark, Check, ClipboardPaste, ImagePlus, Link2, Pencil, Plus, Sparkles, Trash2 } from "lucide-react";
import { useAuthedApi, apiError, tnd } from "@/lib/api";
import CartPhoto from "@/components/preorder/CartPhoto";
import OpenCart from "@/components/preorder/OpenCart";
import { cutLongShot, shrinkPhoto } from "@/lib/photo";
import { readQr } from "@/lib/readQr";
import { MAX_CART, SITES, SITE_ICONS, cartItem, estimateOf, inDinars, shopPrice, isCartLink, linkIn, isLink, siteMoney, siteOf } from "@/lib/webCarts";
import { COPY_CART, copiedCart, otherCart } from "@/lib/cartBookmark";

const MAX_SHOTS = 5;
const HELP = {
  shein: ["Dans l'application SHEIN, ouvre ton panier et touche « Partager ».", "Copie le lien et colle-le ici (le message entier convient aussi).", "Ajoute des captures de ton panier, avec les noms et les prix écrits : le tableau des articles et des prix se remplit. Une seule longue capture convient aussi."],
  amazon: ["Ouvre ton panier Amazon et fais une ou plusieurs captures.", "Ajoute-les ici : l'IA lit les articles et les prix.", "Amazon ne permet pas de partager un panier : si tu peux, ajoute aussi le lien de chaque article."],
};

/** Where the articles come from. */
export const SitePicker = ({ site, onChange, prefix = "web-preorder" }) => (
  <div className="site-pick" role="group" aria-label="Site des articles">
    {Object.entries(SITES).map(([k, label]) => { const Icon = SITE_ICONS[k]; return (
      <button key={k} type="button" className={site === k ? "active" : ""} aria-pressed={site === k} onClick={() => onChange(k)} data-testid={`${prefix}-site-${k}`}><Icon size={20} /><b>{label}</b><span className="meta">{k === "autre" ? "Le lien de chaque article" : "Ton panier complet"}</span></button>); })}
  </div>
);

const onComputer = () => window.matchMedia("(hover: hover) and (pointer: fine)").matches;

/** The team, or the client, opens the cart in its own browser and copies it in one click. React refuses such links: the address is set by hand. */
function CopySteps({ url, busy, onPaste, shop }) {
  const link = useRef(null);
  useEffect(() => { link.current.setAttribute("href", COPY_CART); }, []);
  const open = isLink(linkIn(url)) ? linkIn(url) : "";
  return (
    <div className="od-note mb-4" data-testid="cart-copy">
      <b>Copier tout le panier en un clic (sur ordinateur)</b>
      <ol className="cart-steps mt-2 mb-3">
        <li>La première fois seulement : fais glisser ce bouton dans la barre de favoris (Ctrl+Maj+B pour l'afficher) : <a ref={link} className="btn btn-ghost btn-sm" draggable onClick={(e) => { e.preventDefault(); toast.info("Fais glisser ce bouton dans ta barre de favoris, puis clique dessus sur la page du panier"); }} data-testid="cart-bookmark"><Bookmark size={13} /> Copier le panier</a></li>
        <li>Ouvre {shop ? "le panier du client" : "ton panier"} avec le bouton ci-dessous, puis clique sur le favori « Copier le panier ».</li>
        <li>Reviens ici et colle : les articles et le total se remplissent. SHEIN ne montre pas les quantités d'un panier partagé : {shop ? "demande-les au client" : "corrige-les dans le tableau"}.</li>
      </ol>
      <div className="flex gap-2 flex-wrap">
        {open && <OpenCart url={open} client={!shop} testid="cart-open" />}
        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={onPaste} data-testid="cart-paste"><ClipboardPaste size={14} /> Coller le panier copié</button>
      </div>
    </div>
  );
}

/** What a cart costs: in the currency of the site, then in dinars. `e`: an estimate of webCarts.js or of the server. */
export function Estimate({ e, shop, rules }) {
  if (!e) return null;
  const worth = shop ? Object.entries(e.totals).map(([c, n]) => inDinars(n, c, rules)) : [];
  return (
    <div data-testid="cart-estimate">
      <div className="line"><span>Total sur le site</span><span>{Object.entries(e.totals).map(([c, n]) => siteMoney(n, c)).join(" + ")}</span></div>
      {worth.length > 0 && worth.every((n) => n != null) && <div className="line"><span>Converti en dinars au taux de change</span><span data-testid="cart-estimate-worth">{tnd(worth.reduce((a, b) => a + b, 0))}</span></div>}
      {e.total != null ? <>
        <div className="line"><span>{shop ? "Prix proposé par WMARKET" : "Articles en dinars"}{shop && e.service_percent ? ` (service ${e.service_percent} % compris)` : ""}</span><span>{tnd(e.subtotal)}</span></div>
        <div className="line"><span>Livraison</span><span>{e.delivery_fee ? tnd(e.delivery_fee) : "Gratuite"}</span></div>
        <div className="line total"><span>Total estimé</span><b data-testid="cart-estimate-total">{tnd(e.total)}</b></div>
      </> : <p className="meta mt-2">{e.missing && e.rate !== false ? "Il manque un prix ou un taux : le total en dinars sera dans notre offre." : "Le total en dinars sera dans notre offre."}</p>}
      <p className="meta mt-2">{shop ? "D'après les prix lus ou tapés : vérifie-les sur le site avant d'envoyer l'offre." : "Estimation seulement : les prix et promos du site peuvent changer. Seule notre offre compte, et tu restes libre de la refuser."}</p>
    </div>
  );
}

/** `onShein(link)`: a SHEIN share picture was given while another site was chosen.
 *  `part`: "source" (where the cart is), "items" (its articles), "none" (kept for later), or both at once. `onRead()`: articles were just read.
 *  A cart of another site: its link, its articles read from screenshots or from the text of its page, and what it costs. */
export default function CartEditor({ site, cart, onChange, shop, onShein, onRead, part }) {
  const api = useAuthedApi();
  const [rules, setRules] = useState(null);
  const [reading, setReading] = useState("");
  const [text, setText] = useState(null); // null: closed
  const [qr, setQr] = useState(false); // a share picture was given: a link, no price
  const [editing, setEditing] = useState(() => new Set()); // keys of the articles whose details are being typed
  const [seen, setSeen] = useState(null); // total written on the page
  useEffect(() => { api("get", shop ? "/admin/preorders/pricing" : "/preorders/pricing").then(setRules).catch(() => {}); }, [api, shop]);
  const put = (values) => onChange((c) => ({ ...c, ...values }));
  const setItem = (key, k) => (e) => { const v = e.target.value; if (k !== "qty") setEditing((was) => new Set(was).add(key)); onChange((c) => ({ ...c, items: c.items.map((i) => (i.key === key ? { ...i, [k]: v } : i)) })); };

  /** Screenshots overlap: an article already there is not added twice. */
  const add = (found) => onChange((c) => {
    const id = (i) => [i.name.toLowerCase().trim(), i.option.toLowerCase().trim(), Number(i.price) || 0].join("|");
    const known = new Set(c.items.map(id));
    const fresh = found.items.filter((i) => !known.has(id(i))).map((i) => cartItem({ ...i, price: i.price ?? "" }));
    // Cut at the edge of a screenshot, an article may be read without its price: the other reading completes it
    const same = (a, b) => [a, b].every((i) => i.name.trim()) && a.name.toLowerCase().trim() === b.name.toLowerCase().trim() && a.option.toLowerCase().trim() === b.option.toLowerCase().trim();
    const items = c.items.map((x) => (x.image ? x : { ...x, image: found.items.find((i) => i.image && id(i) === id(x))?.image || "" })); // copied again, for its photo
    for (const i of fresh) {
      const at = items.findIndex((x) => same(x, i) && (!Number(x.price) || !Number(i.price)));
      if (at < 0) items.push(i);
      else if (Number(i.price)) items[at] = { ...items[at], price: i.price, image: items[at].image || i.image };
    }
    return { ...c, currency: found.currency || c.currency, items: items.slice(0, MAX_CART) };
  });
  const send = (fd) => api("post", "/preorders/web/read-cart", fd);
  const readShots = async (files) => {
    const list = files.filter((f) => f.type.startsWith("image/"));
    if (!list.length || reading) return;
    if (list.length > MAX_SHOTS) toast.warning(`${MAX_SHOTS} captures à la fois : les suivantes n'ont pas été lues`);
    let read = 0, currency = cart.items.some((i) => i.price) ? cart.currency : "";
    for (const [k, file] of list.slice(0, MAX_SHOTS).entries()) {
      setReading(`Lecture de la capture ${k + 1} sur ${Math.min(list.length, MAX_SHOTS)}…`);
      let link = "";
      try {
        link = await readQr(file);
        if (isCartLink(link || "") && site !== "shein") {
          if (onShein) { setReading(""); onShein(link); toast.info("C'est un panier SHEIN : nous sommes passés sur SHEIN"); return; }
          toast.error(`Capture ${k + 1} : c'est un panier SHEIN, pas ${SITES[site]}`); continue;
        }
        if (isCartLink(link || "")) { onChange((c) => (c.url.trim() ? c : { ...c, url: link })); setQr(true); continue; }
        const { pieces, cut } = await cutLongShot(file);
        let got = 0, empty = null;
        for (const [n, piece] of pieces.entries()) {
          if (pieces.length > 1) setReading(`Lecture de la capture ${k + 1} : partie ${n + 1} sur ${pieces.length}…`);
          const fd = new FormData();
          fd.append("file", await shrinkPhoto(piece));
          let r;
          try { r = await send(fd); } catch (err) { if (err.response?.status !== 422) throw err; empty = err; continue; } // a part without any article
          if (currency && r.currency && r.currency !== currency) { toast.error(`Capture ${k + 1} : prix en ${r.currency} alors que le panier est en ${currency}`); break; }
          currency = currency || r.currency;
          add(r); if (r.total) setSeen({ total: r.total, currency: r.currency }); got += r.items.length; read += r.items.length;
        }
        if (!got && empty) throw empty;
        if (cut) toast.warning(`Capture ${k + 1} trop longue : le bas n'a pas été lu, ajoute une autre capture de la fin du panier`);
      } catch (err) { toast.error(`Capture ${k + 1} : ${link === null && err.response?.status === 422 ? "le lecteur de QR code ne s'est pas chargé. Recharge la page, puis recommence" : apiError(err, "lecture impossible")}`); if (err.response?.status === 429) break; }
    }
    setReading("");
    if (read) { toast.success("Articles lus : vérifie-les avant d'envoyer"); onRead?.(); }
  };
  const readText = async (raw) => {
    const copied = copiedCart(raw);
    if (copied && site !== "autre" && siteOf(copied.url) !== site) { toast.error(`Le panier copié ne vient pas de ${SITES[site]}`); return; }
    if (copied && otherCart(copied.url, cart.url)) { toast.error("Le panier copié n'est pas celui de ce client : ouvre son lien, puis copie-le à nouveau"); return; }
    if (copied?.found) {
      const { items, currency, sold } = copied.found;
      if (currency !== cart.currency && cart.items.some((i) => i.price)) { toast.error(`Prix en ${currency} alors que le panier est en ${cart.currency} : retire d'abord les articles déjà saisis`); return; }
      add(copied.found); setSeen(null); setText(null);
      if (!cart.url.trim()) put({ url: copied.url });
      toast.success(`${items.length} article(s) copié(s). Vérifie les quantités${shop ? " avec le client" : ""} : SHEIN ne les montre pas.`);
      if (copied.found.old) toast.info("Ton favori est ancien : supprime-le et fais glisser à nouveau le bouton « Copier le panier » pour avoir aussi les photos");
      onRead?.();
      if (sold) toast.warning(`${sold} article(s) épuisé(s) sur SHEIN : non copié(s)`);
      return;
    }
    setReading("Lecture du panier…");
    try {
      const fd = new FormData();
      fd.append("text", (copied?.text ?? raw).slice(0, 30000));
      const r = await send(fd);
      if (r.currency && r.currency !== cart.currency && cart.items.some((i) => i.price)) { toast.error(`Prix en ${r.currency} alors que le panier est en ${cart.currency} : retire d'abord les articles déjà saisis`); setReading(""); return; }
      add(r); setSeen(r.total ? { total: r.total, currency: r.currency } : null); setText(null);
      if (copied && !cart.url.trim()) put({ url: copied.url });
      toast.success(`${r.items.length} article(s) lu(s) : vérifie-les avant d'envoyer`); onRead?.();
    } catch (err) { toast.error(apiError(err, "Lecture impossible")); }
    setReading("");
  };
  /** The browser may refuse to read the clipboard: the text box is then opened, for Ctrl+V. */
  const pasteCopied = async () => {
    let raw;
    try { raw = await navigator.clipboard.readText(); } catch { setText(""); toast.info("Le navigateur n'a pas donné accès à la copie : colle avec Ctrl+V dans la case, puis « Lire les articles »"); return; }
    if (!copiedCart(raw)) { toast.error("Aucun panier copié : clique d'abord sur le favori « Copier le panier », sur la page du panier"); return; }
    readText(raw);
  };
  const paste = (e) => { const files = [...e.clipboardData.files]; if (files.some((f) => f.type.startsWith("image/"))) { e.preventDefault(); readShots(files); } };

  const addByHand = () => { const i = cartItem(); setEditing((was) => new Set(was).add(i.key)); put({ items: [...cart.items, i] }); onRead?.(); };
  const source = part !== "items";
  if (part === "none") return null;
  return (
    <div onPaste={paste} data-testid="cart-editor">
      {source && <>
      {!shop && HELP[site] && <ol className="cart-steps mb-4">{HELP[site].map((x) => <li key={x}>{x}</li>)}</ol>}
      <div className="field"><label htmlFor="cart-url">{site === "shein" ? "Lien du panier SHEIN partagé" : "Lien du panier ou de la liste (facultatif)"}</label>
        <div className="search" style={{ maxWidth: "none" }}><Link2 size={15} /><input id="cart-url" placeholder={site === "shein" ? "https://onelink.shein.com/…" : "https://…"} value={cart.url} onChange={(e) => put({ url: e.target.value.length > 2000 ? cart.url : e.target.value })} onBlur={() => put({ url: linkIn(cart.url) })} data-testid="cart-url" /></div></div>
      {!shop && !qr && site === "shein" && isCartLink(linkIn(cart.url)) && !cart.items.length && !reading && (
        <div className="od-note mb-4" role="status" data-testid="cart-link-only"><b>Lien bien reçu. Il manque encore les articles.</b> SHEIN ne nous laisse pas lire un panier à partir de son lien. Pour voir le tableau et les prix avant de décider, {onComputer() ? "copie ton panier en un clic ci-dessous, ou ajoute des captures." : "ajoute des captures de ton panier avec le bouton jaune."}</div>)}
      {(shop || (site === "shein" && onComputer())) && <CopySteps url={cart.url} busy={!!reading} onPaste={pasteCopied} shop={shop} />}
      <div className="flex gap-2 flex-wrap mb-2">
        <label className="btn btn-primary btn-sm cursor-pointer" aria-disabled={!!reading} style={reading ? { opacity: 0.5, pointerEvents: "none" } : undefined}><ImagePlus size={14} /> Captures du panier (IA)
          <input type="file" className="sr-only" accept="image/*" multiple disabled={!!reading} onChange={(e) => { const f = [...e.target.files]; e.target.value = ""; readShots(f); }} data-testid="cart-shots" /></label>
        <button type="button" className="btn btn-ghost btn-sm" disabled={!!reading} onClick={() => setText(text === null ? "" : null)} data-testid="cart-text-open"><ClipboardPaste size={14} /> Coller le texte du panier</button>
      </div>
      </>}
      {reading ? <p className="y text-sm mb-3" role="status">{reading}</p> : source && <p className="meta mb-3">Jusqu'à {MAX_SHOTS} captures à la fois. Elles servent seulement à remplir la liste : elles ne sont pas gardées.</p>}
      {source && qr && !cart.items.length && <div className="od-note mb-4" role="status" data-testid="cart-qr"><b>Panier SHEIN reconnu grâce au QR code.</b> {shop ? "Cette image ne contient ni nom ni prix. Pour avoir les articles et le total : « Ouvrir le panier », puis le favori « Copier le panier », puis « Coller le panier copié »." : "Cette image ne montre ni les noms ni les prix. Tu as deux choix : ajoute des captures de la page de ton panier, là où les prix sont écrits, pour voir le tableau tout de suite ; ou touche « Envoyer seulement le lien » en bas, et nous remplissons le tableau pour toi. Rien n'est commandé avant ton accord."}</div>}
      {source && text !== null && (
        <div className="field"><label htmlFor="cart-text">Sur ordinateur : ouvre le panier, sélectionne toute la page (Ctrl+A), copie (Ctrl+C), puis colle ici</label>
          <textarea id="cart-text" className="input" rows={4} value={text} onChange={(e) => setText(e.target.value)} data-testid="cart-text" />
          <button type="button" className="btn btn-primary btn-sm mt-2" disabled={!!reading || text.trim().length < 10} onClick={() => readText(text)} data-testid="cart-text-read"><Sparkles size={14} /> Lire les articles</button></div>
      )}

      {part !== "source" && <>
      {cart.items.length > 0 && (
        <div className="flex justify-between items-center gap-3 flex-wrap mt-4 mb-2"><b>{cart.items.length} article(s)</b>
          <label className="meta flex items-center gap-2">Prix en <select className="input orders-select" value={cart.currency} onChange={(e) => put({ currency: e.target.value })} data-testid="cart-currency">{[...new Set([...(rules?.currencies || ["EUR", "USD", "TND"]), cart.currency])].map((c) => <option key={c}>{c}</option>)}</select></label></div>
      )}
      {cart.items.map((i, k) => {
        const open = editing.has(i.key) || i.name.trim().length < 2;
        const price = shopPrice(i.price, cart.currency, rules), worth = shop ? inDinars(i.price, cart.currency, rules) : null;
        return (
          <div className="cart-card" key={i.key} data-testid={`cart-item-${k}`}>
            <CartPhoto src={i.image} />
            <div className="min-w-0">
              {open ? (
                <div className="grid sm:grid-cols-2 gap-2">
                  <input className="input sm:col-span-2" required minLength={2} maxLength={200} placeholder="Nom de l'article" value={i.name} onChange={setItem(i.key, "name")} aria-label={`Nom de l'article ${k + 1}`} data-testid={`cart-name-${k}`} />
                  <input className="input" maxLength={120} placeholder="Taille, couleur" value={i.option} onChange={setItem(i.key, "option")} aria-label={`Taille ou couleur de l'article ${k + 1}`} />
                  <input className="input" type="number" min="0.01" max={1000000} step="0.01" placeholder={`Prix d'une pièce en ${cart.currency}`} value={i.price} onChange={setItem(i.key, "price")} aria-label={`Prix d'une pièce de l'article ${k + 1}, en ${cart.currency}`} data-testid={`cart-price-${k}`} />
                  {site !== "shein" && <input className="input sm:col-span-2" type="url" maxLength={2000} placeholder="Lien de l'article (facultatif)" value={i.url} onChange={setItem(i.key, "url")} aria-label={`Lien de l'article ${k + 1}`} />}
                </div>
              ) : <>
                <b className="cart-title">{i.name}</b>
                {i.option && <div className="text-sm mt-1" data-testid={`cart-option-${k}`}>{i.option}</div>}
                {isLink(i.url) && <a className="meta y" href={i.url.trim()} target="_blank" rel="noopener noreferrer nofollow">Voir l'article sur le site</a>}
              </>}
              <div className="cart-money">
                {Number(i.price) > 0 ? <span>{siteMoney(i.price, cart.currency)} <span className="meta">la pièce{worth != null && <> · <span data-testid={`cart-worth-${k}`}>{tnd(worth)}</span> au change</>}</span></span> : <span className="meta">Prix à compléter</span>}
                {price != null && <span className="y" data-testid={`cart-shop-price-${k}`}>{tnd(price)} <span className="meta">chez WMARKET</span></span>}
              </div>
              <div className="flex items-center gap-2 flex-wrap mt-2">
                <label className="meta flex items-center gap-2">Quantité <input className="input cart-qty" type="number" required min={1} max={50} value={i.qty} onChange={setItem(i.key, "qty")} aria-label={`Quantité de l'article ${k + 1}`} data-testid={`cart-qty-${k}`} /></label>
                {i.name.trim().length >= 2 && <button type="button" className="btn btn-ghost btn-sm" aria-expanded={open} onClick={() => setEditing((was) => { const now = new Set(was); if (!now.delete(i.key)) now.add(i.key); return now; })} data-testid={`cart-edit-${k}`}>{open ? <><Check size={13} /> Terminé</> : <><Pencil size={13} /> Modifier</>}</button>}
                <button type="button" className="icon-btn sm" onClick={() => put({ items: cart.items.filter((x) => x.key !== i.key) })} title="Retirer cet article" aria-label={`Retirer l'article ${k + 1}`}><Trash2 size={13} /></button>
                {price != null && Number(i.qty) > 0 && <b className="ml-auto whitespace-nowrap" data-testid={`cart-sum-${k}`}>{tnd(price * i.qty)}</b>}
              </div>
            </div>
          </div>
        );
      })}
      {cart.items.length < MAX_CART && <button type="button" className="btn btn-ghost btn-sm mt-2" onClick={addByHand} data-testid="cart-add"><Plus size={14} /> Ajouter un article à la main</button>}
      {cart.items.length > 0 && <div className="od-box mt-4"><Estimate e={estimateOf(cart.items, cart.currency, rules)} shop={shop} rules={rules} />
        {!cart.items.some((i) => Number(i.price) > 0) && <p className="meta">Ajoute les prix pour voir le total.</p>}
        {seen && <p className="meta mt-1">Total écrit sur la page : {siteMoney(seen.total, seen.currency)} (réductions ou livraison du site comprises, selon la page).</p>}</div>}
      </>}
      {part === "source" && (cart.items.length ? <p className="od-note mt-2" role="status" data-testid="cart-ready">{cart.items.length} article(s) dans le panier : touche « Voir les articles » pour les vérifier.</p>
        : <button type="button" className="btn btn-ghost btn-sm mt-2" disabled={!!reading} onClick={addByHand} data-testid="cart-add"><Plus size={14} /> Ajouter les articles à la main</button>)}
    </div>
  );
}
