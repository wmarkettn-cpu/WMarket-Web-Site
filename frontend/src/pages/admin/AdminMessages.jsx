import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ArrowLeft, Check, CheckCheck, Download, FileText, RefreshCw, Search, Send, Trash2, TriangleAlert, Clock } from "lucide-react";
import { useAuthedApi, apiError, tnd, STATUS_LABELS } from "@/lib/api";
import { fmtDate, timeAgo } from "@/pages/admin/orderUtils";

const REFRESH_MS = 10000;
const path = (id) => `/admin/whatsapp/conversations/${encodeURIComponent(id)}`;
const nameOf = (c) => c.name || c.profile || (c.phone ? `+${c.phone}` : "Client");
const STATUS = { pending: "En attente", sent: "Envoyé", delivered: "Reçu", read: "Lu", played: "Écouté", failed: "Non remis" };

// A received file is read through the API (it needs the session), then shown from memory. Voice and photos open on demand.
function Media({ message: m }) {
  const api = useAuthedApi();
  const [url, setUrl] = useState("");
  const [state, setState] = useState("");
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const open = async () => {
    setState("Chargement…");
    try {
      setUrl(URL.createObjectURL(await api("get", "/admin/whatsapp/media", null, { params: { id: m.id }, responseType: "blob" })));
      setState("");
    } catch { setState("Fichier indisponible : plus de 7 jours, ou plus de 4 Mo"); }
  };
  const label = { image: "Voir la photo", sticker: "Voir l'autocollant", audio: "Écouter le message vocal", video: "Voir la vidéo" }[m.type] || m.media.name || "Ouvrir le document";
  if (url && ["image", "sticker"].includes(m.type)) return <img src={url} alt="Reçue du client" />;
  if (url && m.type === "audio") return <audio src={url} controls />;
  if (url && m.type === "video") return <video src={url} controls />;
  if (url) return <a className="btn btn-ghost btn-sm" href={url} download={m.media.name || "document"}><Download size={13} /> Enregistrer</a>;
  return (
    <>
      <button className="btn btn-ghost btn-sm" onClick={open} disabled={state === "Chargement…"} data-testid="wa-media-open"><FileText size={13} /> {label}</button>
      {state && <div className="meta mt-1">{state}</div>}
    </>
  );
}

const Tick = ({ message: m }) => {
  if (m.direction !== "out" || !m.status) return null;
  const Icon = m.status === "failed" ? TriangleAlert : m.status === "pending" ? Clock : m.status === "sent" ? Check : CheckCheck;
  return <span className={`wa-tick ${m.status}`} title={STATUS[m.status]}><Icon size={13} /> {STATUS[m.status]}</span>;
};

function Thread({ id, onBack, onChanged, canDelete }) {
  const api = useAuthedApi();
  const [t, setT] = useState(null);
  const [failed, setFailed] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [orderId, setOrderId] = useState("");
  const box = useRef(null);

  const load = useCallback(async () => {
    try {
      const data = await api("get", path(id));
      setT(data);
      setFailed("");
      if (data.contact.unread && !document.hidden) { await api("post", `${path(id)}/read`); onChanged(); }
    } catch (e) { setFailed(apiError(e, "Chargement impossible")); }
  }, [api, id, onChanged]);
  useEffect(() => {
    load();
    const timer = setInterval(() => { if (!document.hidden) load(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  const last = t?.messages.at(-1)?.id;
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [last]);

  const post = async (route, body) => {
    setBusy(true);
    try {
      await api("post", `${path(id)}/${route}`, body);
      setText("");
      await load();
      onChanged();
    } catch (e) { toast.error(apiError(e, "Message non envoyé")); }
    finally { setBusy(false); }
  };
  const send = (e) => { e?.preventDefault(); if (text.trim() && !busy) post("messages", { text }); };

  const remove = async () => {
    if (!window.confirm("Supprimer définitivement cette conversation ? Les commandes du client sont conservées.")) return;
    try { await api("delete", `/v1/whatsapp/conversations/${encodeURIComponent(id)}`); toast.success("Conversation supprimée"); onBack(); onChanged(); }
    catch (e) { toast.error(apiError(e, "Suppression impossible")); }
  };

  if (!t) return <div className="empty">{failed || "Chargement…"}</div>;
  const c = t.contact;
  const chosen = orderId || t.orders[0]?.id;
  return (
    <>
      <div className="wa-head">
        <button className="icon-btn sm wa-back" onClick={onBack} title="Retour aux conversations" data-testid="wa-back"><ArrowLeft size={15} /></button>
        <div className="min-w-0">
          <b>{nameOf(c)}</b>
          <div className="meta">{c.phone ? <a href={`tel:+${c.phone}`}>+{c.phone}</a> : "Numéro masqué par le client"}{c.name && c.profile && c.profile !== c.name ? ` · ${c.profile} sur WhatsApp` : ""}</div>
        </div>
        {canDelete && t.messages.length > 0 && <button className="icon-btn sm" style={{ marginLeft: "auto" }} onClick={remove} title="Supprimer la conversation" data-testid="wa-delete"><Trash2 size={14} /></button>}
      </div>
      {t.orders.length > 0 && (
        <div className="wa-orders" data-testid="wa-orders">
          {t.orders.map((o) => <span key={o.id} className={`status ${o.status}`}>{o.number} · {STATUS_LABELS[o.status]} · {tnd(o.total)}</span>)}
        </div>
      )}
      <div className="wa-thread" ref={box} data-testid="wa-thread">
        {t.messages.length === 0 && <div className="empty">Aucun message avec ce client.</div>}
        {t.messages.map((m) => (
          <div key={m.id} className={`wa-msg ${m.direction}`}>
            {m.media && <Media message={m} />}
            {m.text && <div className="wa-text" dir="auto">{m.text}</div>}
            <div className="meta">{fmtDate(m.at)}{m.by ? ` · ${m.by === "système" ? "automatique" : m.by}` : ""} <Tick message={m} /></div>
            {m.error && <div className="wa-error">{m.error}</div>}
          </div>
        ))}
      </div>
      {failed && <div className="od-note">{failed}</div>}
      {t.open_until ? (
        <form className="wa-form" onSubmit={send}>
          <textarea className="input" rows={2} maxLength={4096} dir="auto" aria-label="Réponse" placeholder="Écris ta réponse…" value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} data-testid="wa-input" />
          <button className="btn btn-primary btn-sm" disabled={busy || !text.trim()} data-testid="wa-send"><Send size={13} /> Envoyer</button>
        </form>
      ) : (
        <div className="wa-closed" data-testid="wa-closed">
          <div className="meta">WhatsApp n'autorise une réponse libre que dans les 24 h après un message du client.
            {t.orders.length ? " Tu peux lui envoyer une question au sujet d'une commande ; dès qu'il répond, la discussion s'ouvre." : " Il n'a pas de commande : attends son prochain message."}</div>
          {t.orders.length > 0 && (
            <div className="flex gap-2 flex-wrap mt-2">
              <select className="input orders-select" aria-label="Commande" value={chosen} onChange={(e) => setOrderId(e.target.value)}>
                {t.orders.map((o) => <option key={o.id} value={o.id}>{o.number}</option>)}
              </select>
              <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => post("question", { order_id: chosen })} data-testid="wa-question"><Send size={13} /> Demander une réponse</button>
            </div>
          )}
        </div>
      )}
    </>
  );
}

// WhatsApp conversations with the clients (backend/wa_inbox.py)
export default function AdminMessages({ initial = "", onUnread, canDelete }) {
  const api = useAuthedApi();
  const [list, setList] = useState(null);
  const [failed, setFailed] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(initial);
  useEffect(() => { const t = setTimeout(() => setQuery(q), 300); return () => clearTimeout(t); }, [q]);
  const load = useCallback(() => api("get", "/admin/whatsapp/conversations", null, { params: { q: query || undefined } })
    .then((r) => { setList(r); setFailed(""); if (!query) onUnread(r.items.filter((c) => c.unread > 0).length); })
    .catch((e) => setFailed(apiError(e, "Chargement impossible"))), [api, query, onUnread]);
  useEffect(() => {
    load();
    const timer = setInterval(() => { if (!document.hidden) load(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <div data-testid="admin-messages">
      {list && !list.enabled && <div className="od-note mb-4">WhatsApp n'est pas encore configuré : voir l'onglet Configuration (super admin).</div>}
      <div className={`wa-inbox ${open ? "is-open" : ""}`}>
        <div className="wa-list">
          <div className="wa-tools">
            <div className="search"><Search size={14} /><input placeholder="Nom ou numéro" aria-label="Chercher une conversation" value={q} onChange={(e) => setQ(e.target.value)} data-testid="wa-search" /></div>
            <button className="icon-btn sm" onClick={load} title="Actualiser"><RefreshCw size={14} /></button>
          </div>
          {failed && <div className="empty">{failed}</div>}
          {!list && !failed && <div className="empty">Chargement…</div>}
          {list?.items.length === 0 && <div className="empty">{query ? "Aucun résultat." : "Aucune conversation pour l'instant."}</div>}
          {list?.items.map((c) => (
            <button key={c.id} className={`wa-row ${open === c.id ? "active" : ""}`} onClick={() => setOpen(c.id)} data-testid={`wa-row-${c.id}`}>
              <span className="wa-row-top"><b>{nameOf(c)}</b><span className="meta">{c.last_at ? timeAgo(c.last_at) : ""}</span></span>
              <span className="wa-row-top"><span className="wa-last" dir="auto">{c.last_direction === "out" ? "Toi : " : ""}{c.last_text}</span>{c.unread > 0 && <span className="wa-unread">{c.unread}</span>}</span>
            </button>
          ))}
        </div>
        <div className="wa-pane">
          {open ? <Thread key={open} id={open} onBack={() => setOpen("")} onChanged={load} canDelete={canDelete} /> : <div className="empty">Choisis une conversation.</div>}
        </div>
      </div>
    </div>
  );
}
