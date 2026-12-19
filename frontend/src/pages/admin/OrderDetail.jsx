import { useEffect, useState } from "react";
import { toast } from "sonner";
import { X, Phone, MessageCircle, Mail, Copy, Printer, ExternalLink, Check, Send, Ban, RotateCcw } from "lucide-react";
import { useAuthedApi, tnd, imgUrl, STATUS_LABELS } from "@/lib/api";
import { FLOW, NEXT_STEP, NEXT_LABEL, itemRef, waLink, fmtDate, printSlips } from "@/pages/admin/orderUtils";

const copy = (text, what) => navigator.clipboard.writeText(text).then(() => toast.success(`${what} copié`), () => toast.error("Copie impossible"));

export default function OrderDetail({ order: o, notifyDefault, onClose, onUpdated, changeStatus }) {
  const api = useAuthedApi();
  const [notifyClient, setNotifyClient] = useState(notifyDefault);
  const [note, setNote] = useState(o.admin_note || "");
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState(null);

  useEffect(() => { setNote(o.admin_note || ""); }, [o.id, o.admin_note]);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && (zoom ? setZoom(null) : onClose());
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, zoom]);

  const act = async (status) => { setBusy(true); await changeStatus(o, status, notifyClient); setBusy(false); };
  const saveNote = async () => {
    setBusy(true);
    try { onUpdated(await api("patch", `/admin/orders/${o.id}/note`, { note })); toast.success("Note enregistrée"); }
    catch { toast.error("Échec de l'enregistrement"); }
    finally { setBusy(false); }
  };
  const resend = async () => {
    setBusy(true);
    try {
      const u = await api("post", `/admin/orders/${o.id}/notify`);
      onUpdated(u);
      const last = (u.notifications || []).at(-1);
      last?.ok ? toast.success(`E-mail envoyé à ${o.email}`) : toast.error(`Échec : ${last?.error || "inconnu"}`);
    } catch (e) { toast.error(e?.response?.data?.detail || "Envoi impossible"); }
    finally { setBusy(false); }
  };

  const c = o.customer;
  const step = FLOW.indexOf(o.status);
  const history = o.history?.length ? o.history : [{ status: "en_attente", at: o.created_at, by: "client" }];
  const units = o.items.reduce((s, i) => s + i.qty, 0);

  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer order-drawer" data-testid={`admin-order-detail-${o.number}`}>
        <div className="drawer-head">
          <div>
            <h3 className="mono y">{o.number}</h3>
            <div className="meta">{fmtDate(o.created_at)} · {o.payment === "cash_on_delivery" ? "Paiement à la livraison" : o.payment}</div>
          </div>
          <div className="flex gap-2">
            <button className="icon-btn" onClick={() => { if (!printSlips([o])) toast.error("Autorise les fenêtres pop-up pour imprimer"); }} title="Imprimer le bon de livraison"><Printer size={15} /></button>
            <button className="icon-btn" onClick={onClose} title="Fermer" data-testid="admin-order-detail-close"><X size={16} /></button>
          </div>
        </div>

        <div className="drawer-body">
          {/* Status stepper */}
          <div className={`stepper ${o.status === "annulee" ? "cancelled" : ""}`}>
            {FLOW.map((s, k) => (
              <div key={s} className={`stepper-step ${k <= step ? "done" : ""} ${k === step ? "current" : ""}`}>
                <span className="dot">{k < step || (k === step && s === "livree") ? <Check size={11} /> : k + 1}</span>
                <span className="lbl">{STATUS_LABELS[s]}</span>
              </div>
            ))}
          </div>
          {o.status === "annulee" && <div className="status annulee inline-block mt-2">Commande annulée · stock remis en vente</div>}

          <div className="flex gap-2 flex-wrap mt-4">
            {NEXT_STEP[o.status] && (
              <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => act(NEXT_STEP[o.status])} data-testid="admin-order-detail-next"><Check size={13} /> {NEXT_LABEL[o.status]}</button>
            )}
            {o.status !== "annulee" && o.status !== "livree" && (
              <button className="btn btn-ghost btn-sm danger" disabled={busy} onClick={() => act("annulee")} data-testid="admin-order-detail-cancel"><Ban size={13} /> Annuler</button>
            )}
            {o.status === "annulee" && (
              <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => act("en_attente")}><RotateCcw size={13} /> Réactiver</button>
            )}
            <select className="input orders-select" value={o.status} disabled={busy} onChange={(e) => act(e.target.value)} title="Choisir un statut">
              {Object.entries(STATUS_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <label className="check mt-3">
            <input type="checkbox" checked={notifyClient} onChange={(e) => setNotifyClient(e.target.checked)} />
            Envoyer un e-mail au client lors du changement de statut {o.email ? <span className="meta">({o.email})</span> : <span className="meta">(pas d'e-mail)</span>}
          </label>

          {/* Customer */}
          <h4 className="od-title">Client</h4>
          <div className="od-box">
            <div><b>{c.full_name}</b></div>
            <div className="mono mt-1">{c.phone}</div>
            <div className="meta mt-1">{c.address}, {c.city}</div>
            {o.email && <div className="meta">{o.email}</div>}
            {c.note && <div className="od-note mt-2"><b>Note du client :</b> {c.note}</div>}
            <div className="flex gap-2 flex-wrap mt-3">
              <a className="btn btn-ghost btn-sm" href={`tel:${c.phone}`}><Phone size={13} /> Appeler</a>
              <a className="btn btn-sm btn-wa" href={waLink(o)} target="_blank" rel="noreferrer" data-testid="admin-order-whatsapp"><MessageCircle size={13} /> WhatsApp</a>
              {o.email && <a className="btn btn-ghost btn-sm" href={`mailto:${o.email}?subject=${encodeURIComponent(`Votre commande WMARKET ${o.number}`)}`}><Mail size={13} /> E-mail</a>}
              <button className="btn btn-ghost btn-sm" onClick={() => copy(`${c.full_name}\n${c.phone}\n${c.address}, ${c.city}`, "Adresse")}><Copy size={13} /> Adresse</button>
            </div>
            <div className="wa-templates mt-3">
              <span className="meta">Messages WhatsApp prêts :</span>
              {Object.keys(STATUS_LABELS).map((s) => (
                <a key={s} className={`pill pill-sm ${s === o.status ? "active" : ""}`} href={waLink(o, s)} target="_blank" rel="noreferrer">{STATUS_LABELS[s]}</a>
              ))}
            </div>
          </div>

          {/* Items */}
          <h4 className="od-title">Articles <span className="meta">({units} unité{units > 1 ? "s" : ""})</span></h4>
          <div className="od-items">
            {o.items.map((i, k) => (
              <div className="od-item" key={k} data-testid={`admin-order-item-${itemRef(i)}`}>
                <button className="od-img" onClick={() => setZoom(i)} title="Agrandir l'image"><img src={imgUrl(i.image)} alt={i.name} /></button>
                <div className="min-w-0">
                  {i.brand && <div className="brand">{i.brand}</div>}
                  <div className="od-name">{i.name}</div>
                  <div className="flex gap-2 flex-wrap items-center mt-1">
                    <button className="ref-chip" onClick={() => copy(itemRef(i), "Référence")} title="Identifiant unique du produit — cliquer pour copier">{itemRef(i)}</button>
                    {i.option && <span className="opt-chip">{i.option}</span>}
                    <a className="meta od-link" href={`/produit/${i.product_id}`} target="_blank" rel="noreferrer">Fiche <ExternalLink size={11} /></a>
                  </div>
                </div>
                <div className="text-right mono whitespace-nowrap">
                  <div className="meta">{i.qty} × {tnd(i.price)}</div>
                  <div style={{ fontWeight: 700 }}>{tnd(i.price * i.qty)}</div>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-2">
            <div className="line"><span>Sous-total</span><span>{tnd(o.subtotal)}</span></div>
            <div className="line"><span>Livraison</span><span>{o.delivery_fee ? tnd(o.delivery_fee) : "Offerte"}</span></div>
            <div className="line total"><span>À encaisser</span><b>{tnd(o.total)}</b></div>
          </div>

          {/* Internal note */}
          <h4 className="od-title">Note interne <span className="meta">(invisible pour le client)</span></h4>
          <textarea className="input" rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ex. : client rappelé, livraison prévue mardi…" data-testid="admin-order-note" />
          <button className="btn btn-ghost btn-sm mt-2" disabled={busy || note === (o.admin_note || "")} onClick={saveNote}>Enregistrer la note</button>

          {/* History */}
          <h4 className="od-title">Historique</h4>
          <ol className="timeline">
            {[...history].reverse().map((h, k) => (
              <li key={k}><span className={`status ${h.status}`}>{STATUS_LABELS[h.status]}</span> <span className="meta">{fmtDate(h.at)} · {h.by === "client" ? "commande passée par le client" : h.by}</span></li>
            ))}
          </ol>

          {/* Notifications */}
          <h4 className="od-title flex justify-between items-center">
            <span>Notifications</span>
            {o.email && <button className="btn btn-ghost btn-sm" disabled={busy} onClick={resend} title="Renvoyer au client l'e-mail du statut actuel"><Send size={12} /> Renvoyer l'e-mail</button>}
          </h4>
          {(o.notifications || []).length === 0 ? (
            <div className="meta">Aucune notification envoyée.</div>
          ) : (
            <ul className="timeline">
              {[...o.notifications].reverse().map((n, k) => (
                <li key={k}>
                  <span className={`notif-chip ${n.ok ? "ok" : "ko"}`}>{n.channel === "whatsapp" ? "WhatsApp" : n.channel === "email" ? "E-mail" : n.channel} {n.ok ? "envoyé" : "échec"}</span>{" "}
                  <span className="meta">{fmtDate(n.at)} · {n.to}{n.error ? ` · ${n.error}` : ""}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </aside>

      {zoom && (
        <div className="modal" onClick={() => setZoom(null)} style={{ zIndex: 70, alignItems: "center" }}>
          <div className="zoom-box" onClick={(e) => e.stopPropagation()}>
            <img src={imgUrl(zoom.image)} alt={zoom.name} />
            <div className="flex justify-between items-center gap-3 mt-3">
              <div><div className="od-name">{zoom.name}{zoom.option && ` · ${zoom.option}`}</div><span className="ref-chip">{itemRef(zoom)}</span></div>
              <button className="icon-btn" onClick={() => setZoom(null)}><X size={16} /></button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
