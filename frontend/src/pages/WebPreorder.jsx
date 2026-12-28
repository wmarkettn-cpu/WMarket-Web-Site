import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Trash2, CheckCircle2, Link2 } from "lucide-react";
import { useAuthedApi, apiError } from "@/lib/api";
import PreorderContact, { usePreorderContact } from "@/components/preorder/PreorderContact";

const MAX_ITEMS = 10;

/** Quote request for articles found on other sites: the shop answers with a price and an estimated date. */
export default function WebPreorder() {
  const api = useAuthedApi();
  const nextKey = useRef(1);
  const [items, setItems] = useState([{ key: 0, url: "", name: "", option: "", qty: 1 }]);
  const [contact, setContact, phoneOk] = usePreorderContact();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  useEffect(() => { window.scrollTo(0, 0); }, [done]);

  const set = (key, field) => (e) => setItems(items.map((i) => (i.key === key ? { ...i, [field]: e.target.value } : i)));
  const add = () => setItems([...items, { key: nextKey.current++, url: "", name: "", option: "", qty: 1 }]);

  const submit = async (e) => {
    e.preventDefault();
    if (!phoneOk) return toast.error("Numéro de téléphone invalide");
    const bad = items.findIndex((i) => !/^https?:\/\/[^\s/]+\S*$/i.test(i.url.trim()));
    if (bad >= 0) return toast.error(`Article ${bad + 1} : colle le lien complet, qui commence par https://`);
    setBusy(true);
    try {
      setDone(await api("post", "/preorders/web", {
        items: items.map(({ key, ...i }) => ({ ...i, url: i.url.trim(), qty: Number(i.qty) })), customer: contact, note }));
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
      <h1 className="section-title">Commander depuis un lien</h1>
      <p className="text-[color:var(--texte-2)] mb-6">Tu as trouvé un article sur un autre site ? Colle son lien. Nous te répondons avec un prix et une date de réception estimée. Rien n'est commandé tant que tu n'as pas accepté l'offre.</p>
      <form onSubmit={submit} className="grid gap-4">
        {items.map((i, k) => (
          <div className="panel" key={i.key} data-testid={`web-preorder-item-${k}`}>
            <div className="flex justify-between items-center mb-3">
              <span className="filter-label" style={{ margin: 0 }}><Link2 size={13} className="inline mr-2" />Article {k + 1}</span>
              {items.length > 1 && <button type="button" className="icon-btn sm" onClick={() => setItems(items.filter((x) => x.key !== i.key))} title="Retirer cet article" aria-label={`Retirer l'article ${k + 1}`}><Trash2 size={13} /></button>}
            </div>
            <div className="field"><label htmlFor={`web-url-${i.key}`}>Lien de l'article</label><input id={`web-url-${i.key}`} className="input" type="url" required maxLength={2000} placeholder="https://…" value={i.url} onChange={set(i.key, "url")} data-testid={`web-preorder-url-${k}`} /></div>
            <div className="grid sm:grid-cols-3 gap-x-4">
              <div className="field"><label htmlFor={`web-name-${i.key}`}>Nom de l'article</label><input id={`web-name-${i.key}`} className="input" required minLength={2} maxLength={200} value={i.name} onChange={set(i.key, "name")} data-testid={`web-preorder-name-${k}`} /></div>
              <div className="field"><label htmlFor={`web-opt-${i.key}`}>Taille, couleur…</label><input id={`web-opt-${i.key}`} className="input" maxLength={120} value={i.option} onChange={set(i.key, "option")} data-testid={`web-preorder-option-${k}`} /></div>
              <div className="field"><label htmlFor={`web-qty-${i.key}`}>Quantité</label><input id={`web-qty-${i.key}`} className="input" type="number" required min={1} max={50} value={i.qty} onChange={set(i.key, "qty")} data-testid={`web-preorder-qty-${k}`} /></div>
            </div>
          </div>
        ))}
        {items.length < MAX_ITEMS && <button type="button" className="btn btn-ghost" onClick={add} data-testid="web-preorder-add"><Plus size={14} /> Ajouter un autre article</button>}
        <div className="panel">
          <PreorderContact contact={contact} onChange={setContact} />
          <div className="field"><label htmlFor="web-note">Précisions (facultatif)</label><textarea id="web-note" className="input" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          <button className="btn btn-primary w-full" disabled={busy} data-testid="web-preorder-submit">{busy ? "Envoi…" : "Demander un devis"}</button>
        </div>
      </form>
    </div>
  );
}
