import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ArrowLeft, ArrowRight, Check, Plus, Trash2, CheckCircle2, ImagePlus, Link2, Sparkles } from "lucide-react";
import { useAuthedApi, apiError } from "@/lib/api";
import { shrinkPhoto } from "@/lib/photo";
import CartEditor, { SitePicker } from "@/components/preorder/CartEditor";
import CartReview from "@/components/preorder/CartReview";
import { CartStepper, useCartSteps } from "@/components/preorder/CartSteps";
import { cartBody, emptyCart, isCartLink, isLink, linkIn } from "@/lib/webCarts";
import PreorderContact, { usePreorderContact } from "@/components/preorder/PreorderContact";

const MAX_ITEMS = 10;
const parts = (option) => option.split(",").map((s) => s.trim()).filter(Boolean);

/** What was read behind the link or on the screenshot: to check before sending. */
function LinkInfo({ info, option, onOption, index }) {
  const chosen = parts(option);
  const toggle = (c) => onOption((chosen.includes(c) ? chosen.filter((x) => x !== c) : [...chosen, c]).join(", ").slice(0, 120));
  return (
    <div className="od-note mb-4 flex gap-3 items-start" data-testid={`web-preorder-info-${index}`} role="status">
      {info.image && <img src={info.image} alt="" referrerPolicy="no-referrer" className="w-16 h-16 object-contain rounded-sm bg-white shrink-0" onError={(e) => { e.currentTarget.style.display = "none"; }} />}
      <div className="min-w-0">
        {info.source === "shot" ? "Rempli à partir de ta capture : vérifie le nom et choisis ta taille ou ta couleur." : info.source === "page" ? "Rempli à partir de la page : vérifie le nom et choisis ta taille ou ta couleur." : "Ce site bloque la lecture automatique : le nom vient seulement du lien, vérifie-le bien."}
        {info.price && <div className="mt-1">Prix vu sur {info.source === "shot" ? "la capture" : "le site"} : <b>{Number(info.price).toLocaleString("fr-TN")} {info.currency}</b> <span className="meta">(notre offre peut être différente)</span></div>}
        {info.choices.length > 0 && <div className="pills mt-2">{info.choices.map((c) => (
          <button key={c} type="button" className={`pill ${chosen.includes(c) ? "active" : ""}`} aria-pressed={chosen.includes(c)} onClick={() => toggle(c)}>{c}</button>))}</div>}
      </div>
    </div>
  );
}

/** Quote request for articles found on other sites: the shop answers with a price and an estimated date. */
export default function WebPreorder() {
  const api = useAuthedApi();
  const nextKey = useRef(1);
  const [items, setItems] = useState([{ key: 0, url: "", name: "", option: "", qty: 1 }]);
  const [site, setSite] = useState("shein");
  const [carts, setCarts] = useState({ shein: emptyCart(), amazon: emptyCart() }); // one each: changing site loses nothing
  const [contact, setContact, phoneOk] = usePreorderContact();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(null); // { key, shot } of the article being read, from its link or a screenshot
  const [done, setDone] = useState(null);
  const steps = useCartSteps(site, carts[site]);
  const step = site === "autre" ? 0 : steps.step; // 0: the articles of any other site, on a single page
  useEffect(() => { window.scrollTo(0, 0); }, [done]);

  const set = (key, field) => (e) => setItems(items.map((i) => (i.key === key ? { ...i, [field]: e.target.value, ...(field === "url" && i.info?.source !== "shot" ? { info: null } : {}) } : i)));
  const patch = (key, url, values) => setItems((prev) => prev.map((i) => (i.key === key && (url === null || i.url === url) ? { ...i, ...values } : i))); // not if the link changed meanwhile
  const readLink = async ({ key, url }) => {
    if (!isLink(url)) return toast.error("Colle d'abord le lien complet, qui commence par https://");
    setReading({ key });
    try {
      const info = await api("post", "/preorders/web/read", { url: url.trim() });
      patch(key, url, { name: info.name, option: info.option, info });
    } catch (err) { toast.error(apiError(err, "Lecture du lien impossible : remplis le nom à la main")); }
    finally { setReading(null); }
  };
  const readShot = async (key, file) => {
    if (!file || reading) return;
    setReading({ key, shot: true });
    try {
      const photo = await shrinkPhoto(file);
      const fd = new FormData();
      fd.append("file", photo);
      const info = await api("post", "/preorders/web/read-shot", fd);
      patch(key, null, { name: info.name, option: info.option, info: { ...info, image: URL.createObjectURL(photo) } });
    } catch (err) { toast.error(apiError(err, "Lecture de la capture impossible : remplis le nom à la main")); }
    finally { setReading(null); }
  };
  const pasteShot = (key) => (e) => { // a screenshot copied on a computer: Ctrl+V anywhere in the article
    const file = [...e.clipboardData.files].find((f) => f.type.startsWith("image/"));
    if (file) { e.preventDefault(); readShot(key, file); }
  };
  const add = () => setItems([...items, { key: nextKey.current++, url: "", name: "", option: "", qty: 1 }]);

  const submit = async (e) => {
    e.preventDefault();
    if (step > 0 && steps.justMoved()) return undefined;
    if (step === 1 || step === 2) return steps.next();
    if (!phoneOk) return toast.error("Numéro de téléphone invalide");
    const cart = carts[site];
    const bad = cart ? -1 : items.findIndex((i) => !isLink(i.url));
    if (bad >= 0) return toast.error(`Article ${bad + 1} : colle le lien complet, qui commence par https://`);
    setBusy(true);
    try {
      setDone(await api("post", "/preorders/web", {
        ...(cart ? cartBody(site, { ...cart, url: linkIn(cart.url) }) : { items: items.map(({ key, info, ...i }) => ({ ...i, url: i.url.trim(), qty: Number(i.qty) })) }), customer: contact, note }));
    } catch (err) { toast.error(apiError(err, "Envoi de la demande impossible")); }
    finally { setBusy(false); }
  };

  if (done) return (
    <div className="wrap" style={{ maxWidth: 640, paddingTop: 80 }} data-testid="web-preorder-success">
      <div className="panel text-center" style={{ padding: 40 }}>
        <CheckCircle2 size={44} className="y mx-auto mb-4" />
        <h1 className="section-title">Demande envoyée</h1>
        <p>Ta demande <b className="y mono">{done.number}</b> est chez nous. Tu recevras une offre avec le prix et une date de réception estimée, à accepter ou refuser dans ton espace client.</p>
        <Link to="/compte?tab=precommandes" className="btn btn-primary mt-6">Mes précommandes</Link>
      </div>
    </div>
  );

  return (
    <div className="wrap" style={{ maxWidth: 860, paddingTop: 56 }} data-testid="web-preorder-page">
      <span className="eyebrow">Demande de devis</span>
      <h1 className="section-title">SHEIN, Amazon ou un autre site</h1>
      <p className="text-[color:var(--texte-2)] mb-6">Partage ton panier ou colle le lien d'un article : nous l'achetons pour toi. Tu vois chaque article et son prix avant d'envoyer ta demande, puis nous te répondons avec le prix exact et une date de réception. Rien n'est commandé tant que tu n'as pas accepté l'offre.</p>
      <form onSubmit={submit} className="grid gap-4">
        {step > 0 && <CartStepper step={step} />}
        {step < 2 && <SitePicker site={site} onChange={setSite} />}
        {site !== "autre" && <div className="panel" hidden={step === 3}>{step === 2 && <><h2 className="text-lg font-bold mb-1">Les articles de ton panier</h2><p className="meta mb-3">Vérifie la taille, la couleur et la quantité. Rien n'est encore envoyé.</p></>}<CartEditor key={site} part={["source", "items", "none"][step - 1]} onRead={steps.onRead} site={site} cart={carts[site]} onChange={(change) => setCarts((all) => ({ ...all, [site]: change(all[site]) }))} onShein={(url) => { setCarts((all) => ({ ...all, shein: { ...all.shein, url: all.shein.url.trim() || url } })); setSite("shein"); }} /></div>}
        {site === "autre" && items.map((i, k) => (
          <div className="panel" key={i.key} onPaste={pasteShot(i.key)} data-testid={`web-preorder-item-${k}`}>
            <div className="flex justify-between items-center mb-3">
              <span className="filter-label" style={{ margin: 0 }}><Link2 size={13} className="inline mr-2" />Article {k + 1}</span>
              {items.length > 1 && <button type="button" className="icon-btn sm" onClick={() => setItems(items.filter((x) => x.key !== i.key))} title="Retirer cet article" aria-label={`Retirer l'article ${k + 1}`}><Trash2 size={13} /></button>}
            </div>
            <div className="field"><label htmlFor={`web-url-${i.key}`}>Lien de l'article</label><input id={`web-url-${i.key}`} className="input" type="url" required maxLength={2000} placeholder="https://…" value={i.url} onChange={set(i.key, "url")} data-testid={`web-preorder-url-${k}`} />
              {isCartLink(i.url) && <div className="od-note mt-2">C'est un panier SHEIN complet. <button type="button" className="y underline" onClick={() => { setCarts((all) => ({ ...all, shein: { ...all.shein, url: i.url } })); set(i.key, "url")({ target: { value: "" } }); setSite("shein"); }} data-testid={`web-preorder-to-shein-${k}`}>Le traiter comme un panier</button></div>}
              <div className="flex gap-2 flex-wrap mt-2">
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => readLink(i)} disabled={reading !== null || !i.url.trim()} data-testid={`web-preorder-read-${k}`}><Sparkles size={14} /> {reading?.key === i.key && !reading.shot ? "Lecture du lien…" : "Avec le lien (IA)"}</button>
              <label className="btn btn-ghost btn-sm cursor-pointer" aria-disabled={reading !== null} style={reading !== null ? { opacity: 0.5, pointerEvents: "none" } : undefined}><ImagePlus size={14} /> {reading?.key === i.key && reading.shot ? "Lecture de la capture…" : "Avec une capture d'écran (IA)"}
                <input type="file" className="sr-only" accept="image/*" disabled={reading !== null} onChange={(e) => { const f = e.target.files[0]; e.target.value = ""; readShot(i.key, f); }} data-testid={`web-preorder-shot-${k}`} /></label>
              </div>
              <span className="meta">La capture sert seulement à remplir le formulaire : elle n'est pas gardée. Le lien reste nécessaire pour retrouver l'article.</span></div>
            {i.info && <LinkInfo info={i.info} option={i.option} index={k} onOption={(option) => patch(i.key, null, { option })} />}
            <div className="grid sm:grid-cols-3 gap-x-4">
              <div className="field"><label htmlFor={`web-name-${i.key}`}>Nom de l'article</label><input id={`web-name-${i.key}`} className="input" required minLength={2} maxLength={200} value={i.name} onChange={set(i.key, "name")} data-testid={`web-preorder-name-${k}`} /></div>
              <div className="field"><label htmlFor={`web-opt-${i.key}`}>Taille, couleur…</label><input id={`web-opt-${i.key}`} className="input" maxLength={120} value={i.option} onChange={set(i.key, "option")} data-testid={`web-preorder-option-${k}`} /></div>
              <div className="field"><label htmlFor={`web-qty-${i.key}`}>Quantité</label><input id={`web-qty-${i.key}`} className="input" type="number" required min={1} max={50} value={i.qty} onChange={set(i.key, "qty")} data-testid={`web-preorder-qty-${k}`} /></div>
            </div>
          </div>
        ))}
        {site === "autre" && items.length < MAX_ITEMS && <button type="button" className="btn btn-ghost" onClick={add} data-testid="web-preorder-add"><Plus size={14} /> Ajouter un autre article</button>}
        {step === 3 && <div className="panel"><CartReview site={site} cart={carts[site]} /></div>}
        {(step === 0 || step === 3) && <div className="panel">
          <PreorderContact contact={contact} onChange={setContact} />
          <div className="field"><label htmlFor="web-note">Précisions (facultatif)</label><textarea id="web-note" className="input" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          {step === 0 && <button className="btn btn-primary w-full" disabled={busy} data-testid="web-preorder-submit">{busy ? "Envoi…" : "Demander un devis"}</button>}
          {step === 3 && <p className="meta">Nous vérifions ensuite les prix sur le site et t'envoyons l'offre finale, avec la date de réception. Tu peux encore la refuser.</p>}
        </div>}
        {step > 0 && <div className="flex gap-3 flex-wrap justify-between">
          {step > 1 ? <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => steps.setStep(step === 3 && !carts[site].items.length ? 1 : step - 1)} data-testid="cart-step-back"><ArrowLeft size={14} /> Retour</button>
            : site === "shein" && !carts[site].items.length && isCartLink(linkIn(carts[site].url)) ? <button type="button" className="btn btn-ghost" onClick={() => steps.next(true)} data-testid="cart-step-link">Envoyer seulement le lien</button> : <span />}
          {step < 3 ? <button className="btn btn-primary" data-testid="cart-step-next">{step === 1 ? "Voir les articles" : "Continuer"} <ArrowRight size={14} /></button>
            : <button className="btn btn-primary" disabled={busy} data-testid="web-preorder-submit"><Check size={14} /> {busy ? "Envoi…" : carts[site].items.length ? "Confirmer ma demande" : "Demander les prix"}</button>}
        </div>}
      </form>
    </div>
  );
}
