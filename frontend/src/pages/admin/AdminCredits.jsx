import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { BellRing, Download, FileText, MessageCircle, Plus, Search, Send, Trash2, X } from "lucide-react";
import { useAuthedApi, can, apiError, fmtDate, tnd, todayTn, CREDIT_STATUS_LABELS, CREDIT_TONES, STATUS_LABELS } from "@/lib/api";
import CreditDetail, { CREDITS_URL as URL, SentMessages, saveBlob } from "@/pages/admin/CreditDetail";
import CreditCampaigns from "@/pages/admin/CreditCampaigns";
import CreditImport from "@/pages/admin/CreditImport";
import { CreditOrder, ClientsView, CREDIT_FILTERS, CreditsView, Due, given, Paid, useExport } from "@/pages/admin/CreditLists";
import CreditStats from "@/pages/admin/CreditStats";
import DirectCredit from "@/pages/admin/DirectCredit";
import { notifFailures, notifSentVia, waPhone } from "@/pages/admin/orderUtils";
import { viewsOf } from "@/pages/admin/views";

const NO_CLIENT = { name: "", phone: "", email: "", address: "", note: "", user_id: null, limit: null, blocked: false, allowed: false };

const Modal = ({ title, onClose, children, testid, wide }) => (
  <div className="modal" style={{ zIndex: 70 }}><div className={`modal-box ${wide ? "modal-wide" : ""}`} data-testid={testid}>
    <div className="modal-head"><h3>{title}</h3><button type="button" onClick={onClose} title="Fermer"><X size={20} /></button></div>
    <div style={{ padding: 22 }}>{children}</div>
  </div></div>
);

/** From an order, or for an article that is not on the site. `client`: opened from this client's file. */
function NewCredit({ client, defaultLimit, onClose, onCreated }) {
  const [direct, setDirect] = useState(!!client);
  return (
    <Modal title="Nouveau crédit" onClose={onClose} testid="credit-new-modal">
      {!client && <div className="flex gap-2 flex-wrap mb-3">
        {[[false, "Depuis une commande"], [true, "Article hors catalogue"]].map(([k, l]) => <button key={l} type="button" className={`pill pill-sm ${direct === k ? "active" : ""}`} aria-pressed={direct === k} onClick={() => setDirect(k)} data-testid={`credit-new-${k ? "direct" : "order"}`}>{l}</button>)}
      </div>}
      {direct ? <DirectCredit client={client} defaultLimit={defaultLimit} onCreated={onCreated} /> : <OrderCredit onCreated={onCreated} />}
    </Modal>
  );
}

/** The order is neither cancelled, paid, nor already on credit. */
function OrderCredit({ onCreated }) {
  const api = useAuthedApi();
  const [q, setQ] = useState("");
  const [list, setList] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let on = true;
    const t = setTimeout(() => api("get", `${URL}/orders`, undefined, { params: { q } }).then((r) => on && setList(r)).catch((e) => on && toast.error(apiError(e))), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, q]);
  const create = async (o) => {
    setBusy(true);
    try { onCreated((await api("post", URL, { order_id: o.id })).id); } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };
  return (
    <>
      <p className="meta mb-3">Choisis la commande concernée. La fiche client est créée si elle n'existe pas encore ; tu fixes ensuite le montant et les dates.</p>
      <div className="search mb-3" style={{ maxWidth: "none" }}><Search size={15} /><input autoFocus placeholder="N° de commande, nom ou téléphone…" maxLength={80} value={q} onChange={(e) => setQ(e.target.value)} data-testid="credit-order-search" /></div>
      {!list ? <div className="meta">Chargement…</div> : list.map((o) => (
        <div key={o.id} className="line items-center gap-3">
          <span className="min-w-0"><b className="mono">{o.number}</b> · {o.client} <span className="meta">{o.phone} · {fmtDate(o.created_at)} · {STATUS_LABELS[o.status]} · {o.account ? "avec compte" : "sans compte"}</span></span>
          <span className="whitespace-nowrap"><span className="mono mr-2">{tnd(o.total)}</span><button className="btn btn-primary btn-sm" disabled={busy} onClick={() => create(o)} data-testid={`credit-order-${o.number}`}>Choisir</button></span>
        </div>
      ))}
      {list?.length === 0 && <div className="meta">Aucune commande possible. Une commande annulée, déjà encaissée ou déjà à crédit n'apparaît pas.</div>}
    </>
  );
}

function ClientForm({ client, onClose, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState(() => { const x = { ...NO_CLIENT, ...client }; return { ...Object.fromEntries(Object.keys(NO_CLIENT).map((k) => [k, x[k]])), limit: x.limit ?? "" }; });
  const [q, setQ] = useState("");
  const [accounts, setAccounts] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.trim().length < 2) { setAccounts([]); return undefined; }
    let on = true;
    const t = setTimeout(() => api("get", `${URL}/accounts`, undefined, { params: { q } }).then((r) => on && setAccounts(r)).catch(() => {}), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, q]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const pick = (a) => { setF({ ...f, user_id: a.user_id, name: f.name || a.name || "", email: f.email || a.email || "", phone: f.phone || a.phone || "" }); setQ(""); };
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const body = { ...f, limit: f.limit === "" ? null : Number(f.limit) };
      const c = await (client?.id ? api("put", `${URL}/clients/${client.id}`, body) : api("post", `${URL}/clients`, body));
      toast.success("Fiche enregistrée");
      onSaved(c.id);
    } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  return (
    <Modal title={client?.id ? "Modifier la fiche" : "Nouvelle fiche client"} onClose={onClose} testid="credit-client-form">
      <form onSubmit={save}>
        <div className="od-box mb-4">
          {f.user_id ? <div className="flex justify-between items-center gap-2"><span>Compte du site rattaché</span><button type="button" className="btn btn-ghost btn-sm" onClick={() => setF({ ...f, user_id: null, allowed: false })}>Détacher</button></div> : <>
            <label className="meta" htmlFor="client-account">Rattacher un compte du site (facultatif)</label>
            <input id="client-account" className="input" placeholder="Nom ou e-mail du compte…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="credit-client-account" />
            {accounts.map((a) => <div key={a.user_id} className="line items-center"><span>{a.name || "Sans nom"} <span className="meta">{a.email}</span></span><button type="button" className="btn btn-ghost btn-sm" onClick={() => pick(a)}>Choisir</button></div>)}</>}
        </div>
        <div className="grid sm:grid-cols-2 gap-x-4">
          <div className="field"><label htmlFor="client-name">Nom complet</label><input id="client-name" className="input" required minLength={2} maxLength={120} value={f.name} onChange={set("name")} data-testid="credit-client-name" /></div>
          <div className="field"><label htmlFor="client-phone">Téléphone</label><input id="client-phone" className="input" type="tel" required pattern="[0-9+ ]{8,20}" value={f.phone} onChange={set("phone")} data-testid="credit-client-phone" /></div>
          <div className="field"><label htmlFor="client-email">E-mail</label><input id="client-email" className="input" type="email" maxLength={200} value={f.email} onChange={set("email")} /></div>
          <div className="field"><label htmlFor="client-limit">Plafond de crédit (DT)</label><input id="client-limit" className="input" type="number" min={0} step="0.001" placeholder="Plafond général" value={f.limit} onChange={set("limit")} data-testid="credit-client-limit" /></div>
        </div>
        <div className="field"><label htmlFor="client-address">Adresse</label><input id="client-address" className="input" maxLength={300} value={f.address} onChange={set("address")} /></div>
        <div className="field"><label htmlFor="client-note">Note interne</label><textarea id="client-note" className="input" rows={2} maxLength={2000} value={f.note} onChange={set("note")} /></div>
        <label className="check mb-2"><input type="checkbox" checked={f.allowed} disabled={!f.user_id || f.blocked} onChange={(e) => setF({ ...f, allowed: e.target.checked })} data-testid="credit-client-allowed" /> Ce client peut demander un crédit en ligne {!f.user_id && <span className="meta">(rattache d'abord son compte)</span>}</label>
        <label className="check mb-4"><input type="checkbox" checked={f.blocked} onChange={(e) => setF({ ...f, blocked: e.target.checked, allowed: f.allowed && !e.target.checked })} /> Ne plus accorder de crédit à ce client</label>
        <button className="btn btn-primary w-full" disabled={busy} data-testid="credit-client-save">Enregistrer</button>
      </form>
    </Modal>
  );
}

const CHANNELS = [["site", "Notification sur le site"], ["email", "E-mail"], ["whatsapp", "WhatsApp"]];

/** One message about all the credits of the client, by every channel or only some. */
function ClientNotice({ c, onSent }) {
  const api = useAuthedApi();
  const [kind, setKind] = useState(c.summary ? "bilan" : "libre");
  const [text, setText] = useState("");
  const [off, setOff] = useState([]); // channels the shop unticked
  const [busy, setBusy] = useState(false);
  const problem = (k) => c.reach.problems[k] || (k === "whatsapp" && kind === "libre" && !c.reach.chat ? "message libre possible seulement si le client a écrit dans les dernières 24 h" : "");
  const channels = CHANNELS.map(([k]) => k).filter((k) => !problem(k) && !off.includes(k));
  const body = kind === "bilan" ? c.summary : text.trim();
  const send = async () => {
    setBusy(true);
    try {
      const n = await api("post", `${URL}/clients/${c.id}/message`, { kind, text, channels });
      const last = n.messages[n.messages.length - 1];
      notifFailures(last.sent).forEach((m) => toast.error(m));
      const via = [last.site && "le site", notifSentVia(last.sent)].filter(Boolean).join(", ");
      if (via) { toast.success(`Client prévenu par ${via}`); setText(""); }
      onSent(n);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <div className="od-box mb-4" data-testid="credit-client-notice">
      <h4 className="display mb-2" style={{ fontSize: 16 }}>Notifier le client</h4>
      <div className="flex gap-2 flex-wrap mb-3">
        {[["bilan", "Bilan de ses crédits"], ["libre", "Message libre"]].map(([k, l]) => <button key={k} type="button" disabled={k === "bilan" && !c.summary} className={`pill pill-sm ${kind === k ? "active" : ""}`} onClick={() => setKind(k)} data-testid={`credit-notice-${k}`}>{l}</button>)}
      </div>
      {kind === "bilan" ? <div className="od-note mb-3" style={{ whiteSpace: "pre-line", maxHeight: 220, overflowY: "auto" }} data-testid="credit-notice-preview">{c.summary}</div>
        : <textarea className="input mb-3" rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Écrire au client…" aria-label="Message au client" data-testid="credit-notice-text" />}
      {CHANNELS.map(([k, l]) => (
        <div key={k} className="mb-2"><label className="check"><input type="checkbox" checked={channels.includes(k)} disabled={!!problem(k)} onChange={(e) => setOff(e.target.checked ? off.filter((x) => x !== k) : [...off, k])} data-testid={`credit-notice-channel-${k}`} />
          <span>{l}{problem(k) && <span className="meta"> ({problem(k)})</span>}</span></label></div>
      ))}
      <div className="flex gap-2 flex-wrap mt-2">
        <button type="button" className="btn btn-primary btn-sm" disabled={busy || !body || !channels.length} onClick={send} data-testid="credit-notice-send"><Send size={13} /> {busy ? "Envoi…" : "Envoyer"}</button>
        {body && <a className="btn btn-sm btn-wa" href={`https://wa.me/${waPhone(c.phone)}?text=${encodeURIComponent(`Bonjour ${c.name},\n\n${body}\n\nWMARKET`)}`} target="_blank" rel="noreferrer" data-testid="credit-notice-wa"><MessageCircle size={13} /> Ouvrir dans WhatsApp</a>}
      </div>
      {c.messages.length > 0 && <details className="mt-3"><summary className="meta" style={{ cursor: "pointer" }}>Messages envoyés ({c.messages.length})</summary><SentMessages list={c.messages} /></details>}
    </div>
  );
}

function ClientFile({ me, id, onClose, onOpen, onEdit, onGone, onCredit }) {
  const api = useAuthedApi();
  const save = useExport();
  const [c, setC] = useState(null);
  const [shown, setShown] = useState("ouvert"); // ouvert | soldee | "" (all)
  const load = useCallback(() => api("get", `${URL}/clients/${id}`).then(setC).catch((e) => { toast.error(apiError(e)); onClose(); }), [api, id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  const statement = async () => { try { saveBlob(await api("get", `${URL}/clients/${id}/statement`, undefined, { responseType: "blob" }), `releve-${c.name}-${todayTn()}.pdf`); } catch { toast.error("Relevé indisponible"); } };
  const remove = async () => {
    if (!window.confirm(`Supprimer la fiche de ${c.name} ?`)) return;
    try { await api("delete", `${URL}/clients/${id}`); toast.success("Fiche supprimée"); onGone(); } catch (e) { toast.error(apiError(e)); }
  };
  if (!c) return null;
  const isOpen = (x) => x.status === "demande" || (x.status === "active" && x.balance > 0);
  const groups = [["ouvert", "En cours", isOpen], ["soldee", "Soldés", (x) => x.status === "soldee"], ["", "Tous", () => true]];
  const list = c.credits.filter(groups.find(([k]) => k === shown)[2]);
  return (
    <Modal wide title={c.name} onClose={onClose} testid="credit-client-file">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4" data-testid="credit-client-figures">
        {[["Accordé", tnd(c.granted), `${c.credits.length} crédit(s)`], ["Réglé", tnd(c.paid), c.waived > 0 ? `${tnd(c.waived)} de remises` : ""], ["Doit", tnd(c.balance), `${c.active} en cours`],
          ["En retard", tnd(c.late_amount), c.late_since ? `depuis le ${fmtDate(c.late_since)}` : "aucun retard"]].map(([k, v, sub]) => <div className="stat" key={k} style={{ padding: 14 }}><div className="k">{k}</div><div className="v po-v" style={{ fontSize: 20 }}>{v}</div><div className="meta mt-1">{sub}</div></div>)}
      </div>
      <div className="od-box mb-4">
        <span className="tag-note admin">{c.user_id ? "Avec compte" : "Sans compte"}</span> {c.allowed && <span className="tag-note">Peut demander un crédit</span>} {c.blocked && <span className="status risk-high">Crédit bloqué</span>}
        <div className="mono mt-2">{c.phone}</div>
        <div className="meta">{[c.email, c.address].filter(Boolean).join(" · ")}</div>
        {c.note && <div className="od-note mt-2" style={{ whiteSpace: "pre-line" }}>{c.note}</div>}
        {c.same_phone.map((x) => <div key={x.id} className="od-note mt-2">Même téléphone que la fiche « {x.name} », qui doit {tnd(x.balance)}.</div>)}
        {c.next_due && <div className="line mt-2"><span>Prochaine échéance</span><span>{tnd(c.next_due.amount)} le {fmtDate(c.next_due.due)}</span></div>}
        <div className="line"><span>Plafond</span><span>{c.limit === null ? "Aucun" : `${tnd(c.limit)} · disponible ${tnd(c.available)}`}</span></div>
      </div>
      <div className="flex gap-2 flex-wrap mb-4">
        <button className="btn btn-primary btn-sm" onClick={() => onEdit(c.id)} data-testid="credit-client-edit">Modifier</button>
        {!c.blocked && <button className="btn btn-ghost btn-sm" onClick={() => onCredit(c)} data-testid="credit-client-credit"><Plus size={13} /> Nouveau crédit</button>}
        <button className="btn btn-ghost btn-sm" onClick={statement}><FileText size={13} /> Relevé (PDF)</button>
        {c.credits.length > 0 && <button className="btn btn-ghost btn-sm" onClick={() => save("export", { client_id: id }, `credits-${c.name}-${todayTn()}.xlsx`)} data-testid="credit-client-xlsx"><Download size={13} /> Excel</button>}
        {!c.credits.length && <button className="btn btn-ghost btn-sm danger" onClick={remove}><Trash2 size={13} /> Supprimer</button>}
      </div>
      <div className="flex gap-2 flex-wrap mb-3" role="group" aria-label="Crédits du client">
        {groups.map(([k, l, test]) => <button key={k} type="button" className={`pill pill-sm ${shown === k ? "active" : ""}`} aria-pressed={shown === k} onClick={() => setShown(k)} data-testid={`credit-client-show-${k || "tous"}`}>{l}<span className="pill-count">{c.credits.filter(test).length}</span></button>)}
      </div>
      <div className="overflow-x-auto mb-4"><table className="table" data-testid="credit-client-credits">
        <thead><tr><th>Crédit</th><th>Commande</th><th>État</th><th>Échéance</th><th className="text-right">Montant</th><th className="text-right">Réglé</th><th className="text-right">Reste</th></tr></thead>
        <tbody>
          {list.map((x) => (
            <tr key={x.id} className="user-row" onClick={() => onOpen(x.id)}>
              <td><button className="mono y">{x.number}</button></td><td><CreditOrder c={x} me={me} onChanged={load} /></td><td><span className={`status ${CREDIT_TONES[x.status]}`}>{CREDIT_STATUS_LABELS[x.status]}</span></td>
              <td><Due x={x} none={x.status === "active" ? "Sans date fixée" : "—"} /></td><td className="mono text-right whitespace-nowrap">{tnd(x.amount)}</td>
              <td className="mono text-right whitespace-nowrap"><Paid paid={x.paid} total={x.amount - x.waived} /></td><td className="mono text-right whitespace-nowrap"><b>{tnd(x.balance)}</b></td>
            </tr>
          ))}
          {!list.length && <tr><td colSpan={7} className="meta text-center" style={{ padding: 18 }}>{!c.credits.length ? "Aucun crédit." : shown === "ouvert" ? "Aucun crédit en cours. Les autres sont dans « Tous »." : "Aucun crédit soldé."}</td></tr>}
        </tbody>
      </table></div>
      <ClientNotice c={c} onSent={setC} />
    </Modal>
  );
}

/** The clients who may ask for a credit, at checkout or from their orders, on top of those of the open towns. */
function Allowed({ version, areas, onClient, onForm, onChanged }) {
  const api = useAuthedApi();
  const [list, setList] = useState(null);
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null); // { files, accounts } matching the search
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("get", `${URL}/clients`, undefined, { params: { allowed: true } }).then(setList).catch((e) => toast.error(apiError(e))); }, [api, version]);
  useEffect(() => {
    if (q.trim().length < 2) { setFound(null); return undefined; }
    let on = true;
    const t = setTimeout(() => Promise.all([api("get", `${URL}/clients`, undefined, { params: { q } }), api("get", `${URL}/accounts`, undefined, { params: { q } })])
      .then(([files, accounts]) => on && setFound({ files: files.slice(0, 10), accounts })).catch((e) => on && toast.error(apiError(e))), 250);
    return () => { on = false; clearTimeout(t); };
  }, [api, q, version]);
  const run = async (call, message) => {
    setBusy(true);
    try { await call(); toast.success(message); setQ(""); onChanged(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const set = (c, allowed) => run(() => api("put", `${URL}/clients/${c.id}/allowed`, { allowed }), allowed ? `${c.name} peut demander un crédit` : `${c.name} est retiré de la liste`);
  // An account without a file: created at once when its name and phone are known, otherwise the form asks for them
  const add = (a) => {
    const client = { ...NO_CLIENT, name: a.name || "", phone: a.phone || "", email: a.email || "", user_id: a.user_id, allowed: true };
    if (client.name.trim().length < 2 || !/^[0-9+\s]{8,20}$/.test(client.phone)) return onForm(client);
    return run(() => api("post", `${URL}/clients`, client), `${client.name} peut demander un crédit`);
  };
  const remove = (c) => window.confirm(`Retirer ${c.name} de la liste ? Ses crédits en cours ne changent pas.${areas.length ? ` Ses commandes livrées à ${areas.join(", ")} restent autorisées.` : ""}`) && set(c, false);
  const none = found && !found.files.length && !found.accounts.length;
  return (
    <div data-testid="credit-allowed">
      {areas.length > 0 && <div className="od-note mb-3" data-testid="credit-allowed-areas">Autorisés d'office : les clients livrés à <b>{areas.join(", ")}</b> et ceux qui retirent leur commande en boutique. Pour en exclure un, coche « Ne plus accorder de crédit » dans sa fiche. Les villes se changent dans Réglages.</div>}
      <p className="meta mb-3">Ajoute ici les autres clients qui peuvent demander un crédit, à la commande ou depuis leur compte. Tu acceptes ou refuses chaque demande.</p>
      <div className="panel mb-4">
        <label className="meta" htmlFor="allowed-search">Autoriser un client</label>
        <input id="allowed-search" className="input mt-2" placeholder="Nom, e-mail ou téléphone…" maxLength={80} value={q} onChange={(e) => setQ(e.target.value)} data-testid="credit-allowed-search" />
        {found?.files.map((c) => (
          <div key={c.id} className="line items-center"><span>{c.name} <span className="meta">{c.phone}{c.email && ` · ${c.email}`}</span></span>
            {c.allowed ? <span className="meta">Déjà autorisé</span> : c.blocked ? <span className="status risk-high">Bloqué</span>
              : c.user_id ? <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => set(c, true)}>Autoriser</button>
                : <button className="btn btn-ghost btn-sm" onClick={() => onForm(c)}>Rattacher un compte</button>}</div>
        ))}
        {found?.accounts.map((a) => (
          <div key={a.user_id} className="line items-center"><span>{a.name || "Sans nom"} <span className="meta">{[a.phone, a.email].filter(Boolean).join(" · ")}</span></span>
            <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => add(a)}>Autoriser</button></div>
        ))}
        {none && <div className="meta mt-2">Aucun client trouvé. Il doit d'abord avoir un compte sur le site.</div>}
      </div>
      <div className="panel overflow-x-auto" style={{ padding: 0 }}>
        <table className="table">
          <thead><tr><th>Client autorisé</th><th className="text-right">Doit</th><th className="text-right">Plafond</th><th /></tr></thead>
          <tbody>
            {(list || []).map((c) => (
              <tr key={c.id} data-testid="credit-allowed-row">
                <td><button className="text-left" onClick={() => onClient(c.id)}><b>{c.name}</b></button><div className="meta">{c.phone}{c.email && ` · ${c.email}`}</div></td>
                <td className="mono text-right">{tnd(c.balance)}</td><td className="mono text-right">{c.effective_limit === null ? "Aucun" : tnd(c.effective_limit)}</td>
                <td className="text-right"><button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => remove(c)}>Retirer</button></td>
              </tr>
            ))}
            {!list?.length && <tr><td colSpan={4} className="meta text-center" style={{ padding: 24 }}>{list ? "Aucun client ajouté à la liste." : "Chargement…"}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Settings({ settings, onSaved }) {
  const api = useAuthedApi();
  const [f, setF] = useState({ ...settings, default_limit: settings.default_limit ?? "", open_areas: settings.open_areas.join(", ") });
  const check = (k) => (e) => setF({ ...f, [k]: e.target.checked });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    try {
      await api("put", `${URL}/settings`, { ...f, open_areas: f.open_areas.split(/[,;]/).map((x) => x.trim()).filter(Boolean), default_limit: f.default_limit === "" ? null : Number(f.default_limit), remind_before: Number(f.remind_before), remind_every: Number(f.remind_every), split_min: Number(f.split_min) });
      toast.success("Réglages enregistrés"); onSaved();
    } catch (err) { toast.error(apiError(err)); }
  };
  return (
    <form className="panel" style={{ maxWidth: 640 }} onSubmit={save} data-testid="credit-settings">
      <div className="field"><label htmlFor="set-areas">Villes où tous les clients peuvent demander un crédit</label><input id="set-areas" className="input" maxLength={600} placeholder="Aucune" value={f.open_areas} onChange={set("open_areas")} data-testid="credit-open-areas" /><span className="meta">Séparées par des virgules. La ville, la délégation et le gouvernorat de livraison comptent.</span></div>
      <div className="field"><label htmlFor="set-limit">Plafond général par client (DT)</label><input id="set-limit" className="input" type="number" min={0} step="0.001" placeholder="Aucun plafond" value={f.default_limit} onChange={set("default_limit")} data-testid="credit-default-limit" /><span className="meta">Un plafond propre au client se fixe dans sa fiche.</span></div>
      <div className="field"><label>Paiements en plusieurs fois proposés aux clients</label>
        <div className="flex gap-4 flex-wrap">{[2, 3, 4].map((n) => (
          <label className="check" key={n}><input type="checkbox" checked={f.split_counts.includes(n)} onChange={(e) => setF({ ...f, split_counts: e.target.checked ? [...f.split_counts, n].sort() : f.split_counts.filter((x) => x !== n) })} data-testid={`credit-split-${n}`} /> {n} fois</label>
        ))}</div><span className="meta">Pour les clients qui peuvent demander un crédit. Chaque demande attend ta réponse.</span></div>
      <div className="field"><label htmlFor="set-split-min">Commande minimum pour payer en plusieurs fois (DT)</label><input id="set-split-min" className="input" type="number" min={0} step="0.001" required value={f.split_min} onChange={set("split_min")} data-testid="credit-split-min" /></div>
      <label className="check mb-3"><input type="checkbox" checked={f.auto_reminders} onChange={check("auto_reminders")} /> Envoyer les rappels aux clients automatiquement, une fois par jour</label>
      <div className="grid sm:grid-cols-2 gap-x-4">
        <div className="field"><label htmlFor="set-before">Rappel avant l'échéance (jours)</label><input id="set-before" className="input" type="number" min={0} max={30} required value={f.remind_before} onChange={set("remind_before")} /></div>
        <div className="field"><label htmlFor="set-every">Relance en cas de retard, tous les (jours)</label><input id="set-every" className="input" type="number" min={1} max={60} required value={f.remind_every} onChange={set("remind_every")} /></div>
      </div>
      <button className="btn btn-primary btn-sm">Enregistrer</button>
    </form>
  );
}

/** Admin > Crédits. `openId`: a credit opened from its order. */
export default function AdminCredits({ me, view, onView, openId = "", onTodo }) {
  const api = useAuthedApi();
  const [f, setF] = useState(CREDIT_FILTERS);
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(openId);
  const [creating, setCreating] = useState(null); // { client } when it starts from a client file, or {}
  const [importing, setImporting] = useState(false);
  const [file, setFile] = useState(""); // client file shown
  const [form, setForm] = useState(null); // { client } being edited, or {} for a new one
  const [version, setVersion] = useState(0);
  const last = useRef(0);
  const load = useCallback(async () => {
    const n = ++last.current; // only the latest answer is shown
    try {
      const r = await api("get", URL, undefined, { params: given(f) });
      if (n !== last.current) return;
      setData(r);
      onTodo(r.todo);
    } catch (e) { if (n === last.current) toast.error(apiError(e)); }
  }, [api, f, onTodo]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load, version]);
  const changed = () => setVersion((v) => v + 1);
  const close = useCallback(() => setOpen(""), []);
  const openCredit = (id) => { setFile(""); setOpen(id); };
  const openClient = (id) => { setOpen(""); setFile(id); };
  const edit = async (id) => { try { const c = (await api("get", `${URL}/clients`)).find((x) => x.id === id); setForm({ client: c }); setFile(""); } catch (e) { toast.error(apiError(e)); } };
  const show = (filters) => { setF({ ...CREDIT_FILTERS, ...filters }); onView("credits"); }; // the credits behind a figure

  if (!data) return <div className="empty">Chargement…</div>;
  const s = view === "credits" ? data.stats : data.shop; // the filters of the list only apply to the list
  return (
    <div data-testid="admin-credits">
      {!["clients", "stats"].includes(view) && <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4" data-testid="credit-tiles">
        {[["Reste à recevoir", tnd(s.balance), `${s.active} crédit(s) en cours`, {}], ["En retard", tnd(s.late), `${s.late_count} crédit(s)`, { status: "retard" }],
          ["Sous 7 jours", tnd(s.soon), `${s.soon_count} échéance(s)${s.today_count ? `, dont ${s.today_count} aujourd'hui` : ""}`, { due: "7" }], ["Demandes à traiter", s.asked, "en attente de réponse", { status: "demande" }]].map(([k, v, sub, filters]) => (
          <button type="button" className="stat stat-link text-left" key={k} onClick={() => show(filters)} title="Voir ces crédits"><div className="k">{k}</div><div className="v po-v">{v}</div><div className="meta mt-1">{sub}</div></button>
        ))}
      </div>}
      {data.due_clients > 0 && view !== "campaigns" && <div className="od-note mb-4 flex items-center justify-between gap-3 flex-wrap" data-testid="credit-due-banner">
        <span><BellRing size={14} className="inline" /> <b>{data.due_clients} client{data.due_clients > 1 ? "s ont" : " a"}</b> une échéance venue, aujourd'hui ou en retard.</span>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => onView("campaigns")} data-testid="credit-due-campaign">Préparer la relance</button></div>}
      <div className="flex gap-2 flex-wrap mb-4">{viewsOf("credits", me).map(([k, l]) => <button key={k} className={`pill pill-sm ${view === k ? "active" : ""}`} onClick={() => onView(k)} data-testid={`credit-view-${k}`}>{l}</button>)}</div>
      {view === "credits" && <CreditsView me={me} onChanged={changed} data={data} f={f} setF={setF} onOpen={openCredit} onNew={() => setCreating({})} onImport={() => setImporting(true)} />}
      {view === "clients" && <ClientsView version={version} onClient={openClient} onNew={() => setForm({})} />}
      {view === "allowed" && <Allowed version={version} areas={data.settings.open_areas} onClient={openClient} onForm={(client) => setForm({ client })} onChanged={changed} />}
      {view === "campaigns" && <CreditCampaigns version={version} onClient={openClient} onSent={changed} />}
      {view === "stats" && <CreditStats version={version} onClient={openClient} onList={show} />}
      {view === "settings" && <Settings settings={data.settings} onSaved={changed} />}
      {creating && <NewCredit client={creating.client} defaultLimit={data.settings.default_limit} onClose={() => setCreating(null)} onCreated={(id) => { setCreating(null); changed(); openCredit(id); }} />}
      {importing && <Modal title="Importer des crédits" onClose={() => setImporting(false)} testid="credit-import-modal"><CreditImport onDone={() => { setImporting(false); changed(); }} /></Modal>}
      {open && <CreditDetail me={me} key={open} id={open} onClose={close} onChanged={changed} onClient={openClient} canDelete={can(me, "credits.delete")} />}
      {file && <ClientFile me={me} key={file} id={file} onClose={() => setFile("")} onOpen={openCredit} onEdit={edit} onGone={() => { setFile(""); changed(); }} onCredit={(client) => { setFile(""); setCreating({ client }); }} />}
      {form && <ClientForm client={form.client} onClose={() => setForm(null)} onSaved={(id) => { setForm(null); changed(); setFile(id); }} />}
    </div>
  );
}
