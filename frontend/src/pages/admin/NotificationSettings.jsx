import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Bell, Link2, Send } from "lucide-react";
import { useAuthedApi, apiError, fmtDateTime } from "@/lib/api";
import { channelLabel } from "@/pages/admin/orderUtils";

const Channel = ({ title, on, detail, children }) => (
  <div className="panel" style={{ padding: 16 }}>
    <div className="flex items-center gap-2 flex-wrap">
      <b>{title}</b> <span className={`notif-chip ${on ? "ok" : "ko"}`}>{on ? "actif" : "inactif"}</span>
    </div>
    <div className="meta mt-2" style={{ overflowWrap: "anywhere" }}>{detail}</div>
    <div className="mt-3">{children}</div>
  </div>
);

// State of the e-mail and WhatsApp channels. The keys themselves are server environment variables (docs/notifications.md)
export default function NotificationSettings() {
  const api = useAuthedApi();
  const [s, setS] = useState(null);
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    setFailed("");
    return api("get", "/admin/notifications/settings").then(setS).catch((e) => setFailed(apiError(e, "Chargement impossible")));
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const test = async (channel) => {
    setBusy(channel);
    try {
      const { results } = await api("post", "/admin/notifications/test", { channel });
      results.forEach((r) => (r.ok ? toast.success(`Test ${channelLabel(r.channel)} envoyé à ${r.to}`) : toast.error(`Test ${channelLabel(r.channel)} : ${r.error}`)));
    } catch (e) { toast.error(apiError(e, "Test impossible")); }
    finally { setBusy(""); }
  };

  const connect = async () => {
    setBusy("webhook");
    try {
      await api("post", "/admin/notifications/webhook");
      toast.success("Réception connectée : écris un message au numéro de la boutique pour vérifier");
      await load();
    } catch (e) { toast.error(apiError(e, "Connexion impossible")); }
    finally { setBusy(""); }
  };

  const testButton = (channel, disabled) => (
    <button className="btn btn-ghost btn-sm" disabled={!!busy || disabled} onClick={() => test(channel)} data-testid={`notif-test-${channel}`}>
      <Send size={13} /> {busy === channel ? "Envoi…" : "Envoyer un test"}
    </button>
  );
  const missing = (names) => `À définir sur le serveur : ${names.join(", ")}`;

  return (
    <section className="settings-section" data-testid="settings-notifications">
      <h2 className="flex items-center gap-2"><Bell size={20} className="y" /> Notifications</h2>
      <p>Alertes de commande pour la boutique et suivi de commande pour les clients. Les tests partent uniquement vers les adresses et numéros de la boutique.</p>
      {failed && <div className="empty">{failed} <button className="btn btn-ghost btn-sm" onClick={load}>Réessayer</button></div>}
      {!s && !failed && <div className="empty">Chargement…</div>}
      {s && (
        <>
          <div className="grid md:grid-cols-3 gap-4">
            <Channel title="E-mail · boutique et clients" on={s.email} detail={s.email ? `Alertes boutique : ${s.admin_emails.join(", ") || "aucune adresse"}` : missing(s.email_missing)}>
              {testButton("email", !s.email)}
            </Channel>
            <Channel title="WhatsApp · alertes boutique" on={s.whatsapp_admin}
              detail={s.whatsapp_admin ? (s.whatsapp_client && s.alert_phones.length ? `Alertes envoyées au ${s.alert_phones.map((p) => `+${p}`).join(", ")}` : "Alertes envoyées par CallMeBot") : missing(s.whatsapp_missing)}>
              {testButton("whatsapp_admin", !s.whatsapp_admin)}
            </Channel>
            <Channel title="WhatsApp · clients" on={s.whatsapp_client}
              detail={s.whatsapp_client ? "Message à la commande, puis à chaque changement de statut, si le client l'accepte. Les modèles doivent être approuvés par Meta (WhatsApp > Modèles)." : missing(s.whatsapp_missing.filter((n) => n !== "WHATSAPP_ALERT_PHONES"))}>
              {testButton("whatsapp_client", !s.whatsapp_client || !s.alert_phones.length)}
            </Channel>
          </div>

          <div className="mt-4" data-testid="notif-reception">
            <Channel title="WhatsApp · messages reçus" on={s.whatsapp_reception && !!s.webhook_last_at}
              detail={!s.whatsapp_reception ? missing([...s.whatsapp_missing.filter((n) => n !== "WHATSAPP_ALERT_PHONES"), ...(s.webhook_verify_token ? [] : ["WHATSAPP_APP_SECRET"])])
                : s.webhook_last_at ? `Dernier signal de Meta : ${fmtDateTime(s.webhook_last_at)}. Les messages arrivent dans l'onglet WhatsApp.`
                : "Aucun signal reçu de Meta pour l'instant : connecte la réception, puis écris un message au numéro de la boutique."}>
              <button className="btn btn-ghost btn-sm" disabled={!!busy || !s.whatsapp_reception} onClick={connect} data-testid="notif-webhook-connect">
                <Link2 size={13} /> {busy === "webhook" ? "Connexion…" : "Connecter la réception"}
              </button>
              {s.whatsapp_reception && (
                <details className="mt-3 meta"><summary style={{ cursor: "pointer" }}>Si la connexion échoue : réglage à la main chez Meta</summary>
                  <div className="mt-2" style={{ overflowWrap: "anywhere" }}>Application Meta &gt; WhatsApp &gt; Configuration &gt; Webhook, puis abonne-toi au champ « messages ».<br />
                    URL de rappel : {s.webhook_url}<br />Jeton de vérification : {s.webhook_verify_token}</div>
                </details>
              )}
            </Channel>
          </div>

        </>
      )}
    </section>
  );
}
