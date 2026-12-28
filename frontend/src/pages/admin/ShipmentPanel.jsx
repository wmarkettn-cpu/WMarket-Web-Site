import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Truck, RefreshCw, Printer, Ban, Copy, AlertTriangle, Send, MapPin, Link2 } from "lucide-react";
import { useAuthedApi, apiError, fmtDateTime, tnd, SHIPMENT_STATUS_LABELS, fdTone } from "@/lib/api";
import RiskBadge from "@/pages/admin/RiskBadge";
import LocalityPicker from "@/components/shop/LocalityPicker";

const ACTIVE = ["sending", "sent", "failed", "unknown"];
const SUMMARY = ["id", "carrier", "barcode", "status", "state_code", "state_label", "print_link", "updated_at"];
export const shipmentSummary = (s) => Object.fromEntries(SUMMARY.map((k) => [k, s[k] ?? null]));
const copy = (text) => navigator.clipboard.writeText(text).then(() => toast.success("Code-barres copié"), () => {});

export const StateBadge = ({ s }) => (s?.state_label ? <span className={`status ${fdTone(s.state_code)}`}>{s.state_label}</span> : null);
export const SendBadge = ({ s }) => <span className={`status ship-${s.status}`}>{SHIPMENT_STATUS_LABELS[s.status] || s.status}</span>;

export function ShipmentHistory({ s }) {
  return (
    <>
      {(s.history || []).length > 0 && (
        <ol className="timeline mt-2">
          {[...s.history].reverse().map((h, k) => (
            <li key={k}><span className={`status ${fdTone(h.code)}`}>{h.label}</span> <span className="meta">{fmtDateTime(h.at)} · {h.source}{h.by && h.by !== "system" ? ` · ${h.by}` : ""}</span></li>
          ))}
        </ol>
      )}
      {(s.errors || []).length > 0 && (
        <ul className="timeline mt-2">
          {[...s.errors].reverse().slice(0, 5).map((e, k) => <li key={k} className="meta"><span className="notif-chip ko">Essai {e.attempt}</span> {fmtDateTime(e.at)} · {e.message}</li>)}
        </ul>
      )}
      {(s.cancellations || []).map((c, k) => (
        <div key={k} className="meta mt-1">Annulation {c.ok ? "acceptée" : "refusée"} · {fmtDateTime(c.at)} · {c.by}{c.reason ? ` · ${c.reason}` : ""}{c.message ? ` · ${c.message}` : ""}</div>
      ))}
    </>
  );
}

// FD-03 / FD-05 / FD-07 for one order: create, follow and cancel its First Delivery shipment
export default function ShipmentPanel({ order: o, onUpdated }) {
  const api = useAuthedApi();
  const [list, setList] = useState(null);
  const [preview, setPreview] = useState(null);
  const [opts, setOpts] = useState({ fragile: null, open_parcel: null, exchanges: 0 });
  const [busy, setBusy] = useState(false);
  const [force, setForce] = useState(false);
  const [locality, setLocality] = useState(null);
  const [barcode, setBarcode] = useState("");

  const load = useCallback(() => api("get", `/admin/orders/${o.id}/shipments`).then(setList).catch(() => setList([])), [api, o.id]);
  useEffect(() => { load(); }, [load, o.shipment?.status, o.shipment?.state_label]);
  const active = (list || []).find((s) => ACTIVE.includes(s.status));
  const canCreate = !active || ["failed", "unknown"].includes(active.status);

  useEffect(() => {
    if (!canCreate || list === null) return;
    api("post", `/admin/orders/${o.id}/shipment/preview`, opts).then(setPreview).catch(() => setPreview(null));
  }, [api, o.id, o.status, o.customer.locality_id, o.total, o.credit?.amount, canCreate, list, opts]);

  const done = (s, msg) => {
    onUpdated({ ...o, shipment: shipmentSummary(s), ...(s.status === "sent" && !o.delivery ? { delivery: { carrier: "First Delivery", tracking_number: s.barcode } } : {}) });
    load();
    if (msg) toast.success(msg);
  };
  const act = async (fn) => {
    setBusy(true);
    try { await fn(); } catch (e) { toast.error(apiError(e, "Opération First Delivery impossible")); load(); } finally { setBusy(false); }
  };
  const create = () => act(async () => {
    const s = await api("post", `/admin/orders/${o.id}/shipment`, { ...opts, force });
    done(s, s.already ? `Déjà expédiée : ${s.barcode}` : s.reconciled ? `Retrouvée chez First Delivery : ${s.barcode}` : `Expédition créée · code-barres ${s.barcode}`);
  });
  const refresh = () => act(async () => { const s = await api("post", `/admin/shipments/${active.id}/refresh`); done(s, `Statut : ${s.state_label}`); });
  const cancel = () => {
    const reason = window.prompt(`Annuler l'expédition ${active.barcode} chez First Delivery ? La commande WMARKET n'est pas modifiée.\nMotif (facultatif) :`, "");
    if (reason === null) return;
    act(async () => {
      const r = await api("post", "/admin/shipments/cancel", { shipment_ids: [active.id], reason });
      const res = r.results[0];
      if (res?.ok) { toast.success("Expédition annulée chez First Delivery"); onUpdated({ ...o, shipment: { ...o.shipment, status: "cancelled", state_code: 6, state_label: "Supprimé" } }); }
      else toast.error(res?.error || "Annulation refusée");
      load();
    });
  };
  // Parcel created outside WMARKET (carrier site, failed / uncertain send): checked at First Delivery, then attached
  const link = () => act(async () => {
    const s = await api("post", "/admin/shipments/link", { order_id: o.id, barcode });
    setBarcode("");
    done(s, `Code-barres ${s.barcode} associé · ${s.state_label}`);
  });
  const saveLocality = () => act(async () => { onUpdated(await api("patch", `/admin/orders/${o.id}/locality`, { locality_id: locality.locality_id })); setLocality(null); toast.success("Localité enregistrée"); });
  const setOpt = (k, v) => setOpts({ ...opts, [k]: v });

  if (list === null) return <div className="meta">Chargement…</div>;
  const missingLocality = !o.customer.locality_id || (preview?.problems || []).some((p) => p.includes("ocalité"));

  return (
    <div className="od-box" data-testid="admin-order-shipment">
      {active?.status === "sent" || active?.status === "sending" ? (
        <>
          <div className="flex items-center gap-2 flex-wrap">
            <Truck size={15} className="y" /> <b>First Delivery</b> <SendBadge s={active} /> <StateBadge s={active} />
            {active.barcode && <button className="ref-chip" onClick={() => copy(active.barcode)} title="Copier"><Copy size={11} /> {active.barcode}</button>}
            {active.pickup_id && <span className="tag-note">Enlèvement {active.pickup_id}</span>}
          </div>
          <div className="meta mt-1">Créée {fmtDateTime(active.sent_at || active.created_at)} · statut synchronisé {fmtDateTime(active.synced_at) || "jamais"}</div>
          <div className="flex gap-2 flex-wrap mt-3">
            <button className="btn btn-ghost btn-sm" disabled={busy || !active.barcode} onClick={refresh} data-testid="shipment-refresh"><RefreshCw size={13} /> Actualiser le statut</button>
            {active.print_link && <a className="btn btn-ghost btn-sm" href={active.print_link} target="_blank" rel="noreferrer"><Printer size={13} /> Étiquette</a>}
            {active.state_code === 0 && <button className="btn btn-ghost btn-sm danger" disabled={busy} onClick={cancel} data-testid="shipment-cancel"><Ban size={13} /> Annuler l'expédition</button>}
          </div>
          {o.status === "annulee" && <div className="od-note mt-2"><AlertTriangle size={13} className="inline" /> Commande annulée mais expédition toujours active chez First Delivery.</div>}
          <ShipmentHistory s={active} />
        </>
      ) : (
        <>
          {active && (
            <div className="od-note mb-3">
              <AlertTriangle size={13} className="inline" /> <SendBadge s={active} /> {active.last_error?.message}
              {active.status === "unknown" && <div className="meta mt-1">La demande a pu arriver chez First Delivery : la relance cherche d'abord le colis chez eux pour éviter un doublon.</div>}
              {active.next_retry_at && <div className="meta mt-1">Relance automatique prévue {fmtDateTime(active.next_retry_at)} (essai {active.attempts}).</div>}
            </div>
          )}
          {missingLocality && (
            <div className="mb-3">
              <LocalityPicker gouvernorat={o.customer.city} value={locality?.locality_id ?? o.customer.locality_id} onChange={setLocality} label="Localité First Delivery" testid="admin-order-locality" />
              {locality && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={saveLocality}><MapPin size={13} /> Enregistrer la localité</button>}
            </div>
          )}
          {preview?.problems?.length > 0 && (
            <ul className="meta mb-3">{preview.problems.map((p) => <li key={p}>• {p}</li>)}</ul>
          )}
          {preview?.payload && (
            <div className="meta mb-3" data-testid="shipment-preview">
              <div><b>{preview.payload.Client.nom}</b> · {preview.payload.Client.telephone} · {preview.payload.Client.ville}, {preview.payload.Client.gouvernerat}</div>
              <div>{preview.payload.Client.adresse}</div>
              <div>{preview.payload.Produit.nombreArticle} article(s) · à encaisser <b>{tnd(preview.payload.Produit.prix)}</b></div>
              <div className="flex gap-4 flex-wrap mt-2">
                <label className="check"><input type="checkbox" checked={preview.payload.Produit.estFragile === "oui"} onChange={(e) => setOpt("fragile", e.target.checked)} /> Fragile</label>
                <label className="check"><input type="checkbox" checked={preview.payload.Produit.ouvrirColis === "oui"} onChange={(e) => setOpt("open_parcel", e.target.checked)} /> Ouverture du colis autorisée</label>
                <label className="check">Échanges <input className="input" type="number" min={0} max={20} value={opts.exchanges} style={{ width: 64, padding: "4px 6px" }} onChange={(e) => setOpt("exchanges", Math.max(0, Math.min(20, Number(e.target.value) || 0)))} /></label>
              </div>
            </div>
          )}
          {active?.status === "unknown" && (
            <label className="check mb-2"><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> Je confirme que le colis n'existe pas chez First Delivery (renvoi sans vérification)</label>
          )}
          {o.risk?.level && <div className="od-note mb-3"><RiskBadge risk={o.risk} /> Appelle ce client avant d'envoyer le colis.</div>}
          <button className="btn btn-primary btn-sm" disabled={busy || !preview?.payload} onClick={create} data-testid="shipment-create">
            <Send size={13} /> {active ? "Relancer l'envoi" : "Créer l'expédition First Delivery"}
          </button>
          {!["confirmee", "en_preparation"].includes(o.status) && <span className="meta ml-2">Disponible une fois la commande confirmée.</span>}
          {o.status !== "annulee" && (
            <form className="flex gap-2 items-center flex-wrap mt-3" onSubmit={(e) => { e.preventDefault(); link(); }} data-testid="shipment-link">
              <span className="meta">Colis déjà créé chez First Delivery ?</span>
              <input className="input mono" style={{ width: 170, padding: "6px 8px" }} inputMode="numeric" pattern="\d{12}" maxLength={12} required
                placeholder="Code-barres (12 chiffres)" value={barcode} onChange={(e) => setBarcode(e.target.value.replace(/\D/g, ""))} data-testid="shipment-link-input" />
              <button className="btn btn-ghost btn-sm" disabled={busy || barcode.length !== 12} data-testid="shipment-link-save"><Link2 size={13} /> Associer</button>
            </form>
          )}
          {active && <ShipmentHistory s={active} />}
        </>
      )}
      {(list || []).filter((s) => s.status === "cancelled").length > 0 && (
        <details className="mt-3"><summary className="meta">Expéditions annulées ({list.filter((s) => s.status === "cancelled").length})</summary>
          {list.filter((s) => s.status === "cancelled").map((s) => <div key={s.id} className="mt-2"><span className="mono">{s.barcode}</span> <StateBadge s={s} /><ShipmentHistory s={s} /></div>)}
        </details>
      )}
    </div>
  );
}
