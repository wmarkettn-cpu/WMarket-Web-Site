import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Copy, Download, ExternalLink, Eye, EyeOff, Plus, Trash2 } from "lucide-react";
import { useAuthedApi, apiError } from "@/lib/api";
import PlatformIcon, { PLATFORM_LABELS } from "@/links/PlatformIcon";
import { isSafeUrl } from "@/links/track";
import LinkStats from "@/pages/admin/LinkStats";
import { viewsOf } from "@/pages/admin/views";

const PAGE = "https://www.wmarket.tn/links";
let drafts = 0; // key of a link not saved yet

const Field = ({ id, label, children }) => <div className="field"><label htmlFor={id}>{label}</label>{children}</div>;

function LinkCard({ link, platforms, first, last, onChange, onMove, onRemove }) {
  const id = `link-${link.key}`;
  const set = (k) => (e) => onChange({ ...link, [k]: e.target.value });
  const name = link.title || "ce lien";
  return (
    <div className="panel mb-3" style={{ padding: 16, opacity: link.active ? 1 : 0.65 }} data-testid="link-card">
      <div className="flex items-center gap-2 flex-wrap mb-3">
        <PlatformIcon platform={link.platform} size={20} />
        <b className="flex-1" style={{ minWidth: 120 }}>{link.title || "Nouveau lien"}</b>
        <span className={`notif-chip ${link.active ? "ok" : "ko"}`}>{link.active ? "affiché" : "masqué"}</span>
        <button type="button" className="icon-btn sm" disabled={first} onClick={() => onMove(-1)} title={`Monter ${name}`} aria-label={`Monter ${name}`}><ArrowUp size={14} /></button>
        <button type="button" className="icon-btn sm" disabled={last} onClick={() => onMove(1)} title={`Descendre ${name}`} aria-label={`Descendre ${name}`}><ArrowDown size={14} /></button>
        <button type="button" className="icon-btn sm" onClick={() => onChange({ ...link, active: !link.active })} title={`${link.active ? "Masquer" : "Afficher"} ${name}`} aria-label={`${link.active ? "Masquer" : "Afficher"} ${name}`} data-testid="link-toggle">{link.active ? <Eye size={14} /> : <EyeOff size={14} />}</button>
        <button type="button" className="icon-btn sm" onClick={onRemove} title={`Supprimer ${name}`} aria-label={`Supprimer ${name}`} data-testid="link-remove"><Trash2 size={14} /></button>
      </div>
      <div className="grid sm:grid-cols-2 gap-x-4">
        <Field id={`${id}-platform`} label="Plateforme">
          <select id={`${id}-platform`} className="input" value={link.platform} data-testid="link-platform"
            onChange={(e) => onChange({ ...link, platform: e.target.value, title: !link.title || link.title === PLATFORM_LABELS[link.platform] ? PLATFORM_LABELS[e.target.value] : link.title })}>
            {platforms.map((p) => <option key={p} value={p}>{PLATFORM_LABELS[p] || p}</option>)}
          </select>
        </Field>
        <Field id={`${id}-title`} label="Titre"><input id={`${id}-title`} className="input" required maxLength={40} value={link.title} onChange={set("title")} data-testid="link-title" /></Field>
        <Field id={`${id}-description`} label="Description"><input id={`${id}-description`} className="input" maxLength={120} value={link.description} onChange={set("description")} data-testid="link-description" /></Field>
        <Field id={`${id}-url`} label="Adresse">
          <div className="flex gap-2 items-center">
            <input id={`${id}-url`} className="input" required maxLength={500} inputMode="url" autoCapitalize="none" spellCheck={false} placeholder="https://…" value={link.url} onChange={set("url")} data-testid="link-url" />
            {isSafeUrl(link.url) && <a className="icon-btn sm" style={{ flex: "none" }} href={link.url} target="_blank" rel="noreferrer" title="Essayer l'adresse" aria-label={`Essayer l'adresse de ${name}`}><ExternalLink size={14} /></a>}
          </div>
        </Field>
      </div>
    </div>
  );
}

const keyed = (items) => items.map((i) => ({ ...i, key: i.id }));

function LinksEditor() {
  const api = useAuthedApi();
  const [data, setData] = useState(null); // what the server has
  const [items, setItems] = useState([]);
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState(false);
  const show = useCallback((r) => { setData(r); setItems(keyed(r.items)); }, []);
  const load = useCallback(() => {
    setFailed("");
    api("get", "/admin/links").then(show).catch((e) => setFailed(apiError(e, "Chargement impossible")));
  }, [api, show]);
  useEffect(() => { load(); }, [load]);
  const dirty = !!data && JSON.stringify(keyed(data.items)) !== JSON.stringify(items);
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (e) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const move = (i, by) => { const next = [...items]; [next[i], next[i + by]] = [next[i + by], next[i]]; setItems(next); };
  const add = () => { drafts += 1; setItems([...items, { key: `new-${drafts}`, platform: "youtube", title: "YouTube", description: "", url: "", active: true }]); };
  const remove = (l) => window.confirm(`Supprimer « ${l.title || "ce lien"} » ? Pour le retirer seulement quelque temps, masque-le.`) && setItems(items.filter((x) => x !== l));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      show(await api("put", "/admin/links", { version: data.version, items: items.map(({ key, ...l }) => l) }));
      toast.success("Page de liens enregistrée : visible d'ici une minute environ");
    } catch (err) { toast.error(apiError(err, "Enregistrement impossible")); }
    finally { setBusy(false); }
  };

  if (failed) return <div className="empty">{failed} <button className="btn btn-ghost btn-sm" onClick={load}>Réessayer</button></div>;
  if (!data) return <div className="empty">Chargement…</div>;
  return (
    <form onSubmit={save} data-testid="links-editor">
      <p className="meta mb-4">Les boutons de la page <a className="y" href={PAGE} target="_blank" rel="noreferrer">wmarket.tn/links</a>, dans l'ordre affiché. Le bouton « Découvrir notre boutique » est toujours en haut. Le QR Code ne change jamais, quelles que soient tes modifications.</p>
      {items.map((l, i) => (
        <LinkCard key={l.key} link={l} platforms={data.platforms} first={i === 0} last={i === items.length - 1}
          onChange={(next) => setItems(items.map((x) => (x === l ? next : x)))} onMove={(by) => move(i, by)} onRemove={() => remove(l)} />
      ))}
      {!items.length && <div className="empty">Aucun lien : seule la boutique est proposée.</div>}
      <div className="flex gap-2 flex-wrap items-center">
        <button type="button" className="btn btn-ghost btn-sm" onClick={add} disabled={items.length >= data.max} data-testid="links-add"><Plus size={14} /> Ajouter un réseau</button>
        <button className="btn btn-primary btn-sm" disabled={busy || !dirty} data-testid="links-save">{busy ? "Enregistrement…" : "Enregistrer"}</button>
        {dirty && !busy && <><button type="button" className="btn btn-ghost btn-sm" onClick={() => setItems(keyed(data.items))}>Annuler</button><span className="meta" role="status">Modifications non enregistrées</span></>}
      </div>
    </form>
  );
}

function QrCode() {
  const copy = () => navigator.clipboard.writeText(PAGE).then(() => toast.success("Adresse copiée"), () => toast.error(`Copie impossible : ${PAGE}`));
  return (
    <div className="panel grid md:grid-cols-[280px_1fr] gap-6 items-start" data-testid="links-qr">
      <img src="/links/qr-wmarket.svg" alt="QR Code de la page wmarket.tn/links" width="280" height="280" style={{ width: "100%", maxWidth: 280, height: "auto", borderRadius: 8 }} />
      <div>
        <h3 className="display mb-3" style={{ fontSize: 20 }}>Un seul QR Code, pour toujours</h3>
        <p className="mb-3" style={{ fontSize: 14, lineHeight: 1.6 }}>Il ouvre <b>wmarket.tn/links</b>, jamais directement un réseau social : tu peux modifier les liens sans rien réimprimer.</p>
        <div className="flex gap-2 flex-wrap mb-4">
          <a className="btn btn-primary btn-sm" href="/links/qr-wmarket.png" download="qr-code-wmarket.png" data-testid="qr-png"><Download size={14} /> PNG haute résolution</a>
          <a className="btn btn-ghost btn-sm" href="/links/qr-wmarket.svg" download="qr-code-wmarket.svg" data-testid="qr-svg"><Download size={14} /> SVG pour l'imprimeur</a>
          <button type="button" className="btn btn-ghost btn-sm" onClick={copy}><Copy size={14} /> Copier l'adresse</button>
        </div>
        <ul className="meta" style={{ lineHeight: 1.8, listStyle: "disc", paddingLeft: 18 }}>
          <li>Imprime-le à 2,5 cm de côté au minimum, et plus grand pour une affiche.</li>
          <li>Garde la marge claire autour du code, sans texte ni image dessus.</li>
          <li>Ne change pas ses couleurs et ne l'étire pas. Essaie-le avec un téléphone avant un gros tirage.</li>
          <li>Pour une campagne en ligne, utilise un lien comme <b>wmarket.tn/links?utm_source=flyer</b> : ses visites sont comptées à part.</li>
        </ul>
      </div>
    </div>
  );
}

/** Ready to print: drawn by docs/qr-code/affiche.html. */
function Poster() {
  return (
    <div className="panel grid md:grid-cols-[280px_1fr] gap-6 items-start mt-6" data-testid="links-poster">
      <img src="/links/affiche-wmarket.png" alt="Affiche de la boutique avec le QR Code" width="280" height="396" loading="lazy" style={{ width: "100%", maxWidth: 280, height: "auto", borderRadius: 8 }} />
      <div>
        <h3 className="display mb-3" style={{ fontSize: 20 }}>L'affiche pour la boutique</h3>
        <p className="mb-3" style={{ fontSize: 14, lineHeight: 1.6 }}>Prête à imprimer en A4, avec le même QR Code permanent.</p>
        <div className="flex gap-2 flex-wrap mb-4">
          <a className="btn btn-primary btn-sm" href="/links/affiche-wmarket.pdf" download="affiche-wmarket.pdf" data-testid="poster-pdf"><Download size={14} /> PDF à imprimer</a>
          <a className="btn btn-ghost btn-sm" href="/links/affiche-wmarket.png" download="affiche-wmarket.png" data-testid="poster-png"><Download size={14} /> Image PNG</a>
        </div>
        <ul className="meta" style={{ lineHeight: 1.8, listStyle: "disc", paddingLeft: 18 }}>
          <li>Imprime le PDF en couleur, sur du papier épais. Il reste net en A3.</li>
          <li>Colle-la à hauteur des yeux, près de la caisse ou sur la vitrine.</li>
          <li>Préfère un papier ou un plastique mat : les reflets gênent le scan.</li>
        </ul>
      </div>
    </div>
  );
}

/** The public page /links (src/links): its buttons, its visits and its QR code. */
export default function AdminLinks({ me, view, onView }) {
  return (
    <div data-testid="admin-links">
      <div className="pills mb-6">
        {viewsOf("links", me).map(([k, l]) => <button key={k} type="button" className={`pill ${view === k ? "active" : ""}`} onClick={() => onView(k)} data-testid={`links-view-${k}`}>{l}</button>)}
      </div>
      {view === "links" && <LinksEditor />}
      {view === "stats" && <LinkStats />}
      {view === "qr" && <><QrCode /><Poster /></>}
    </div>
  );
}
