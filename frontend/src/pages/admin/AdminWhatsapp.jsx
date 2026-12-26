import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight, Download, RefreshCw, Search, Upload } from "lucide-react";
import { useAuthedApi, apiError, can, fmtDateTime } from "@/lib/api";
import AdminMessages from "@/pages/admin/AdminMessages";
import NotificationSettings from "@/pages/admin/NotificationSettings";

const V1 = "/v1/whatsapp";
const TEMPLATE_STATUS = { APPROVED: "approuvé", PENDING: "en attente de Meta", IN_APPEAL: "en appel", REJECTED: "refusé", PAUSED: "suspendu", DISABLED: "désactivé" };
const MESSAGE_STATUS = { pending: "En attente", sent: "Envoyé", delivered: "Reçu", read: "Lu", played: "Écouté", failed: "Non remis" };
const NO_FILTER = { q: "", order: "", direction: "", status: "", date_from: "", date_to: "" };

/** Loads `path` and gives { data, failed, load }. */
function useLoad(path, params) {
  const api = useAuthedApi();
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState("");
  const key = JSON.stringify(params || {});
  const load = useCallback(() => api("get", `${V1}/${path}`, null, { params: JSON.parse(key) })
    .then((r) => { setData(r); setFailed(""); }).catch((e) => setFailed(apiError(e, "Chargement impossible"))), [api, path, key]);
  useEffect(() => { load(); }, [load]);
  return { data, failed, load };
}

const Waiting = ({ failed, load }) => <div className="empty">{failed ? <>{failed} <button className="btn btn-ghost btn-sm" onClick={load}>Réessayer</button></> : "Chargement…"}</div>;

function History() {
  const [form, setForm] = useState(NO_FILTER);
  const [query, setQuery] = useState({ ...NO_FILTER, page: 1 });
  useEffect(() => { const t = setTimeout(() => setQuery({ ...form, page: 1 }), 300); return () => clearTimeout(t); }, [form]);
  const { data, failed, load } = useLoad("messages", query);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  return (
    <div data-testid="wa-history">
      <div className="flex gap-2 flex-wrap items-center mb-4">
        <div className="search" style={{ flex: "1 1 240px", minWidth: 220 }}><Search size={14} /><input placeholder="Texte, nom ou numéro" aria-label="Chercher un message" value={form.q} onChange={set("q")} data-testid="wa-history-search" /></div>
        <input className="input orders-select" placeholder="N° de commande" aria-label="Numéro de commande" value={form.order} onChange={set("order")} />
        <select className="input orders-select" aria-label="Sens" value={form.direction} onChange={set("direction")}>
          <option value="">Reçus et envoyés</option><option value="in">Reçus</option><option value="out">Envoyés</option>
        </select>
        <select className="input orders-select" aria-label="Statut" value={form.status} onChange={set("status")} data-testid="wa-history-status">
          <option value="">Tous les statuts</option>
          {["pending", "sent", "delivered", "read", "failed"].map((s) => <option key={s} value={s}>{MESSAGE_STATUS[s]}</option>)}
        </select>
        <input className="input orders-select" type="date" aria-label="Du" value={form.date_from} onChange={set("date_from")} />
        <input className="input orders-select" type="date" aria-label="Au" value={form.date_to} onChange={set("date_to")} />
        <button className="icon-btn sm" onClick={load} title="Actualiser"><RefreshCw size={14} /></button>
      </div>
      {failed || !data ? <Waiting failed={failed} load={load} /> : data.items.length === 0 ? <div className="empty">Aucun message.</div> : (
        <>
          <div style={{ overflowX: "auto" }}>
            <table className="table">
              <thead><tr><th>Date</th><th>Contact</th><th>Message</th><th>Commande</th><th>Statut</th></tr></thead>
              <tbody>
                {data.items.map((m) => (
                  <tr key={m.id}>
                    <td className="meta" style={{ whiteSpace: "nowrap" }}>{fmtDateTime(m.at)}</td>
                    <td>{m.contact_name || "Client"}<div className="meta">{/^\d+$/.test(m.contact_id) ? `+${m.contact_id}` : "Numéro masqué"}</div></td>
                    <td style={{ minWidth: 260 }}>
                      <span className="meta">{m.direction === "in" ? "Reçu" : m.shop ? "Alerte boutique" : `Envoyé · ${m.by === "système" ? "automatique" : m.by}`}</span>
                      <div className="wa-text" dir="auto">{m.text || (m.media ? "Fichier" : "")}</div>
                      {m.error && <div className="wa-error">{m.error}</div>}
                    </td>
                    <td className="mono">{m.order_number || ""}</td>
                    <td>{m.direction === "out" && m.status ? <span className={`notif-chip ${m.status === "failed" ? "ko" : m.status === "pending" ? "" : "ok"}`}>{MESSAGE_STATUS[m.status]}</span> : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center gap-3 justify-end mt-3">
            <span className="meta">{data.total} message(s) · page {data.page} / {data.pages}</span>
            <button className="icon-btn sm" disabled={data.page <= 1} onClick={() => setQuery({ ...query, page: data.page - 1 })} title="Page précédente"><ChevronLeft size={14} /></button>
            <button className="icon-btn sm" disabled={data.page >= data.pages} onClick={() => setQuery({ ...query, page: data.page + 1 })} title="Page suivante"><ChevronRight size={14} /></button>
          </div>
        </>
      )}
    </div>
  );
}

function Stats() {
  const [days, setDays] = useState(30);
  const { data: s, failed, load } = useLoad("stats", { days });
  return (
    <div data-testid="wa-stats">
      <select className="input orders-select mb-4" aria-label="Période" value={days} onChange={(e) => setDays(Number(e.target.value))}>
        {[7, 30, 90, 365].map((d) => <option key={d} value={d}>{d} derniers jours</option>)}
      </select>
      {failed || !s ? <Waiting failed={failed} load={load} /> : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {[["Reçus", s.received], ["Envoyés", s.sent], ["Taux de livraison", s.delivery_rate === null ? "–" : `${s.delivery_rate.toLocaleString("fr-TN")} %`], ["Lus", s.read],
              ["Conversations actives", s.active_conversations], ["Écrits depuis le téléphone", s.sent_from_phone], ["En attente", s.pending], ["Non remis", s.failed]].map(([k, v]) => (
              <div className="stat" key={k}><div className="k">{k}</div><div className="v">{v}</div></div>
            ))}
          </div>
          {s.errors.length > 0 && (
            <div className="panel mt-4" style={{ padding: 16 }}><b>Erreurs de la période</b>
              <ul className="timeline mt-3">{s.errors.map((e) => <li key={e.error}><span className="notif-chip ko">{e.count}</span> <span className="meta">{e.error}</span></li>)}</ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Templates({ manage }) {
  const api = useAuthedApi();
  const { data, failed, load } = useLoad("templates");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try {
      const { results } = await api("post", `${V1}/templates`);
      results.filter((r) => !r.ok).forEach((r) => toast.error(`${r.name} : ${r.error}`));
      const ok = results.filter((r) => r.ok).length;
      if (ok) toast.success(`${ok} modèle(s) envoyé(s) à Meta pour approbation`);
      await load();
    } catch (e) { toast.error(apiError(e, "Envoi des modèles impossible")); }
    finally { setBusy(false); }
  };
  if (failed || !data) return <Waiting failed={failed} load={load} />;
  return (
    <div data-testid="wa-templates">
      <div className="flex items-center justify-between gap-2 flex-wrap mb-4">
        <span className="meta">Un message automatique ne part que lorsque son modèle est approuvé par Meta.</span>
        <div className="flex gap-2">
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={load}><RefreshCw size={13} /> Actualiser</button>
          {manage && !data.error && data.items.some((t) => !t.status) && (
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={submit} data-testid="notif-templates-submit"><Upload size={13} /> {busy ? "Envoi…" : "Envoyer à Meta"}</button>
          )}
        </div>
      </div>
      {data.error && <div className="od-note mb-4">{data.error}</div>}
      <div style={{ overflowX: "auto" }}>
        <table className="table">
          <thead><tr><th>Modèle</th><th>Langue</th><th>Catégorie</th><th>État</th></tr></thead>
          <tbody>
            {data.items.map((t) => (
              <tr key={t.name}>
                <td style={{ minWidth: 280 }}><span className="mono">{t.name}</span><div className="meta" style={{ whiteSpace: "pre-wrap" }}>{t.text}</div></td>
                <td>{t.language}</td><td>{t.category === "UTILITY" ? "Utilitaire" : t.category}</td>
                <td>{data.error ? <span className="meta">inconnu</span> : <span className={`notif-chip ${t.status === "APPROVED" ? "ok" : "ko"}`}>{t.status ? TEMPLATE_STATUS[t.status] || t.status : "à envoyer"}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Configuration() {
  const api = useAuthedApi();
  const { data: s, failed, load } = useLoad("status");
  const [phones, setPhones] = useState("");
  const [days, setDays] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (s) { setPhones(s.settings.command_phones.map((p) => `+${p}`).join(", ")); setDays(s.settings.retention_days || ""); } }, [s]);
  const run = async (action, done, error) => {
    setBusy(true);
    try { await action(); toast.success(done); await load(); } catch (e) { toast.error(apiError(e, error)); } finally { setBusy(false); }
  };
  const save = (e) => {
    e.preventDefault();
    run(() => api("put", `${V1}/settings`, { command_phones: phones.split(/[,;\n]/).map((p) => p.trim()).filter(Boolean), retention_days: days ? Number(days) : null }),
      "Réglages enregistrés", "Enregistrement impossible");
  };
  const sync = () => {
    if (!window.confirm("Importer les discussions et les contacts du téléphone ? Meta ne l'accepte qu'une fois, dans les 24 h après la connexion.")) return;
    run(() => api("post", `${V1}/sync`), "Import demandé : les discussions arrivent dans quelques minutes", "Import impossible");
  };
  return (
    <div data-testid="wa-config">
      {failed || !s ? <Waiting failed={failed} load={load} /> : (
        <div className="grid md:grid-cols-2 gap-4 mb-8">
          <div className="panel" style={{ padding: 16 }} data-testid="wa-connection">
            <div className="flex items-center gap-2 flex-wrap"><b>Numéro de la boutique</b> <span className={`notif-chip ${s.enabled && !s.error ? "ok" : "ko"}`}>{s.enabled && !s.error ? "connecté" : "non connecté"}</span></div>
            <div className="meta mt-2">{s.error || <>{s.number.display_phone_number}{s.number.verified_name ? ` · ${s.number.verified_name}` : ""}</>}</div>
            {s.enabled && !s.error && (
              <>
                <div className="meta mt-2">{s.coexistence ? "Coexistence active : l'application WhatsApp Business du téléphone et ce site partagent les conversations." : "Coexistence inactive : ce numéro ne fonctionne que depuis ce site."}</div>
                {s.coexistence && <button className="btn btn-ghost btn-sm mt-3" disabled={busy} onClick={sync} data-testid="wa-sync"><Download size={13} /> Importer les discussions du téléphone</button>}
              </>
            )}
          </div>
          <form className="panel" style={{ padding: 16 }} onSubmit={save} data-testid="wa-settings">
            <b>Commandes par téléphone et conservation</b>
            <div className="field mt-3"><label htmlFor="wa-phones">Numéros autorisés à gérer les commandes</label>
              <input id="wa-phones" className="input" value={phones} onChange={(e) => setPhones(e.target.value)} placeholder="+216 20 000 000, …" data-testid="wa-command-phones" />
              <div className="meta mt-1">Ces numéros peuvent écrire à la boutique CONFIRMER, REFUSER, PREPARATION, EXPEDIER ou STATUT suivi du numéro de commande. Vide : personne.
                {s.alert_phones.length > 0 && ` Numéro(s) des alertes : ${s.alert_phones.map((p) => `+${p}`).join(", ")}.`}</div></div>
            <div className="field"><label htmlFor="wa-days">Supprimer les messages après (jours)</label>
              <input id="wa-days" className="input" type="number" min={30} max={3650} value={days} onChange={(e) => setDays(e.target.value)} placeholder="Vide : jamais" /></div>
            <button className="btn btn-primary btn-sm" disabled={busy} data-testid="wa-settings-save">Enregistrer</button>
          </form>
        </div>
      )}
      <NotificationSettings />
    </div>
  );
}

const Warnings = () => {
  const { data: h } = useLoad("health");
  if (!h) return null;
  return (
    <>
      {h.token_error_at && <div className="od-note mb-4" role="alert" data-testid="wa-token-alert"><b>WhatsApp est arrêté :</b> Meta refuse le jeton depuis le {fmtDateTime(h.token_error_at)}. Remplace WHATSAPP_TOKEN sur le serveur.</div>}
      {h.webhook_errors_24h > 0 && <div className="od-note mb-4">{h.webhook_errors_24h} événement(s) de Meta non traité(s) depuis 24 h. Meta les renvoie automatiquement.</div>}
    </>
  );
};

// WhatsApp: conversations, history, figures, templates and configuration (backend/wa_inbox.py, whatsapp.py)
export default function AdminWhatsapp({ me, initial = "", onUnread }) {
  const manage = can(me, "settings.manage");
  const [view, setView] = useState("chats");
  const views = [["chats", "Conversations"], ["history", "Historique"], ["stats", "Statistiques"], ["templates", "Modèles"], ...(manage ? [["config", "Configuration"]] : [])];
  return (
    <div data-testid="admin-whatsapp">
      <Warnings />
      <div className="flex gap-2 flex-wrap mb-4">
        {views.map(([k, l]) => <button key={k} className={`pill pill-sm ${view === k ? "active" : ""}`} aria-pressed={view === k} onClick={() => setView(k)} data-testid={`wa-view-${k}`}>{l}</button>)}
      </div>
      {view === "chats" && <AdminMessages initial={initial} onUnread={onUnread} canDelete={manage} />}
      {view === "history" && <History />}
      {view === "stats" && <Stats />}
      {view === "templates" && <Templates manage={manage} />}
      {view === "config" && manage && <Configuration />}
    </div>
  );
}
