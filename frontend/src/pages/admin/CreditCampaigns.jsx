import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Download, MessageCircle, Send } from "lucide-react";
import { useAuthedApi, apiError, fmtDateTime, tnd, todayTn } from "@/lib/api";
import { CREDITS_URL as URL } from "@/pages/admin/CreditDetail";
import { Due, useExport } from "@/pages/admin/CreditLists";
import { timeAgo, waPhone } from "@/pages/admin/orderUtils";

const TARGETS = { venue: "Échéance venue", aujourdhui: "Aujourd'hui", retard: "En retard", semaine: "Venue ou sous 7 jours", sans_date: "Sans date fixée", doit: "Tous ceux qui doivent" };
const CHANNELS = { site: "Site", email: "E-mail", whatsapp: "WhatsApp" };
const STATES = { en_attente: "Pas encore écrit", envoi: "Envoi non confirmé", envoye: "Prévenu", echec: "Non prévenu", ignore: "Plus concerné" };
const TONES = { envoye: "ok", echec: "ko", envoi: "ko" };
const RECENT_DAYS = 3;
const recent = (c) => c.last_notice && Date.now() - Date.parse(c.last_notice) < RECENT_DAYS * 86400e3;

/** One message to every client in the same situation, each with their own figures. */
export default function CreditCampaigns({ version, onClient, onSent }) {
  const api = useAuthedApi();
  const save = useExport();
  const [target, setTarget] = useState("venue");
  const [data, setData] = useState(null);
  const [kind, setKind] = useState("bilan");
  const [text, setText] = useState("");
  const [channels, setChannels] = useState(Object.keys(CHANNELS));
  const [skipRecent, setSkipRecent] = useState(true);
  const [off, setOff] = useState([]); // clients the shop unticked
  const [running, setRunning] = useState(null); // the campaign being sent
  const load = useCallback(() => api("get", `${URL}/campaigns`, undefined, { params: { target } }), [api, target]);
  useEffect(() => {
    let on = true;
    load().then((r) => on && setData({ ...r, target })).catch((e) => on && toast.error(apiError(e)));
    return () => { on = false; };
  }, [load, target, version]);

  const clients = data?.target === target ? data.clients : null;
  const usable = (c, k) => !c.problems[k] && (k !== "whatsapp" || kind === "bilan" || c.chat);
  const reachable = (c) => channels.some((k) => usable(c, k));
  const allowed = (c) => reachable(c) && !(skipRecent && recent(c));
  const picked = (clients || []).filter((c) => allowed(c) && !off.includes(c.id));
  const unreachable = (clients || []).filter((c) => !reachable(c)).length;
  const toggle = (id) => setOff(off.includes(id) ? off.filter((x) => x !== id) : [...off, id]);

  const run = async (campaign) => {
    let c = campaign;
    setRunning(c);
    try {
      while (c.counts.en_attente > 0) {
        c = await api("post", `${URL}/campaigns/${c.id}/send`);
        setRunning(c);
      }
      const n = c.counts;
      (n.envoye ? toast.success : toast.warning)(`${n.envoye} client(s) prévenu(s)${n.echec ? `, ${n.echec} non prévenu(s)` : ""}${n.ignore ? `, ${n.ignore} plus concerné(s)` : ""}`);
    } catch (e) { toast.error(`${apiError(e)} · Reprends l'envoi dans « Dernières campagnes »`); }
    setRunning(null);
    onSent();
  };
  const start = async () => {
    if (!window.confirm(`Envoyer ce message à ${picked.length} client(s) ?`)) return;
    setRunning({ total: picked.length, counts: { en_attente: picked.length } });
    try { await run(await api("post", `${URL}/campaigns`, { target, kind, text, channels, client_ids: picked.map((c) => c.id) })); setText(""); } catch (e) { toast.error(apiError(e)); setRunning(null); }
  };
  const opened = (c) => api("post", `${URL}/clients/${c.id}/opened`)
    .then((r) => setData((d) => ({ ...d, clients: d.clients.map((x) => (x.id === c.id ? { ...x, last_notice: r.at } : x)) }))).catch(() => {});

  return (
    <div data-testid="credit-campaigns">
      <div className="flex gap-2 flex-wrap mb-4" role="group" aria-label="Clients à relancer">
        {Object.entries(TARGETS).map(([k, l]) => <button key={k} type="button" disabled={!!running} className={`pill pill-sm ${target === k ? "active" : ""}`} aria-pressed={target === k} onClick={() => { setTarget(k); setOff([]); }} data-testid={`campaign-target-${k}`}>{l}{target === k && clients && <span className="pill-count">{clients.length}</span>}</button>)}
      </div>
      <div className="grid lg:grid-cols-2 gap-4 mb-4">
        <div className="panel">
          <h4 className="display mb-3" style={{ fontSize: 16 }}>Message</h4>
          <div className="flex gap-2 flex-wrap mb-3">
            {[["bilan", "Bilan de chaque client"], ["libre", "Message libre"]].map(([k, l]) => <button key={k} type="button" className={`pill pill-sm ${kind === k ? "active" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)} data-testid={`campaign-kind-${k}`}>{l}</button>)}
          </div>
          {kind === "libre" ? <><textarea className="input" rows={5} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Le même message pour tous…" aria-label="Message de la campagne" data-testid="campaign-text" /><p className="meta mt-2">Sur WhatsApp, un message libre ne part qu'aux clients qui ont écrit dans les dernières 24 h.</p></>
            : picked[0] || clients?.[0] ? <><p className="meta mb-2">Chaque client reçoit ses propres montants. Exemple pour {(picked[0] || clients[0]).name} :</p><div className="od-note" style={{ whiteSpace: "pre-line", maxHeight: 200, overflowY: "auto" }} data-testid="campaign-preview">{(picked[0] || clients[0]).text}</div></>
              : <p className="meta">Chaque client reçoit ses propres montants et dates.</p>}
        </div>
        <div className="panel">
          <h4 className="display mb-3" style={{ fontSize: 16 }}>Envoi</h4>
          {Object.entries(CHANNELS).map(([k, l]) => (
            <div key={k} className="mb-2"><label className="check"><input type="checkbox" checked={channels.includes(k)} onChange={(e) => setChannels(e.target.checked ? [...channels, k] : channels.filter((x) => x !== k))} data-testid={`campaign-channel-${k}`} /> <span>{l}{clients && <span className="meta"> ({clients.filter((c) => usable(c, k)).length} client(s) joignable(s))</span>}</span></label></div>
          ))}
          <div className="mt-3"><label className="check"><input type="checkbox" checked={skipRecent} onChange={(e) => setSkipRecent(e.target.checked)} data-testid="campaign-skip-recent" /> Laisser de côté ceux relancés depuis moins de {RECENT_DAYS} jours</label></div>
          <div className="flex gap-2 flex-wrap mt-4">
            <button type="button" className="btn btn-primary btn-sm" disabled={!!running || !picked.length || (kind === "libre" && !text.trim())} onClick={start} data-testid="campaign-send"><Send size={13} /> {running ? `Envoi… ${running.total - running.counts.en_attente} / ${running.total}` : `Prévenir ${picked.length} client(s)`}</button>
            <button type="button" className="btn btn-ghost btn-sm" disabled={!clients?.length} onClick={() => save("campaigns/export", { target }, `relances-${todayTn()}.xlsx`)} data-testid="campaign-export"><Download size={13} /> Excel</button>
          </div>
          {running && <p className="meta mt-2">Garde cette page ouverte jusqu'à la fin de l'envoi.</p>}
          {unreachable > 0 && <p className="meta mt-2">{unreachable} client(s) injoignable(s) par ces canaux : utilise le bouton WhatsApp de leur ligne.</p>}
        </div>
      </div>
      <div className="panel overflow-x-auto mb-4" style={{ padding: 0 }}>
        <table className="table" data-testid="campaign-clients">
          <thead><tr><th><input type="checkbox" aria-label="Tout cocher" checked={picked.length > 0 && picked.length === (clients || []).filter(allowed).length} onChange={(e) => setOff(e.target.checked ? [] : clients.map((c) => c.id))} /></th><th>Client</th><th>Échéance</th><th className="text-right">À payer maintenant</th><th className="text-right">Reste</th><th>Canaux</th><th>Relancé</th><th /></tr></thead>
          <tbody>
            {(clients || []).map((c) => (
              <tr key={c.id} data-testid="campaign-client">
                <td><input type="checkbox" aria-label={`Prévenir ${c.name}`} disabled={!allowed(c)} checked={picked.includes(c)} onChange={() => toggle(c.id)} /></td>
                <td><button type="button" className="text-left" onClick={() => onClient(c.id)}><b>{c.name}</b></button><div className="meta mono">{c.phone || "Téléphone à compléter"}</div></td>
                <td><Due x={c} none="Sans date fixée" /></td>
                <td className="mono text-right whitespace-nowrap">{c.due_now > 0 ? <b>{tnd(c.due_now)}</b> : "—"}</td>
                <td className="mono text-right whitespace-nowrap">{tnd(c.balance)}</td>
                <td>{Object.entries(CHANNELS).filter(([k]) => usable(c, k)).map(([k, l]) => <span key={k} className="notif-chip ok mr-1">{l}</span>)}{!Object.keys(CHANNELS).some((k) => usable(c, k)) && <span className="meta" title={Object.entries(CHANNELS).map(([k, l]) => `${l} : ${c.problems[k] || "message libre impossible"}`).join("\n")}>Aucun</span>}</td>
                <td className="meta whitespace-nowrap">{c.last_notice ? timeAgo(c.last_notice) : "Jamais"}</td>
                <td className="text-right">{c.phone && <a className="btn btn-sm btn-wa" href={`https://wa.me/${waPhone(c.phone)}?text=${encodeURIComponent(`Bonjour ${c.name},\n\n${kind === "libre" && text.trim() ? text.trim() : c.text}\n\nWMARKET`)}`} target="_blank" rel="noreferrer" onClick={() => opened(c)} title="Ouvrir WhatsApp avec le message prêt" data-testid="campaign-wa"><MessageCircle size={13} /> WhatsApp</a>}</td>
              </tr>
            ))}
            {!clients?.length && <tr><td colSpan={8} className="meta text-center" style={{ padding: 24 }}>{!clients ? "Chargement…" : target === "venue" ? "Aucune échéance venue. Les crédits sans date fixée sont dans « Sans date fixée »." : "Aucun client dans cette situation."}</td></tr>}
          </tbody>
        </table>
      </div>
      {data?.campaigns.length > 0 && <div className="panel" data-testid="campaign-history">
        <h4 className="display mb-3" style={{ fontSize: 16 }}>Dernières campagnes</h4>
        {data.campaigns.map((c) => (
          <details key={c.id} className="mb-3">
            <summary style={{ cursor: "pointer" }}><b>{TARGETS[c.target]}</b> · {c.counts.envoye} prévenu(s) sur {c.total} <span className="meta">{fmtDateTime(c.at)} · {c.by}</span></summary>
            {c.counts.en_attente > 0 && !running && <button type="button" className="btn btn-primary btn-sm mt-2" onClick={() => run(c)} data-testid="campaign-resume"><Send size={13} /> Reprendre l'envoi ({c.counts.en_attente} restant(s))</button>}
            {c.kind === "libre" && <div className="od-note mt-2" style={{ whiteSpace: "pre-line" }}>{c.text}</div>}
            <div className="mt-2">{c.clients.map((x) => (
              <div key={x.id} className="line items-center gap-3"><button type="button" className="text-left" onClick={() => onClient(x.id)}>{x.name}</button>
                <span className="text-right">{TONES[x.state] ? <span className={`notif-chip ${TONES[x.state]}`}>{STATES[x.state]}</span> : <span className="meta">{STATES[x.state]}</span>} <span className="meta">{[x.via.map((k) => CHANNELS[k]).join(", "), x.error].filter(Boolean).join(" · ")}</span></span></div>
            ))}</div>
          </details>
        ))}
      </div>}
    </div>
  );
}
